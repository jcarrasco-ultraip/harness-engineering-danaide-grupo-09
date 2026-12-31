import json
from datetime import datetime

import pytest
from auth_helpers import ticket_rows
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.main import app

REPORTER_FIELDS = {"reporter_name", "reporter_contact"}


@pytest.mark.parametrize(("actor", "contact"), [
    ("cliente-10001", " Interno 123 "),
    ("soporte-demo", "mesa@example.invalid"),
])
def test_r1_r4_r7_r8_store_until_close(ticket_sessions, valid_ticket_payload, actor, contact):
    client, engine, headers = ticket_sessions
    payload = {**valid_ticket_payload, "reporter_name": " Persona sintética Ñ ", "reporter_contact": contact}
    created = client.post("/tickets", headers=headers[actor], json=payload)
    assert created.status_code == 201
    assert REPORTER_FIELDS.isdisjoint(created.json())
    (before,) = ticket_rows(engine)
    assert before.reporter_name == payload["reporter_name"]
    assert before.reporter_contact == contact

    closed = client.post(f"/tickets/{before.id}/close", headers=headers["soporte-demo"])
    assert closed.status_code == 200
    assert set(closed.json()) == {"status", "closed_at"}
    (after,) = ticket_rows(engine)
    assert after._mapping == {
        **before._mapping, "status": "cerrado", "closed_at": datetime.fromisoformat(closed.json()["closed_at"]),
        "reporter_name": None, "reporter_contact": None,
    }


def test_r2_r6_invalid_reporter_rejected_without_echo(auth_context, client_headers, valid_ticket_payload, subtests):
    client, engine = auth_context
    payload = {**valid_ticket_payload, "reporter_name": "private-name", "reporter_contact": "private-contact"}

    def reject(body, fields):
        response = client.post("/tickets", headers=client_headers, content=json.dumps(body))
        assert response.status_code == 422
        assert {tuple(error["loc"]) for error in response.json()["detail"]} == {("body", field) for field in fields}
        assert "private-" not in response.text

    reject({k: v for k, v in payload.items() if k not in REPORTER_FIELDS}, REPORTER_FIELDS)
    for field in sorted(REPORTER_FIELDS):
        with subtests.test(field=field, case="missing"):
            reject({k: v for k, v in payload.items() if k != field}, {field})
        for invalid in (None, 17, "", " \t\n\u00a0", "private-\x00", "private-\ud800"):
            with subtests.test(field=field, value=repr(invalid)):
                reject({**payload, field: invalid}, {field})
    assert ticket_rows(engine) == []


def test_r1_r7_reporter_constraints(auth_context, client_headers, valid_ticket_payload):
    client, engine = auth_context
    response = client.post("/tickets", headers=client_headers, json=valid_ticket_payload)
    assert response.status_code == 201
    with engine.begin() as conn:
        for change in ("reporter_name = NULL", "reporter_contact = NULL", "status = 'cerrado', closed_at = now()"):
            with pytest.raises(IntegrityError) as error, conn.begin_nested():
                conn.execute(text(f"UPDATE tickets SET {change} WHERE id = :id"), {"id": response.json()["id"]})
            assert error.value.orig.diag.constraint_name == "ck_tickets_reporter"


def test_r1_r4_creation_openapi():
    api = app.openapi()
    operation = api["paths"]["/tickets"]["post"]
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert REPORTER_FIELDS <= set(schema["required"])
    for field in REPORTER_FIELDS:
        assert schema["properties"][field]["type"] == "string"
        assert schema["properties"][field]["minLength"] == 1
    ref = operation["responses"]["201"]["content"]["application/json"]["schema"]["$ref"]
    assert REPORTER_FIELDS.isdisjoint(api["components"]["schemas"][ref.split("/")[-1]]["properties"])
