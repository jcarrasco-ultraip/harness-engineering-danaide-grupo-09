from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from sys import get_int_max_str_digits
from time import monotonic, sleep

import pytest
from auth_helpers import SYNTHETIC_PASSWORDS, login_as, ticket_rows
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from app.main import app
from app.models import Identity, Ticket
from app.seed import seed_initial_data


@pytest.fixture
def response_context(auth_context, valid_ticket_payload):
    client, engine = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post("/tickets", headers=headers, json=valid_ticket_payload)
    assert created.status_code == 201
    return client, engine, headers, created.json()["id"]


def test_r1_r2_records_first_response_with_server_date_and_preserves_ticket(response_context):
    client, engine, headers, ticket_id = response_context
    before = dict(ticket_rows(engine)[0]._mapping)
    message = "  Recibimos tu solicitud. Á  "
    with engine.connect() as observer:
        earliest = observer.scalar(text("SELECT clock_timestamp()"))
        response = client.post(f"/tickets/{ticket_id}/first-response", headers=headers, json={"text": message})
        latest = observer.scalar(text("SELECT clock_timestamp()"))

    assert response.status_code == 201
    payload = response.json()
    assert payload["text"] == message
    registered_at = datetime.fromisoformat(payload["registered_at"])
    assert registered_at.tzinfo == UTC
    assert earliest <= registered_at <= latest
    assert dict(ticket_rows(engine)[0]._mapping) == {
        **before, "first_response_text": message, "first_response_at": registered_at,
    }


def test_r1_support_can_respond_to_a_lower_level_ticket(response_context):
    client, engine, headers, ticket_id = response_context
    with engine.begin() as connection:
        connection.execute(update(Identity).where(Identity.username == "soporte-demo").values(support_level=2))

    response = client.post(f"/tickets/{ticket_id}/first-response", headers=headers, json={"text": "Revisamos el acceso."})

    assert response.status_code == 201


def test_r1_first_response_can_be_registered_for_a_migrated_ticket(migrated_legacy_ticket):
    engine, previous_ticket = migrated_legacy_ticket
    seed_initial_data(engine, SYNTHETIC_PASSWORDS)
    ticket_id = previous_ticket["id"]
    with TestClient(app) as client:
        token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
        response = client.post(
            f"/tickets/{ticket_id}/first-response",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": "Confirmamos el diagnóstico del ticket migrado."},
        )

    assert response.status_code == 201
    with engine.connect() as connection:
        ticket = connection.execute(select(Ticket.__table__).where(Ticket.id == ticket_id)).mappings().one()
    assert ticket["first_response_text"] == response.json()["text"]
    assert ticket["first_response_at"] == datetime.fromisoformat(response.json()["registered_at"])
    assert ticket["receipt_acknowledged"] is False


def test_r3_first_response_rejects_missing_sessions_wrong_roles_and_lower_levels(response_context):
    client, engine, support_headers, ticket_id = response_context
    customer = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    operations = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    with engine.begin() as connection:
        connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(level=2))
    before = ticket_rows(engine)
    path = f"/tickets/{ticket_id}/first-response"

    for headers, status in (
        ({}, 401), ({"Authorization": "Bearer invalid-session"}, 401),
        ({"Authorization": f"Bearer {customer}"}, 403),
        ({"Authorization": f"Bearer {operations}"}, 403), (support_headers, 403),
    ):
        response = client.post(path, headers=headers, json={"text": "Revisamos el acceso."})
        assert response.status_code == status
        assert response.json()["detail"]["code"] == ("authentication_required" if status == 401 else "forbidden")

    assert ticket_rows(engine) == before


def test_r4_first_response_returns_not_found_for_missing_ticket(response_context):
    client, engine, headers, _ = response_context
    before = ticket_rows(engine)
    response = client.post(f"/tickets/{2**63-1}/first-response", headers=headers, json={"text": "Hay novedades."})
    assert response.status_code == 404
    assert response.json() == {"detail": {"code": "ticket_not_found"}}
    assert ticket_rows(engine) == before


