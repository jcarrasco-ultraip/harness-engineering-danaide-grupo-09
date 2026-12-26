import pytest
from auth_helpers import login_as, ticket_rows
from sqlalchemy import update

from app.main import app
from app.models import Identity, Ticket


@pytest.fixture
def escalation_context(auth_context, valid_ticket_payload):
    client, engine = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post("/tickets", headers=headers, json=valid_ticket_payload)
    assert created.status_code == 201
    return client, engine, headers, created.json()["id"]


def _set_support_level(connection, level):
    return connection.scalar(
        update(Identity).where(Identity.username == "soporte-demo").values(support_level=level).returning(Identity.id)
    )


@pytest.mark.parametrize(("level", "agent_level"), [(1, 1), (1, 2), (2, 2), (2, 3)])
def test_r1_r2_escalate_one_level_and_clear_assignment(escalation_context, level, agent_level):
    client, engine, headers, ticket_id = escalation_context
    path = f"/tickets/{ticket_id}"
    if level == 2:
        reply = client.post(f"{path}/first-response", headers=headers, json={"text": "Revisamos tu caso."})
        assert reply.status_code == 201
    with engine.begin() as connection:
        agent = _set_support_level(connection, agent_level)
        if level == 2:
            connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(level=level, assignee_id=agent))
    before = ticket_rows(engine)[0]._mapping

    response = client.post(f"{path}/escalate", headers=headers, json={"target_level": level + 1})

    assert response.status_code == 200
    assert response.json() == {"level": level + 1, "assignee_id": None}
    assert ticket_rows(engine)[0]._mapping == {**before, "level": level + 1, "assignee_id": None}


def test_r3_escalation_denies_invalid_sessions_roles_and_lower_levels(escalation_context):
    client, engine, headers, ticket_id = escalation_context
    customer = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    operations = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    with engine.begin() as connection:
        connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(level=2))
    before = ticket_rows(engine)
    for credentials, status in (
        ({}, 401),
        ({"Authorization": "Bearer invalid-session"}, 401),
        ({"Authorization": f"Bearer {customer}"}, 403),
        ({"Authorization": f"Bearer {operations}"}, 403),
    ):
        for target in (ticket_id, 2**63 - 1):
            result = client.post(f"/tickets/{target}/escalate", headers=credentials, json={"target_level": 3})
            assert result.status_code == status
            assert result.json() == {"detail": {"code": "authentication_required" if status == 401 else "forbidden"}}
    denied = client.post(f"/tickets/{ticket_id}/escalate", headers=headers, json={"target_level": 3})
    assert denied.status_code == 403
    assert denied.json() == {"detail": {"code": "forbidden"}}
    assert ticket_rows(engine) == before


def test_r4_escalation_distinguishes_missing_and_invalid_ids(escalation_context):
    client, engine, headers, _ = escalation_context
    before = ticket_rows(engine)
    body = {"target_level": 2}
    missing = client.post(f"/tickets/{2**63 - 1}/escalate", headers=headers, json=body)
    assert missing.status_code == 404
    assert missing.json() == {"detail": {"code": "ticket_not_found"}}
    for invalid in ("0", "abc", str(2**63)):
        assert client.post(f"/tickets/{invalid}/escalate", headers=headers, json=body).status_code == 422
    assert ticket_rows(engine) == before


@pytest.mark.parametrize("closed", [True, False])
def test_r5_escalation_rejects_closed_or_maximum_level_ticket(escalation_context, closed):
    client, engine, headers, ticket_id = escalation_context
    if closed:
        assert client.post(f"/tickets/{ticket_id}/close", headers=headers).status_code == 200
    else:
        with engine.begin() as connection:
            _set_support_level(connection, 3)
            connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(level=3))
    before = ticket_rows(engine)
    response = client.post(f"/tickets/{ticket_id}/escalate", headers=headers, json={"target_level": 2})
    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "ticket_closed" if closed else "invalid_level_transition"}}
    assert ticket_rows(engine) == before


def test_r6_escalation_requires_a_strict_integer_destination(escalation_context):
    client, engine, headers, ticket_id = escalation_context
    path = f"/tickets/{ticket_id}/escalate"
    before = ticket_rows(engine)
    invalid = [{"target_level": value} for value in (None, True, 1, 4, "2", 2.0, "private-value")]
    for body in [*invalid, {}, {"target_level": 2, "private-field": "private-value"}]:
        response = client.post(path, headers=headers, json=body)
        assert response.status_code == 422
        assert "private-" not in response.text
    assert client.post(path, headers=headers, content=b"{").status_code == 422
    assert ticket_rows(engine) == before


def test_r6_escalation_rejects_skips_and_retries(escalation_context):
    client, engine, headers, ticket_id = escalation_context
    with engine.begin() as connection:
        _set_support_level(connection, 2)
    path = f"/tickets/{ticket_id}/escalate"

    def assert_conflict(target):
        before = ticket_rows(engine)
        rejected = client.post(path, headers=headers, json={"target_level": target})
        assert rejected.status_code == 409
        assert rejected.json() == {"detail": {"code": "invalid_level_transition"}}
        assert ticket_rows(engine) == before

    assert_conflict(3)
    assert client.post(path, headers=headers, json={"target_level": 2}).status_code == 200
    assert_conflict(2)


def test_r8_escalated_ticket_in_detail_and_filtered_page(escalation_context, valid_ticket_payload):
    client, engine, support, ticket_id = escalation_context
    owner = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    other = login_as(client, "cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002")
    with engine.begin() as connection:
        agent = _set_support_level(connection, 1)
        connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(assignee_id=agent))
    for priority in ("Alta", "Baja"):
        created = client.post("/tickets", headers=support, json={**valid_ticket_payload, "priority": priority})
        assert created.status_code == 201
    path = f"/tickets/{ticket_id}"
    assert client.post(f"{path}/escalate", headers=support, json={"target_level": 2}).status_code == 200

    for headers in (support, {"Authorization": f"Bearer {owner}"}):
        detail = client.get(path, headers=headers)
        assert detail.status_code == 200
        page = client.get("/tickets", params={"priority": "Alta", "page": 2, "page_size": 1}, headers=headers)
        assert page.status_code == 200
        assert page.json()["total"] == 2
        (item,) = page.json()["items"]
        for ticket in (detail.json(), item):
            assert ticket["id"] == ticket_id
            assert ticket["level"] == 2
            assert ticket["assignee_id"] is None
    foreign = {"Authorization": f"Bearer {other}"}
    assert client.get(path, headers=foreign).status_code == 404
    assert client.get("/tickets", headers=foreign).json()["items"] == []


def test_escalation_openapi_contract():
    operation = app.openapi()["paths"]["/tickets/{id}/escalate"]["post"]
    assert set(operation["responses"]) == {"200", "401", "403", "404", "409", "422", "500"}
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert schema["required"] == ["target_level"]
    assert schema["additionalProperties"] is False
    field = schema["properties"]["target_level"]
    assert (field["type"], field["minimum"], field["maximum"]) == ("integer", 2, 3)
