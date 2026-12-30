from contextlib import contextmanager
import hashlib
import logging
import os
from pathlib import Path
import subprocess
import sys

import pytest
from auth_helpers import SYNTHETIC_PASSWORDS, login_as
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_ticket_restart import running_api

from app import auth
from app.main import app
from app.models import Identity, Session


PASSWORD_MARKER = "SYNTHETIC_PRIVATE_PASSWORD_T20"
DESCRIPTION_MARKER = "SYNTHETIC_PRIVATE_DESCRIPTION_T20"
TOKEN_MARKER = "SYNTHETIC_PRIVATE_TOKEN_T20"
RUNTIME_SECRET = "SYNTHETIC_RUNTIME_SECRET_T20"
DATABASE_ERROR = "SYNTHETIC_PRIVATE_DATABASE_ERROR_T20"


def server_logs(caplog):
    formatter = logging.Formatter()
    return "\n".join(
        formatter.format(record)
        for record in caplog.records
        if record.name.startswith(("app.", "uvicorn.", "sqlalchemy."))
    )


def assert_private_values_absent(text, values):
    for value in values:
        assert value not in text


def assert_generic_failure(response):
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": {"code": "internal_error"}}


@contextmanager
def rejected_session_writes(engine):
    """Make a real PostgreSQL commit error contain private diagnostic data."""
    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE FUNCTION reject_confidentiality_session() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'SYNTHETIC_PRIVATE_DATABASE_ERROR_T20: %%; SYNTHETIC_RUNTIME_SECRET_T20',
                    NEW.token_hash USING ERRCODE = '23514';
            END;
            $$
            """
        )
        connection.exec_driver_sql(
            """
            CREATE CONSTRAINT TRIGGER reject_confidentiality_session
            AFTER INSERT ON sessions DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION reject_confidentiality_session()
            """
        )
    try:
        yield
    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql("DROP TRIGGER reject_confidentiality_session ON sessions")
            connection.exec_driver_sql("DROP FUNCTION reject_confidentiality_session()")


@pytest.mark.parametrize("sql_log_level", [logging.INFO, logging.DEBUG], ids=["info", "debug"])
def test_r1_login_does_not_log_credentials_or_session_hashes(auth_context, caplog, sql_log_level):
    client, engine = auth_context
    username = "cliente-10001"
    password = SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10001"]
    with engine.connect() as connection:
        password_hash = connection.scalar(select(Identity.password_hash).where(Identity.username == username))

    with caplog.at_level(sql_log_level, logger="sqlalchemy.engine"):
        response = client.post("/auth/login", json={"username": username, "password": password})

    assert response.status_code == 200
    token = response.json()["access_token"]
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    assert any(
        record.name.startswith("sqlalchemy.engine")
        and record.levelno == logging.INFO
        and "SELECT identities" in record.getMessage()
        for record in caplog.records
    )
    assert not any(
        record.name.startswith("sqlalchemy.engine") and record.levelno == logging.DEBUG
        for record in caplog.records
    )
    assert_private_values_absent(server_logs(caplog), [username, password, password_hash, token, token_hash])
    assert_private_values_absent(response.text, [password, password_hash, token_hash])


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"username": RUNTIME_SECRET, "password": PASSWORD_MARKER}, 401),
        ({"username": "cliente-10001", "password": PASSWORD_MARKER}, 401),
        ({"username": PASSWORD_MARKER}, 422),
        ({"username": "cliente-10001", "password": {"private": PASSWORD_MARKER}}, 422),
    ],
)
def test_r2_login_errors_and_logs_do_not_echo_credentials(auth_context, caplog, payload, status):
    client, _engine = auth_context
    caplog.set_level(logging.INFO)

    response = client.post("/auth/login", json=payload)

    assert response.status_code == status
    assert_private_values_absent(response.text + server_logs(caplog), [PASSWORD_MARKER, RUNTIME_SECRET])


def test_r3_r4_r8_r14_ticket_errors_and_logs_protect_private_data(auth_context, valid_ticket_payload, caplog):
    client, _engine = auth_context
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine")
    tokens = {
        username: login_as(client, username, password_name)
        for username, password_name in (
            ("cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001"),
            ("cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002"),
            ("soporte-demo", "MDA_SEED_PASSWORD_SUPPORT"),
            ("operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS"),
        )
    }
    headers = {username: {"Authorization": f"Bearer {token}"} for username, token in tokens.items()}
    payload = {**valid_ticket_payload, "description": DESCRIPTION_MARKER}
    created = client.post("/tickets", headers=headers["cliente-10001"], json=payload)
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    for username in ("cliente-10001", "soporte-demo"):
        detail = client.get(f"/tickets/{ticket_id}", headers=headers[username])
        listed = client.get("/tickets", headers=headers[username])
        assert detail.status_code == listed.status_code == 200
        assert detail.json()["description"] == DESCRIPTION_MARKER
        assert listed.json()["items"][0]["description"] == DESCRIPTION_MARKER

    errors = [
        (client.post("/tickets", json=payload), 401),
        (client.post("/tickets", headers={"Authorization": f"Bearer {TOKEN_MARKER}"}, json=payload), 401),
        (client.post("/tickets", headers=headers["operaciones-demo"], json=payload), 403),
        (client.get(f"/tickets/{ticket_id}", headers=headers["cliente-10002"]), 404),
        (client.get(f"/tickets/{ticket_id + 1}", headers=headers["cliente-10002"]), 404),
        (client.get(f"/tickets/{DESCRIPTION_MARKER}", headers=headers["cliente-10001"]), 422),
    ]
    assert errors[3][0].json() == errors[4][0].json() == {"detail": {"code": "ticket_not_found"}}
    for description in ({"private": DESCRIPTION_MARKER}, DESCRIPTION_MARKER + "x" * 5001):
        errors.append((client.post(
            "/tickets", headers=headers["cliente-10001"], json={**payload, "description": description}
        ), 422))
    errors.append((client.post(
        "/tickets", headers=headers["cliente-10001"], json={**payload, DESCRIPTION_MARKER: RUNTIME_SECRET}
    ), 422))
    errors.append((client.get(
        "/tickets", headers=headers["cliente-10001"], params={"category": DESCRIPTION_MARKER}
    ), 422))

    private_values = [DESCRIPTION_MARKER, TOKEN_MARKER, RUNTIME_SECRET, *tokens.values(), *SYNTHETIC_PASSWORDS.values()]
    for response, expected_status in errors:
        assert response.status_code == expected_status
        assert_private_values_absent(response.text + str(dict(response.headers)), private_values)
    assert_private_values_absent(server_logs(caplog), private_values)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/tickets"),
        ("GET", "/tickets"),
        ("GET", "/tickets/1"),
        ("GET", "/reports/open-tickets-by-level"),
    ],
)
def test_r3_unexpected_session_errors_do_not_expose_exception_details(monkeypatch, caplog, method, path):
    def failing_lookup(_token):
        raise RuntimeError(f"{DESCRIPTION_MARKER}; {PASSWORD_MARKER}; {RUNTIME_SECRET}")

    monkeypatch.setattr(auth, "find_active_session_identity", failing_lookup)
    caplog.set_level(logging.INFO)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.request(
            method, path, headers={"Authorization": f"Bearer {TOKEN_MARKER}"},
            json={"description": DESCRIPTION_MARKER},
        )

    assert_generic_failure(response)
    assert_private_values_absent(
        response.text + server_logs(caplog), [DESCRIPTION_MARKER, PASSWORD_MARKER, RUNTIME_SECRET, TOKEN_MARKER]
    )
    assert "Traceback" not in server_logs(caplog)
    assert any(record.levelno >= logging.ERROR for record in caplog.records)


def test_login_database_failure_is_confidential_and_rolls_back(seeded_auth_engine, caplog):
    engine = seeded_auth_engine
    with rejected_session_writes(engine):
        with TestClient(app, raise_server_exceptions=False) as client:
            with caplog.at_level(logging.INFO, logger="sqlalchemy.engine"):
                response = client.post(
                    "/auth/login",
                    json={"username": "cliente-10001", "password": SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10001"]},
                )

    assert_generic_failure(response)
    assert_private_values_absent(
        response.text + server_logs(caplog),
        [DATABASE_ERROR, RUNTIME_SECRET, *SYNTHETIC_PASSWORDS.values()],
    )
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(Session)) == 0
    with TestClient(app) as client:
        assert client.post(
            "/auth/login",
            json={"username": "cliente-10001", "password": SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10001"]},
        ).status_code == 200


def test_uvicorn_logs_use_route_templates_and_hide_private_values(seeded_auth_engine, valid_ticket_payload):
    logs = []
    with running_api(captured_logs=logs) as client:
        token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
        headers = {"Authorization": f"Bearer {token}"}
        created = client.post(
            "/tickets", headers=headers, json={**valid_ticket_payload, "description": DESCRIPTION_MARKER}
        )
        assert created.status_code == 201
        assert client.get(f"/tickets/{created.json()['id']}", headers=headers).status_code == 200
        assert client.get(f"/tickets/{DESCRIPTION_MARKER}", headers=headers).status_code == 422
        assert client.get(f"/{PASSWORD_MARKER}").status_code == 404
        assert client.get(
            "/tickets", headers=headers, params={"category": DESCRIPTION_MARKER, "token": token}
        ).status_code == 422
        assert client.post(
            "/auth/login", json={"username": "cliente-10001", "password": PASSWORD_MARKER}
        ).status_code == 401
        with rejected_session_writes(seeded_auth_engine):
            failed = client.post(
                "/auth/login",
                json={"username": "cliente-10001", "password": SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10001"]},
            )
            assert failed.status_code == 500

    assert_private_values_absent(logs[0], [DESCRIPTION_MARKER, PASSWORD_MARKER, token, DATABASE_ERROR, RUNTIME_SECRET])
    assert "Traceback" not in logs[0]
    assert "GET /tickets/{id} 200" in logs[0]
    assert "GET /tickets/{id} 422" in logs[0]
    assert "POST /auth/login 500" in logs[0]
    assert_generic_failure(failed)


def test_startup_configuration_errors_do_not_log_the_configured_value():
    result = subprocess.run(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "0"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "MDA_SESSION_TTL_SECONDS": RUNTIME_SECRET},
        capture_output=True, text=True, timeout=15,
    )

    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "MDA_SESSION_TTL_SECONDS must be a positive integer" in output
    assert RUNTIME_SECRET not in output


def test_unexpected_failure_contract_is_documented_for_login_and_ticket_reads():
    schema = app.openapi()
    for path, method in (("/auth/login", "post"), ("/tickets", "get"), ("/tickets/{id}", "get")):
        response = schema["paths"][path][method]["responses"]["500"]
        body = response["content"]["application/json"]["schema"]
        assert body["properties"]["detail"]["properties"]["code"]["const"] == "internal_error"


def test_creation_failure_contract_preserves_its_code_and_documents_unexpected_errors():
    response = app.openapi()["paths"]["/tickets"]["post"]["responses"]["500"]
    body = response["content"]["application/json"]["schema"]
    assert set(body["properties"]["detail"]["properties"]["code"]["enum"]) == {
        "ticket_creation_failed", "internal_error",
    }
