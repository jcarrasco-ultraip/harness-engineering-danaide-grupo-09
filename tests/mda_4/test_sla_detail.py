from datetime import datetime, timedelta

from alembic import command
from alembic.config import Config
from auth_helpers import SYNTHETIC_PASSWORDS, login_as, ticket_rows
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text, update
from sqlalchemy.pool import NullPool

from app.main import app
from app.models import Ticket
from app.seed import seed_initial_data


def test_r9_r10_detail_exposes_sla_for_new_open_and_closed_tickets(auth_context, valid_ticket_payload):
    client, engine = auth_context
    owner, support = _detail_headers(client)
    created = client.post("/tickets", headers=owner, json=valid_ticket_payload)
    assert created.status_code == 201
    ticket = created.json()
    assert "sla" not in ticket
    path = f"/tickets/{ticket['id']}"
    created_at = datetime.fromisoformat(ticket["created_at"])
    first_due = (created_at + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    resolution_due = (created_at + timedelta(hours=8)).isoformat().replace("+00:00", "Z")

    before = ticket_rows(engine)
    for headers in (owner, support):
        detail = client.get(path, headers=headers)
        assert detail.status_code == 200
        assert detail.json()["receipt_acknowledgment"] == "Recibimos tu solicitud."
        assert detail.json()["first_response"] is None
        assert detail.json()["sla"] == {
            "first_response": {"due_at": first_due, "status": "pendiente"},
            "resolution": {"due_at": resolution_due, "status": "pendiente"},
        }
    assert ticket_rows(engine) == before

    closed = client.post(f"{path}/close", headers=support)
    assert closed.status_code == 200
    before = ticket_rows(engine)
    for headers in (owner, support):
        detail = client.get(path, headers=headers)
        assert detail.status_code == 200
        assert detail.json()["first_response"] is None
        assert detail.json()["closed_at"] == closed.json()["closed_at"]
        assert detail.json()["sla"] == {
            "first_response": {"due_at": first_due, "status": "incumplido"},
            "resolution": {"due_at": resolution_due, "status": "cumplido"},
        }
    assert ticket_rows(engine) == before

    listed = client.get("/tickets", headers=owner)
    assert listed.status_code == 200
    assert listed.json()["items"] == [{
        **ticket,
        "status": "cerrado",
        "first_response_breach_marked": False,
        "resolution_breach_marked": False,
    }]


def test_r2_r3_r4_r10_migrated_ticket_detail_uses_original_deadlines(
    fresh_database_url, monkeypatch,
):
    url = fresh_database_url.update_query_dict({"options": "-c timezone=America/Argentina/Buenos_Aires"})
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    command.upgrade(config, "0004_ticket_closed_at")
    engine = create_engine(url, poolclass=NullPool)
    try:
        seed_initial_data(engine, SYNTHETIC_PASSWORDS)
        with engine.begin() as connection:
            inserted = connection.execute(
                text("""
                    INSERT INTO tickets (
                        client_id, category_id, priority, description, created_at, status,
                        first_response_text, first_response_at, closed_at
                    )
                    SELECT 10001, categories.id, 'Alta', 'Solicitud sintética',
                           TIMESTAMPTZ '2020-12-25 19:00:00.123456-03', sample.status,
                           sample.message, sample.answered_at, sample.closed_at
                    FROM categories CROSS JOIN (VALUES
                        ('abierto', NULL, NULL, NULL),
                        ('cerrado', 'En revisión', TIMESTAMPTZ '2020-12-25 20:00:00.123456-03',
                            TIMESTAMPTZ '2020-12-26 03:00:00.123457-03')
                    ) AS sample(status, message, answered_at, closed_at)
                    WHERE categories.name = 'Accesos'
                    RETURNING status, id
                """)
            )
            ticket_ids = dict(inserted.all())
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(
                update(Ticket).where(Ticket.id == ticket_ids["abierto"]).values(priority="Urgente", level=2)
            )

        before = ticket_rows(engine)
        with TestClient(app) as client:
            for headers in _detail_headers(client):
                opened = client.get(f"/tickets/{ticket_ids['abierto']}", headers=headers)
                closed = client.get(f"/tickets/{ticket_ids['cerrado']}", headers=headers)
                assert opened.status_code == closed.status_code == 200
                assert opened.json()["priority"] == "Urgente"
                assert opened.json()["level"] == 2
                assert opened.json()["sla"] == {
                    "first_response": {"due_at": "2020-12-25T23:00:00.123456Z", "status": "incumplido"},
                    "resolution": {"due_at": "2020-12-26T06:00:00.123456Z", "status": "incumplido"},
                }
                assert closed.json()["sla"] == {
                    "first_response": {"due_at": "2020-12-25T23:00:00.123456Z", "status": "cumplido"},
                    "resolution": {"due_at": "2020-12-26T06:00:00.123456Z", "status": "incumplido"},
                }
        assert ticket_rows(engine) == before
    finally:
        engine.dispose()


def test_r11_ticket_detail_keeps_sla_private(auth_context, valid_ticket_payload):
    client, _engine = auth_context
    owner, _support = _detail_headers(client)
    other_token = login_as(client, "cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002")
    operations_token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    created = client.post("/tickets", headers=owner, json=valid_ticket_payload)
    assert created.status_code == 201
    path = f"/tickets/{created.json()['id']}"

    other = {"Authorization": f"Bearer {other_token}"}
    foreign = client.get(path, headers=other)
    missing = client.get(f"/tickets/{2**63 - 1}", headers=other)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content
    assert foreign.json() == {"detail": {"code": "ticket_not_found"}}

    for headers in ({}, {"Authorization": "Bearer synthetic-invalid-token"}):
        anonymous = client.get(path, headers=headers)
        assert anonymous.status_code == 401
        assert anonymous.json() == {"detail": {"code": "authentication_required"}}
        assert anonymous.headers["WWW-Authenticate"] == "Bearer"
    operations = client.get(path, headers={"Authorization": f"Bearer {operations_token}"})
    assert operations.status_code == 403
    assert operations.json() == {"detail": {"code": "forbidden"}}


def _detail_headers(client):
    owner = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    support = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    return {"Authorization": f"Bearer {owner}"}, {"Authorization": f"Bearer {support}"}