@pytest.mark.parametrize("body", [{}, {"text": None}, {"text": 123}, {"text": ""}, {"text": " \t\n"},
                                  {"text": "sample\x00"}, {"text": "  sample  ", "registered_at": "synthetic-value"}])
def test_r5_first_response_rejects_invalid_text_or_client_date(response_context, body):
    client, engine, headers, ticket_id = response_context
    before = ticket_rows(engine)
    response = client.post(f"/tickets/{ticket_id}/first-response", headers=headers, json=body)
    assert response.status_code == 422
    assert "synthetic-value" not in response.text
    assert ticket_rows(engine) == before


@pytest.mark.skipif(get_int_max_str_digits() == 0, reason="Python's integer decoding limit is disabled")
def test_r5_first_response_rejects_numbers_exceeding_json_decoder_limit(response_context):
    client, engine, headers, ticket_id = response_context
    before = ticket_rows(engine)
    number = "9" * (get_int_max_str_digits() + 1)

    response = client.post(
        f"/tickets/{ticket_id}/first-response",
        headers={**headers, "Content-Type": "application/json"},
        content='{"text":' + number + "}",
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": [{"type": "json_invalid", "loc": ["body"], "msg": "Body must be valid JSON"}]
    }
    assert ticket_rows(engine) == before


def test_r6_first_response_rejects_closed_ticket_or_second_write(response_context):
    client, engine, headers, ticket_id = response_context
    path = f"/tickets/{ticket_id}/first-response"
    created = client.post(path, headers=headers, json={"text": "Primera respuesta."})
    assert created.status_code == 201
    before = ticket_rows(engine)
    repeated = client.post(path, headers=headers, json={"text": "Otro mensaje."})
    assert repeated.status_code == 409
    assert repeated.json() == {"detail": {"code": "first_response_exists"}}
    assert ticket_rows(engine) == before

    with engine.begin() as connection:
        closed_id = connection.scalar(
            Ticket.__table__.insert().from_select(
                ["client_id", "category_id", "priority", "description"],
                select(Ticket.client_id, Ticket.category_id, Ticket.priority, Ticket.description).where(
                    Ticket.id == ticket_id
                ),
            ).returning(Ticket.id)
        )
        connection.execute(update(Ticket).where(Ticket.id == closed_id).values(status="cerrado"))
    before = ticket_rows(engine)
    closed = client.post(f"/tickets/{closed_id}/first-response", headers=headers, json={"text": "Otro mensaje."})
    assert closed.status_code == 409
    assert closed.json() == {"detail": {"code": "ticket_closed"}}
    assert ticket_rows(engine) == before


def test_r2_r7_concurrent_registration_uses_clock_after_wait_and_writes_once(response_context):
    client, engine, headers, ticket_id = response_context
    path = f"/tickets/{ticket_id}/first-response"
    blocked_by_holder = text(
        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
        "WHERE datname = current_database() AND :holder = ANY(pg_blocking_pids(pid)))"
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        with engine.begin() as holder, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            holder.execute(select(Ticket.id).where(Ticket.id == ticket_id).with_for_update())
            holder_pid = holder.scalar(text("SELECT pg_backend_pid()"))
            requests = [
                executor.submit(client.post, path, headers=headers, json={"text": message})
                for message in ("Primera respuesta A.", "Primera respuesta B.")
            ]
            deadline = monotonic() + 10
            while not observer.scalar(blocked_by_holder, {"holder": holder_pid}):
                if all(request.done() for request in requests):
                    pytest.fail(f"Neither request waited for the lock: {[r.result().status_code for r in requests]}")
                assert monotonic() < deadline, "Neither request was observed waiting for the ticket lock"
                sleep(0.01)
            before_release = holder.scalar(text("SELECT clock_timestamp()"))

        responses = [request.result(timeout=10) for request in requests]

    assert sorted(response.status_code for response in responses) == [201, 409]
    success = next(response.json() for response in responses if response.status_code == 201)
    registered_at = datetime.fromisoformat(success["registered_at"])
    assert registered_at >= before_release
    ticket = ticket_rows(engine)[0]._mapping
    assert ticket["first_response_at"] == registered_at
    assert ticket["first_response_text"] == success["text"]
