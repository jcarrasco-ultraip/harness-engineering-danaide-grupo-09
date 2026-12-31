from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from auth_helpers import insert_tickets, session_for, ticket_rows
from sqlalchemy import literal, select
from ticket_concurrency import queue_ticket_mutations

from app import tickets
from app.models import TicketResponse


@pytest.fixture
def race(auth_context, valid_ticket_payload, support_headers):
    client, engine = auth_context
    (ticket,) = insert_tickets(engine, [{
        **valid_ticket_payload, "created_at": datetime.now(UTC) - timedelta(hours=2),
        "first_response_text": "Estamos revisando.", "first_response_at": datetime.now(UTC) - timedelta(hours=1),
    }])

    def run(first):
        second = ("responses", support_headers, {"text": "Seguimos revisando."})
        replies = queue_ticket_mutations(client, engine, ticket["id"], first, second)
        with engine.connect() as conn:
            messages = conn.execute(select(TicketResponse.__table__).order_by(TicketResponse.id)).all()
        return replies, messages

    return run


def test_r8_identical_concurrent_messages_are_both_stored(race, seeded_auth_engine, agents, monkeypatch):
    instant = datetime.now(UTC)
    functions = Mock(wraps=tickets.func)
    functions.clock_timestamp.return_value = literal(instant)
    monkeypatch.setattr(tickets, "func", functions)
    first = ("responses", session_for(seeded_auth_engine, "nivel-dos"), {"text": "Seguimos revisando."})
    before = ticket_rows(seeded_auth_engine)
    replies, messages = race(first)

    assert [reply.status_code for reply in replies] == [201, 201]
    assert [msg.author_id for msg in messages] == [agents["nivel-dos"], agents["soporte-demo"]]
    for msg, reply in zip(messages, replies, strict=True):
        assert msg.text == first[2]["text"]
        assert msg.registered_at == instant == datetime.fromisoformat(reply.json()["registered_at"])
        assert msg.author_id == reply.json()["author_id"]
    assert ticket_rows(seeded_auth_engine) == before


@pytest.mark.parametrize(("action", "body", "status", "code"), [
    ("close", None, 409, "ticket_closed"),
    ("escalate", {"target_level": 2}, 403, "forbidden"),
])
def test_r3_r5_recheck_after_waiting(race, support_headers, action, body, status, code):
    (changed, rejected), messages = race((action, support_headers, body))
    assert changed.status_code == 200
    assert rejected.status_code == status
    assert rejected.json() == {"detail": {"code": code}}
    assert not messages
