from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from auth_helpers import SYNTHETIC_PASSWORDS, login_as, ticket_rows
from fastapi.testclient import TestClient
from sqlalchemy import Select, event, func, select
from sqlalchemy.engine import Engine

from app import auth
from app.auth import AuthenticatedIdentity, find_active_session_identity
from app.main import app
from app.models import Category, Identity, Session, Ticket


TICKET_ROUTES = (
    pytest.param("POST", "/tickets", id="create"),
    pytest.param("GET", "/tickets", id="list"),
    pytest.param("GET", "/tickets/{id}", id="detail"),
)


@pytest.fixture
def ticket_auth_context(
    auth_context: tuple[TestClient, Engine],
) -> tuple[TestClient, Engine, int]:
    client, engine = auth_context
    with engine.begin() as connection:
        category_id = connection.execute(
            select(Category.id).where(Category.name == "Accesos")
        ).scalar_one()
        ticket_id = connection.execute(
            Ticket.__table__
            .insert()
            .values(
                client_id=10001,
                category_id=category_id,
                priority="Alta",
                description="synthetic-existing-ticket",
            )
            .returning(Ticket.id)
        ).scalar_one()
    return client, engine, ticket_id


def test_r1_login_authenticates_seeded_roles_and_binds_client(
    auth_context: tuple[TestClient, Engine],
) -> None:
    client, engine = auth_context
    accounts = (
        (
            "cliente-10001",
            SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10001"],
            "client",
            10001,
        ),
        (
            "cliente-10002",
            SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10002"],
            "client",
            10002,
        ),
        (
            "soporte-demo",
            SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_SUPPORT"],
            "support",
            None,
        ),
        (
            "operaciones-demo",
            SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_OPERATIONS"],
            "operations",
            None,
        ),
    )
    access_tokens: set[str] = set()

    for position, (username, password, expected_role, expected_client_id) in enumerate(
        accounts,
        start=1,
    ):
        response = client.post(
            "/auth/login",
            json={"username": username, "password": password},
        )

        assert response.status_code == 200
        payload = response.json()
        access_token = payload["access_token"]
        assert isinstance(access_token, str) and access_token
        assert access_token != password
        assert access_token not in access_tokens
        access_tokens.add(access_token)
        assert payload["token_type"] == "Bearer"
        assert payload["expires_in"] == 3600

        with engine.connect() as connection:
            session = connection.execute(
                select(
                    Session.token_hash,
                    Session.created_at,
                    Session.expires_at,
                    Identity.role,
                    Identity.client_id,
                )
                .join(Identity, Session.identity_id == Identity.id)
                .order_by(Session.id.desc())
                .limit(1)
            ).mappings().one()
            session_count = connection.scalar(
                select(func.count()).select_from(Session)
            )

        assert session_count == position
        assert session["role"] == expected_role
        assert session["client_id"] == expected_client_id
        assert session["token_hash"] != access_token
        assert len(session["token_hash"]) == 64
        assert session["created_at"].tzinfo is not None
        assert session["expires_at"].tzinfo is not None
        assert abs(
            (session["expires_at"] - session["created_at"]).total_seconds() - 3600
        ) <= 5

    assert len(access_tokens) == len(accounts)


def test_r2_unknown_username_and_wrong_password_return_identical_errors(
    auth_context: tuple[TestClient, Engine],
) -> None:
    client, engine = auth_context
    unknown_username = client.post(
        "/auth/login",
        json={"username": "no-existe", "password": "synthetic-invalid-password"},
    )
    wrong_password = client.post(
        "/auth/login",
        json={
            "username": "cliente-10001",
            "password": "synthetic-invalid-password",
        },
    )

    assert unknown_username.status_code == 401
    assert wrong_password.status_code == 401
    assert unknown_username.json() == wrong_password.json()
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(Session)) == 0


