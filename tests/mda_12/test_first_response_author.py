from datetime import UTC, datetime

from auth_helpers import insert_tickets, session_for, ticket_rows
from ticket_concurrency import queue_ticket_mutations


def test_r2_first_response_keeps_winning_author(auth_context, agents, support_headers, valid_ticket_payload):
    client, engine = auth_context
    assignee = agents["soporte-demo"]
    (ticket,) = insert_tickets(engine, [{
        **valid_ticket_payload, "created_at": datetime.now(UTC), "assignee_id": assignee,
    }])
    first = ("first-response", session_for(engine, "nivel-dos"), {"text": "Estamos revisando."})
    second = ("first-response", support_headers, {"text": "Ya lo vimos."})

    accepted, rejected = queue_ticket_mutations(client, engine, ticket["id"], first, second)

    assert accepted.status_code == 201
    assert rejected.status_code == 409
    assert rejected.json() == {"detail": {"code": "first_response_exists"}}
    (stored,) = ticket_rows(engine)
    assert stored.assignee_id == assignee
    assert stored.first_response_text == first[2]["text"] == accepted.json()["text"]
    assert stored.first_response_at == datetime.fromisoformat(accepted.json()["registered_at"])
    assert stored.first_response_author_id == agents["nivel-dos"]
