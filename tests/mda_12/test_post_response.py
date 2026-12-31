from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import insert_tickets, session_for, ticket_rows
from sqlalchemy import func, select

from app.main import app
from app.models import TicketResponse

MESSAGE = "  Revisamos la conexión.  "


def _snapshot(engine):
    with engine.connect() as conn:
        messages = conn.execute(select(TicketResponse.__table__).order_by(TicketResponse.id)).all()
    return ticket_rows(engine), messages


@pytest.fixture
def response_path(seeded_auth_engine, valid_ticket_payload):
    def create(*, answered=True, **fields):
        created = datetime.now(UTC) - timedelta(days=1)
        (ticket,) = insert_tickets(seeded_auth_engine, [{
            **valid_ticket_payload, "created_at": created,
            "first_response_text": "Estamos revisando." if answered else None,
            "first_response_at": created + timedelta(hours=3) if answered else None,
            **fields,
        }])
        return f"/tickets/{ticket['id']}/responses"

    return create


@pytest.mark.parametrize("assigned", [False, True])
def test_r1_r7_append_only_with_authenticated_author(auth_context, agents, response_path, assigned):
    client, engine = auth_context
    path = response_path(
        assignee_id=agents["soporte-demo"] if assigned else None,
        level=1 if assigned else 2, first_response_author_id=agents["nivel-tres"],
        first_response_breach_marked=True, resolution_breach_marked=True,
    )
    headers = session_for(engine, "nivel-dos")
    (ticket,) = ticket_rows(engine)
    with engine.begin() as conn:
        conn.execute(TicketResponse.__table__.insert().values(
            ticket_id=ticket.id, author_id=agents["soporte-demo"], text="Anterior",
            registered_at=ticket.first_response_at + timedelta(minutes=1),
        ))
    before, previous = _snapshot(engine)
    with engine.connect() as observer:
        earliest = observer.scalar(select(func.clock_timestamp()))
        response = client.post(path, headers=headers, json={"text": MESSAGE})
        latest = observer.scalar(select(func.clock_timestamp()))

    assert response.status_code == 201
    after, messages = _snapshot(engine)
    assert before == after
    assert messages[:-1] == previous
    stored = messages[-1]
    assert stored.ticket_id == ticket.id
    assert stored.author_id == agents["nivel-dos"]
    assert stored.text == MESSAGE
    assert earliest <= stored.registered_at <= latest
    result = response.json()
    assert result == {"text": MESSAGE, "registered_at": result["registered_at"], "author_id": stored.author_id}
    date = datetime.fromisoformat(result["registered_at"])
    assert date.tzinfo == UTC and date == stored.registered_at


def test_r3_r4_permissions_and_missing_ticket(auth_context, response_path, support_headers, client_headers, subtests):
    client, engine = auth_context
    path = response_path(level=2)
    before = _snapshot(engine)
    for headers, status in [
        ({}, 401), ({"Authorization": "Bearer invalid"}, 401),
        (client_headers, 403), (session_for(engine, "operaciones-demo"), 403), (support_headers, 403),
    ]:
        with subtests.test(status=status):
            response = client.post(path, headers=headers, json={"text": MESSAGE})
            assert response.status_code == status
            assert MESSAGE not in response.text
    missing = client.post("/tickets/9223372036854775807/responses", headers=support_headers, json={"text": MESSAGE})
    assert missing.status_code == 404
    assert missing.json() == {"detail": {"code": "ticket_not_found"}}
    assert _snapshot(engine) == before


@pytest.mark.parametrize("closed", [False, True])
def test_r5_reject_closed_or_acknowledgment_only(auth_context, response_path, support_headers, closed):
    client, engine = auth_context
    fields = {"status": "cerrado", "closed_at": datetime.now(UTC)} if closed else {}
    path = response_path(answered=closed, **fields)
    before = _snapshot(engine)
    response = client.post(path, headers=support_headers, json={"text": MESSAGE})
    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "ticket_closed" if closed else "first_response_required"}}
    assert _snapshot(engine) == before


def test_r6_invalid_body_never_appends(auth_context, support_headers, response_path, subtests):
    client, engine = auth_context
    path = response_path()
    before = _snapshot(engine)
    for body in [
        {}, {"text": 1}, {"text": ""}, {"text": " \t "}, {"text": "x\0y"},
        {"text": MESSAGE, "author_id": 1}, {"text": MESSAGE, "registered_at": "2026-01-01T00:00:00Z"},
    ]:
        with subtests.test(fields=list(body)):
            result = client.post(path, headers=support_headers, json=body)
            assert result.status_code == 422
            assert MESSAGE not in result.text
    assert _snapshot(engine) == before


def test_post_response_openapi():
    operation = app.openapi()["paths"]["/tickets/{id}/responses"]["post"]
    assert operation["requestBody"]["required"]
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert schema["required"] == ["text"]
    assert schema["additionalProperties"] is False
    assert set(operation["responses"]) >= {"201", "401", "403", "404", "409", "422"}