def test_login_validation_error_does_not_echo_password() -> None:
    password_marker = "SYNTHETIC_LOGIN_PASSWORD_MARKER_42"

    response = TestClient(app).post(
        "/auth/login",
        json={
            "username": "cliente-10001",
            "password": {"marker": password_marker},
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
    assert password_marker not in response.text


def test_login_validation_does_not_echo_submitted_values() -> None:
    submitted_username = "synthetic-validation-marker"

    with TestClient(app) as client:
        response = client.post("/auth/login", json={"username": submitted_username})

    assert response.status_code == 422
    assert "password" in response.text
    assert submitted_username not in response.text, "Validation echoed submitted input"


@pytest.mark.parametrize("ttl", ["0", "not-a-number", "86400000000000"])
def test_startup_rejects_invalid_session_ttl(ttl: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MDA_SESSION_TTL_SECONDS", ttl)

    with pytest.raises(RuntimeError, match="MDA_SESSION_TTL_SECONDS"):
        with TestClient(app):
            pass


def test_login_uses_session_ttl_configured_at_startup(
    seeded_auth_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MDA_SESSION_TTL_SECONDS", "90")

    with TestClient(app) as client:
        monkeypatch.setenv("MDA_SESSION_TTL_SECONDS", "600")
        response = client.post(
            "/auth/login",
            json={
                "username": "cliente-10001",
                "password": SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10001"],
            },
        )

    assert response.status_code == 200
    assert response.json()["expires_in"] == 90
    with seeded_auth_engine.connect() as connection:
        created_at, expires_at = connection.execute(
            select(Session.created_at, Session.expires_at)
        ).one()
    assert abs((expires_at - created_at).total_seconds() - 90) <= 5


@pytest.mark.parametrize("database_url", [None, "invalid database URL"], ids=["missing", "invalid"])
@pytest.mark.parametrize(("method", "path"), TICKET_ROUTES)
def test_r3_anonymous_requests_do_not_require_database_configuration(
    monkeypatch: pytest.MonkeyPatch, database_url: str | None, method: str, path: str,
) -> None:
    if database_url is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", database_url)

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.request(method, path.format(id=1))

    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "authentication_required"}}
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(("method", "path"), TICKET_ROUTES)
@pytest.mark.parametrize("credential", ["missing", "wrong-scheme", "malformed", "unknown", "expired"])
def test_r3_ticket_routes_require_active_sessions(
    ticket_auth_context: tuple[TestClient, Engine, int], method: str, path: str, credential: str
) -> None:
    client, engine, ticket_id = ticket_auth_context
    headers = {
        "missing": {},
        "wrong-scheme": {"Authorization": "Basic synthetic-credential"},
        "malformed": {"Authorization": "Bearer synthetic malformed token"},
        "unknown": {"Authorization": "Bearer " + "A" * 43},
    }
    if credential == "expired":
        token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
        expired_at = datetime.now(UTC) - timedelta(seconds=1)
        with engine.begin() as connection:
            connection.execute(Session.__table__.update().values(expires_at=expired_at))
        headers[credential] = {"Authorization": f"Bearer {token}"}

    before = ticket_rows(engine)
    response = client.request(method, path.format(id=ticket_id), headers=headers[credential])

    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "authentication_required"}}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert ticket_rows(engine) == before


@pytest.mark.parametrize(("method", "path"), TICKET_ROUTES)
def test_r4_ticket_routes_deny_operations(
    ticket_auth_context: tuple[TestClient, Engine, int], method: str, path: str
) -> None:
    client, engine, ticket_id = ticket_auth_context
    token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    before = ticket_rows(engine)

    response = client.request(
        method, path.format(id=ticket_id), headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "forbidden"}}
    assert ticket_rows(engine) == before


def test_r3_ticket_session_is_inactive_at_expiration(
    auth_context: tuple[TestClient, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, engine = auth_context
    token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    with engine.connect() as connection:
        identity_id, expires_at = connection.execute(
            select(Session.identity_id, Session.expires_at)
        ).one()

    clock = Mock(wraps=datetime)
    monkeypatch.setattr(auth, "datetime", clock)

    clock.now.return_value = expires_at - timedelta(microseconds=1)
    assert find_active_session_identity(engine, token) == AuthenticatedIdentity(
        identity_id=identity_id, role="client", client_id=10001
    )
    clock.now.return_value = expires_at
    assert find_active_session_identity(engine, token) is None


def test_r3_rejects_session_expiring_during_lookup(
    ticket_auth_context: tuple[TestClient, Engine, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, engine, _ = ticket_auth_context
    token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    with engine.connect() as connection:
        expires_at = connection.execute(select(Session.expires_at)).scalar_one()

    clock = Mock(wraps=datetime)
    clock.now.return_value = expires_at - timedelta(microseconds=1)
    monkeypatch.setattr(auth, "datetime", clock)

    def expire_after_identity_lookup(_connection, statement, *_args):
        if isinstance(statement, Select) and statement.selected_columns.contains_column(
            Identity.__table__.c.id
        ):
            clock.now.return_value = expires_at

    event.listen(Engine, "after_execute", expire_after_identity_lookup)
    try:
        response = client.get("/tickets", headers={"Authorization": f"Bearer {token}"})
    finally:
        event.remove(Engine, "after_execute", expire_after_identity_lookup)

    assert clock.now.return_value == expires_at
    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "authentication_required"}}
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_r18_support_can_list_tickets_without_modifying_them(
    ticket_auth_context: tuple[TestClient, Engine, int],
) -> None:
    client, engine, ticket_id = ticket_auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    before = ticket_rows(engine)

    response = client.get("/tickets", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert [ticket["id"] for ticket in body["items"]] == [ticket_id]
    assert body["total"] == 1
    assert ticket_rows(engine) == before


@pytest.mark.parametrize(("method", "path"), TICKET_ROUTES)
def test_ticket_routes_document_bearer_access_errors(method: str, path: str) -> None:
    schema = app.openapi()
    assert schema["components"]["securitySchemes"]["TicketBearer"] == {
        "type": "http",
        "scheme": "bearer",
    }
    operation = schema["paths"][path][method.lower()]
    assert {"TicketBearer": []} in operation["security"]

    responses = operation["responses"]
    for status_code, code in (("401", "authentication_required"), ("403", "forbidden")):
        body = responses[status_code]["content"]["application/json"]["schema"]
        assert body["type"] == "object"
        assert "detail" in body["required"]
        detail = body["properties"]["detail"]
        assert detail["type"] == "object"
        assert "code" in detail["required"]
        assert detail["properties"]["code"] == {"type": "string", "const": code}

    assert responses["401"]["headers"]["WWW-Authenticate"]["schema"] == {
        "type": "string",
        "const": "Bearer",
    }
