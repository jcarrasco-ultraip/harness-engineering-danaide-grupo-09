from datetime import UTC, datetime, timedelta

from auth_helpers import insert_tickets, session_for, ticket_rows
from sqlalchemy import update

from app.main import app
from app.models import Ticket, TicketResponse


def _history(client, path, headers):
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    return response.json()


def _message(text, instant, **fields):
    return {"text": text, "registered_at": instant.isoformat().replace("+00:00", "Z"), **fields}


def test_r9_r10_r11_empty_then_new_first_response(ticket_sessions, agents, valid_ticket_payload):
    client, _, headers = ticket_sessions
    owner = headers["cliente-10001"]
    created = client.post("/tickets", headers=owner, json=valid_ticket_payload)
    assert created.status_code == 201
    ticket = f"/tickets/{created.json()['id']}"
    path = f"{ticket}/responses"
    assert client.get(ticket, headers=owner).json()["receipt_acknowledgment"]
    assert _history(client, path, owner) == {"items": []}

    support = headers["soporte-demo"]
    first = client.post(f"{ticket}/first-response", headers=support, json={"text": "Revisamos el acceso."})
    assert first.status_code == 201
    assert _history(client, path, support) == {"items": [{**first.json(), "author_id": agents["soporte-demo"]}]}
    assert _history(client, path, owner) == {"items": [first.json()]}


def test_r9_r10_r11_stable_history_after_reassignment_and_closure(ticket_sessions, agents, valid_ticket_payload):
    client, engine, headers = ticket_sessions
    start = datetime(2026, 1, 1, 12, tzinfo=UTC)
    tied = start + timedelta(minutes=20)
    last = tied + timedelta(minutes=5)
    (ticket, other) = insert_tickets(engine, [
        {**valid_ticket_payload, "client_id": client_id, "level": 2, "created_at": start - timedelta(hours=1),
         "first_response_text": "Anterior", "first_response_at": start, "assignee_id": agents["nivel-dos"]}
        for client_id in (10001, 10002)
    ])
    path = f"/tickets/{ticket['id']}/responses"
    with engine.begin() as conn:
        for item, name, message, at in [
            (ticket, "nivel-tres", "Final", last),
            (ticket, "nivel-dos", "Primero", tied),
            (other, "nivel-dos", "Ajeno", tied),
            (ticket, "nivel-tres", "Segundo", tied),
        ]:
            conn.execute(TicketResponse.__table__.insert().values(
                ticket_id=item["id"], author_id=agents[name], text=message, registered_at=at,
            ))
        conn.execute(update(Ticket).where(Ticket.id == ticket["id"]).values(assignee_id=agents["nivel-tres"]))

    expected = [
        _message("Anterior", start, author_id=None),
        _message("Primero", tied, author_id=agents["nivel-dos"]),
        _message("Segundo", tied, author_id=agents["nivel-tres"]),
        _message("Final", last, author_id=agents["nivel-tres"]),
    ]
    public = [{"text": item["text"], "registered_at": item["registered_at"]} for item in expected]
    support = headers["soporte-demo"]
    assert _history(client, path, support) == {"items": expected}
    closed = client.post(f"/tickets/{ticket['id']}/close", headers=session_for(engine, "nivel-dos"))
    assert closed.status_code == 200
    before = ticket_rows(engine)
    assert _history(client, path, support) == {"items": expected}
    assert _history(client, path, headers["cliente-10001"]) == {"items": public}
    assert ticket_rows(engine) == before


def test_r12_history_hides_foreign_tickets_and_denies_other_roles(ticket_sessions, valid_ticket_payload):
    client, engine, headers = ticket_sessions
    (ticket,) = insert_tickets(engine, [{
        **valid_ticket_payload, "created_at": datetime.now(UTC) - timedelta(hours=1),
        "first_response_text": "Mensaje privado", "first_response_at": datetime.now(UTC),
    }])
    path = f"/tickets/{ticket['id']}/responses"
    foreign = headers["cliente-10002"]
    missing = client.get("/tickets/9223372036854775807/responses", headers=foreign)
    hidden = client.get(path, headers=foreign)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json() == {"detail": {"code": "ticket_not_found"}}
    for credentials, status in [
        ({}, 401), ({"Authorization": "Bearer invalid"}, 401), (session_for(engine, "operaciones-demo"), 403),
    ]:
        denied = client.get(path, headers=credentials)
        assert denied.status_code == status
        assert "Mensaje privado" not in denied.text


def test_history_openapi_describes_both_roles():
    api = app.openapi()
    responses = api["paths"]["/tickets/{id}/responses"]["get"]["responses"]
    assert set(responses) >= {"200", "401", "403", "404", "422"}
    schema = responses["200"]["content"]["application/json"]["schema"]
    models = api["components"]["schemas"]

    def resolve(ref):
        return models[ref["$ref"].split("/")[-1]]

    items = [resolve(variant)["properties"]["items"]["items"] for variant in schema["anyOf"]]
    assert {frozenset(resolve(item)["required"]) for item in items} == {
        frozenset(("text", "registered_at")), frozenset(("text", "registered_at", "author_id")),
    }
