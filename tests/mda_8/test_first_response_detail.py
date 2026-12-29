from datetime import datetime, timedelta

import pytest
from auth_helpers import SYNTHETIC_PASSWORDS, login_as
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.main import app
from app.models import Ticket
from app.seed import seed_initial_data


@pytest.fixture
def response_detail_context(auth_context, valid_ticket_payload):
    client, engine = auth_context
    identities = {
        "owner": ("cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001"),
        "support": ("soporte-demo", "MDA_SEED_PASSWORD_SUPPORT"),
    }
    headers = {
        role: {"Authorization": f"Bearer {login_as(client, username, password)}"}
        for role, (username, password) in identities.items()
    }
    created = client.post("/tickets", headers=headers["owner"], json=valid_ticket_payload)
    assert created.status_code == 201
    return client, engine, headers, created.json()


def test_r8_r9_r12_authorized_detail_shows_receipt_before_and_after_first_response(response_detail_context):
    client, engine, headers, created = response_detail_context
    path = f"/tickets/{created['id']}"
    created_at = datetime.fromisoformat(created["created_at"])
    pending_sla = {
        "first_response": {
            "due_at": (created_at + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "status": "pendiente",
        },
        "resolution": {
            "due_at": (created_at + timedelta(hours=8)).isoformat().replace("+00:00", "Z"),
            "status": "pendiente",
        },
    }
    pending = {
        **created,
        "receipt_acknowledgment": "Recibimos tu solicitud.",
        "first_response": None,
        "closed_at": None,
        "sla": pending_sla,
    }
    for role in ("owner", "support"):
        response = client.get(path, headers=headers[role])
        assert response.status_code == 200
        assert response.json() == pending

    registered = client.post(
        f"{path}/first-response", headers=headers["support"], json={"text": "Estamos revisando el acceso."},
    )
    assert registered.status_code == 201
    with engine.begin() as connection:
        connection.execute(update(Ticket).where(Ticket.id == created["id"]).values(level=2))

    answered_sla = {**pending_sla, "first_response": {**pending_sla["first_response"], "status": "cumplido"}}
    for role in ("owner", "support"):
        response = client.get(path, headers=headers[role])
        assert response.status_code == 200
        assert response.json() == {**pending, "level": 2, "first_response": registered.json(), "sla": answered_sla}

    listed = client.get("/tickets", headers=headers["owner"])
    assert listed.status_code == 200
    assert listed.json()["items"] == [{**created, "level": 2}]


def test_r10_detail_keeps_first_response_private_from_other_clients_and_disallowed_roles(response_detail_context):
    client, _engine, headers, created = response_detail_context
    path = f"/tickets/{created['id']}"
    registered = client.post(
        f"{path}/first-response", headers=headers["support"], json={"text": "Resultado sintético privado."},
    )
    assert registered.status_code == 201

    other = login_as(client, "cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002")
    other_headers = {"Authorization": f"Bearer {other}"}
    foreign = client.get(path, headers=other_headers)
    missing = client.get(f"/tickets/{2**63-1}", headers=other_headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content
    assert foreign.json() == {"detail": {"code": "ticket_not_found"}}
    assert client.get(path).status_code == 401
    token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    operations = client.get(path, headers={"Authorization": f"Bearer {token}"})
    assert operations.status_code == 403
    assert operations.json() == {"detail": {"code": "forbidden"}}


def test_r1_r8_r9_r12_legacy_ticket_stores_and_shows_first_response_without_receipt(legacy_ticket_at_head):
    engine, legacy = legacy_ticket_at_head
    seed_initial_data(engine, SYNTHETIC_PASSWORDS)
    path = f"/tickets/{legacy['id']}"
    with TestClient(app) as client:
        token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
        headers = {"Authorization": f"Bearer {token}"}
        pending = client.get(path, headers=headers)
        assert pending.status_code == 200
        assert pending.json()["receipt_acknowledgment"] is None
        assert pending.json()["first_response"] is None

        registered = client.post(f"{path}/first-response", headers=headers, json={"text": "Revisamos el acceso."})
        assert registered.status_code == 201
        answered = client.get(path, headers=headers)
        assert answered.status_code == 200
        pending_ticket = pending.json()
        pending_sla = pending_ticket["sla"]
        answered_sla = {**pending_sla, "first_response": {**pending_sla["first_response"], "status": "cumplido"}}
        assert answered.json() == {**pending_ticket, "first_response": registered.json(), "sla": answered_sla}

    with engine.connect() as connection:
        ticket = connection.execute(select(Ticket.__table__).where(Ticket.id == legacy["id"])).mappings().one()
    assert ticket["first_response_text"] == registered.json()["text"]
    assert ticket["first_response_at"] == datetime.fromisoformat(registered.json()["registered_at"])
    assert ticket["receipt_acknowledged"] is False
