from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import insert_tickets, session_for, ticket_rows
from sqlalchemy import select

from app.main import app
from app.models import Identity

MAX_ID = 2**63 - 1


@pytest.fixture
def agents(seeded_auth_engine):
    with seeded_auth_engine.begin() as connection:
        connection.execute(Identity.__table__.insert(), [
            {"username": name, "role": "support", "support_level": level, "password_hash": "unused"}
            for name, level in (("nivel-dos", 2), ("nivel-tres", 3))
        ])
        return dict(connection.execute(select(Identity.username, Identity.id)).all())


@pytest.fixture
def create_ticket(seeded_auth_engine, valid_ticket_payload):
    def create(**fields):
        (ticket,) = insert_tickets(seeded_auth_engine, [{
            **valid_ticket_payload, "created_at": datetime.now(UTC) - timedelta(days=1), **fields,
        }])
        return f"/tickets/{ticket['id']}/assign"

    return create


def _change(client, path, headers, expected, target):
    return client.post(
        path, headers=headers, json={"expected_assignee_id": expected, "assignee_id": target},
    )


def _assert_error(response, status, code):
    assert response.status_code == status
    assert response.json() == {"detail": {"code": code}}


def test_r1_r2_r3_r9_only_assignment_changes(auth_context, support_headers, agents, create_ticket):
    client, engine = auth_context
    lead = session_for(engine, "nivel-tres")
    own, other = agents["soporte-demo"], agents["nivel-dos"]
    path = create_ticket(
        first_response_breach_marked=True,
        first_response_at=datetime.now(UTC) - timedelta(hours=20),
        first_response_text="Respuesta sintética",
    )
    create_ticket(client_id=10002, level=2, assignee_id=other, resolution_breach_marked=True)
    original, untouched = ticket_rows(engine)

    for headers, expected, target in (
        (support_headers, None, own),  # Take the ticket.
        (lead, own, other),  # A third agent reassigns it.
        (lead, other, None),
        (support_headers, None, other),
    ):
        response = _change(client, path, headers, expected, target)
        assert response.status_code == 200
        assert response.json() == {"assignee_id": target}
        current, second = ticket_rows(engine)
        assert current._mapping == {**original._mapping, "assignee_id": target}
        assert second == untouched


def test_r4_denies_access_before_reading_body(auth_context, client_headers, create_ticket, subtests):
    client, engine = auth_context
    path = create_ticket()
    before = ticket_rows(engine)
    for actor, headers, status in (
        ("anonymous", {}, 401),
        ("invalid", {"Authorization": "Bearer invalid-session"}, 401),
        ("client", client_headers, 403),
        ("operations", session_for(engine, "operaciones-demo"), 403),
    ):
        with subtests.test(actor=actor):
            response = client.post(path, headers=headers, content=b"invalid-json")
            _assert_error(response, status, "authentication_required" if status == 401 else "forbidden")
            if status == 401:
                assert response.headers["WWW-Authenticate"] == "Bearer"
    assert ticket_rows(engine) == before


def test_r4_lower_level_cannot_clear_assignment(auth_context, support_headers, agents, create_ticket):
    client, engine = auth_context
    path = create_ticket(level=2, assignee_id=agents["nivel-dos"])
    before = ticket_rows(engine)
    response = _change(client, path, support_headers, agents["nivel-dos"], None)
    _assert_error(response, 403, "forbidden")
    assert ticket_rows(engine) == before


def test_r5_distinguishes_missing_ticket_from_invalid_id(auth_context, support_headers, agents):
    client, engine = auth_context
    response = _change(client, f"/tickets/{MAX_ID}/assign", support_headers, None, agents["soporte-demo"])
    _assert_error(response, 404, "ticket_not_found")
    for invalid in (0, MAX_ID + 1):
        response = _change(client, f"/tickets/{invalid}/assign", support_headers, None, agents["soporte-demo"])
        assert response.status_code == 422
    assert not ticket_rows(engine)


def test_r6_invalid_recipients_share_one_error(auth_context, agents, create_ticket, subtests):
    client, engine = auth_context
    headers = session_for(engine, "nivel-tres")
    current = agents["nivel-dos"]
    path = create_ticket(level=2, assignee_id=current)
    before = ticket_rows(engine)
    for name, target in (
        ("missing", MAX_ID),
        ("client", agents["cliente-10001"]),
        ("operations", agents["operaciones-demo"]),
        ("lower", agents["soporte-demo"]),
    ):
        with subtests.test(recipient=name):
            response = _change(client, path, headers, current, target)
            assert response.status_code == 422
            assert response.json() == {"detail": [{
                "type": "value_error", "loc": ["body", "assignee_id"], "msg": "Invalid assignee",
            }]}
            assert ticket_rows(engine) == before


@pytest.mark.parametrize("assigned", [False, True])
def test_r7_closed_ticket_preserves_assignment(auth_context, support_headers, agents, create_ticket, assigned):
    client, engine = auth_context
    agent = agents["soporte-demo"]
    current = agent if assigned else None
    path = create_ticket(status="cerrado", closed_at=datetime.now(UTC), assignee_id=current)
    before = ticket_rows(engine)
    response = _change(client, path, support_headers, current, None if assigned else agent)
    _assert_error(response, 409, "ticket_closed")
    assert ticket_rows(engine) == before


def test_r8_stale_expectation_rejected_even_on_retry(auth_context, support_headers, agents, create_ticket):
    client, engine = auth_context
    agent = agents["soporte-demo"]
    path = create_ticket()
    assert _change(client, path, support_headers, None, agent).status_code == 200
    before = ticket_rows(engine)
    for expected, target in ((None, agent), (agents["nivel-dos"], None)):
        response = _change(client, path, support_headers, expected, target)
        _assert_error(response, 409, "assignment_conflict")
        assert ticket_rows(engine) == before


def test_r8_matching_assignment_does_not_write(auth_context, support_headers, agents, create_ticket):
    client, engine = auth_context
    agent = agents["soporte-demo"]
    path = create_ticket(assignee_id=agent)
    with engine.connect() as observer:
        # PostgreSQL gives the row a new xmin even for a same-value UPDATE.
        before = observer.exec_driver_sql("SELECT xmin FROM tickets").scalar_one()
        response = _change(client, path, support_headers, agent, agent)
        assert response.status_code == 200
        assert response.json() == {"assignee_id": agent}
        assert observer.exec_driver_sql("SELECT xmin FROM tickets").scalar_one() == before


def test_assignment_rejects_malformed_input(auth_context, support_headers, create_ticket, subtests):
    client, engine = auth_context
    path = create_ticket()
    before = ticket_rows(engine)
    valid = {"expected_assignee_id": None, "assignee_id": None}
    for field in valid:
        for value, error_type in (
            ("17", "int_type"),
            (True, "int_type"),
            (1.0, "int_type"),
            (0, "greater_than"),
            (MAX_ID + 1, "less_than_equal"),
        ):
            with subtests.test(field=field, value=repr(value)):
                response = client.post(path, headers=support_headers, json={**valid, field: value})
                assert response.status_code == 422
                error, = response.json()["detail"]
                assert error["loc"] == ["body", field]
                assert error["type"] == error_type
        with subtests.test(missing=field):
            body = valid.copy()
            del body[field]
            response = client.post(path, headers=support_headers, json=body)
            assert response.status_code == 422
            assert response.json()["detail"][0]["loc"] == ["body", field]
    response = client.post(path, headers=support_headers, json={**valid, "private-marker": "hidden-value"})
    assert response.status_code == 422
    assert "private-marker" not in response.text and "hidden-value" not in response.text
    assert client.post(path, headers=support_headers, content=b"{").status_code == 422
    assert ticket_rows(engine) == before


def test_assignment_openapi_contract():
    schema = app.openapi()
    operation = schema["paths"]["/tickets/{id}/assign"]["post"]
    assert {"TicketBearer": []} in operation["security"]
    body = operation["requestBody"]
    assert body["required"] is True
    fields = body["content"]["application/json"]["schema"]
    assert fields["additionalProperties"] is False
    assert set(fields["required"]) == {"expected_assignee_id", "assignee_id"}
    for field in fields["required"]:
        variants = fields["properties"][field]["anyOf"]
        assert {v["type"] for v in variants} == {"integer", "null"}
        integer = next(v for v in variants if v["type"] == "integer")
        assert integer["exclusiveMinimum"] == 0
        assert integer["maximum"] == MAX_ID
    responses = operation["responses"]
    assert {"200", "401", "403", "404", "409", "422"} <= responses.keys()
    ref = responses["200"]["content"]["application/json"]["schema"]["$ref"]
    result = schema["components"]["schemas"][ref.rsplit("/", 1)[-1]]
    assert result["required"] == ["assignee_id"]
    assert {v["type"] for v in result["properties"]["assignee_id"]["anyOf"]} == {"integer", "null"}
