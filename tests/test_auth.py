import os
from datetime import UTC, datetime, timedelta
import hashlib
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.main import app
from app.models import Category, Identity, Session, Ticket


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TICKET_RESPONSE_FIELDS = {
    "id",
    "client_id",
    "category",
    "priority",
    "description",
    "created_at",
    "status",
    "assignee_id",
    "level",
    "items",
    "page",
    "page_size",
    "total",
}
SYNTHETIC_PASSWORDS = {
    "MDA_SEED_PASSWORD_CLIENT_10001": "synthetic-client-10001-password",
    "MDA_SEED_PASSWORD_CLIENT_10002": "synthetic-client-10002-password",
    "MDA_SEED_PASSWORD_SUPPORT": "synthetic-support-password",
    "MDA_SEED_PASSWORD_OPERATIONS": "synthetic-operations-password",
}


@pytest.fixture
def auth_context(isolated_engine: Engine):
    seed_environment = os.environ.copy()
    seed_environment.update(SYNTHETIC_PASSWORDS)
    _run_seed(seed_environment)

    with TestClient(app) as client:
        yield client, isolated_engine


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


@pytest.fixture
def ticket_access_context(
    auth_context: tuple[TestClient, Engine],
) -> tuple[TestClient, Engine, int, str, str]:
    client, engine = auth_context
    description_marker = "SYNTHETIC_T05_PRIVATE_TICKET_MARKER"
    with engine.begin() as connection:
        category_id = connection.scalar(
            select(Category.id).order_by(Category.id).limit(1)
        )
        category_name = connection.scalar(
            select(Category.name).where(Category.id == category_id)
        )
        ticket_id = connection.execute(
            Ticket.__table__
            .insert()
            .values(
                client_id=10001,
                category_id=category_id,
                priority="Media",
                description=description_marker,
            )
            .returning(Ticket.id)
        ).scalar_one()
        operations_identity_id = connection.scalar(
            select(Identity.id).where(Identity.username == "operaciones-demo")
        )
        connection.execute(
            Session.__table__.insert().values(
                identity_id=operations_identity_id,
                token_hash=hashlib.sha256(b"synthetic-expired-token").hexdigest(),
                expires_at=datetime.now(UTC) - timedelta(seconds=1),
            )
        )
    return client, engine, ticket_id, category_name, description_marker


@pytest.mark.parametrize(
    ("method", "route"),
    [
        pytest.param("POST", "create", id="create"),
        pytest.param("GET", "detail", id="detail"),
        pytest.param("GET", "list", id="list"),
    ],
)
@pytest.mark.parametrize(
    "authorization",
    [
        pytest.param(None, id="absent"),
        pytest.param("malformed-token", id="malformed"),
        pytest.param("Bearer unknown-synthetic-token", id="unknown"),
        pytest.param("Bearer synthetic-expired-token", id="expired"),
    ],
)
def test_r3_ticket_routes_require_valid_authentication(
    ticket_access_context: tuple[TestClient, Engine, int, str, str],
    method: str,
    route: str,
    authorization: str | None,
) -> None:
    client, engine, ticket_id, category_name, description_marker = ticket_access_context
    path = {
        "create": "/tickets",
        "detail": f"/tickets/{ticket_id}",
        "list": "/tickets",
    }[route]
    headers = {"Authorization": authorization} if authorization else {}
    ticket_count_before = _ticket_count(engine)
    body = {
        "client_id": 10001,
        "category": category_name,
        "priority": "Media",
        "description": "SYNTHETIC_T05_UNAUTHENTICATED_CREATE",
    }

    response = client.request(
        method,
        path,
        headers=headers,
        json=body if method == "POST" else None,
    )

    assert response.status_code == 401
    _assert_no_ticket_data(response, ticket_id, description_marker)
    assert _ticket_count(engine) == ticket_count_before


@pytest.mark.parametrize(
    ("method", "route"),
    [
        pytest.param("POST", "create", id="create"),
        pytest.param("GET", "detail", id="detail"),
        pytest.param("GET", "list", id="list"),
    ],
)
@pytest.mark.parametrize(
    ("username", "password_environment_key"),
    [
        pytest.param(
            "cliente-10001",
            "MDA_SEED_PASSWORD_CLIENT_10001",
            id="client",
        ),
        pytest.param(
            "soporte-demo",
            "MDA_SEED_PASSWORD_SUPPORT",
            id="support",
        ),
    ],
)
def test_r3_valid_client_and_support_pass_ticket_authorization(
    ticket_access_context: tuple[TestClient, Engine, int, str, str],
    method: str,
    route: str,
    username: str,
    password_environment_key: str,
) -> None:
    client, engine, ticket_id, category_name, description_marker = ticket_access_context
    login_response = client.post(
        "/auth/login",
        json={
            "username": username,
            "password": SYNTHETIC_PASSWORDS[password_environment_key],
        },
    )
    assert login_response.status_code == 200
    headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}
    path = {
        "create": "/tickets",
        "detail": f"/tickets/{ticket_id}",
        "list": "/tickets",
    }[route]
    ticket_count_before = _ticket_count(engine)
    body = {
        "client_id": 10001,
        "category": category_name,
        "priority": "Media",
        "description": "SYNTHETIC_T05_AUTHORIZED_CREATE",
    }

    response = client.request(
        method,
        path,
        headers=headers,
        json=body if method == "POST" else None,
    )

    assert response.status_code == 501
    _assert_no_ticket_data(response, ticket_id, description_marker)
    assert _ticket_count(engine) == ticket_count_before


@pytest.mark.parametrize(
    ("method", "route"),
    [
        pytest.param("POST", "create", id="create"),
        pytest.param("GET", "detail", id="detail"),
        pytest.param("GET", "list", id="list"),
    ],
)
def test_r4_operations_role_is_denied_ticket_routes(
    ticket_access_context: tuple[TestClient, Engine, int, str, str],
    method: str,
    route: str,
) -> None:
    client, engine, ticket_id, category_name, description_marker = ticket_access_context
    login_response = client.post(
        "/auth/login",
        json={
            "username": "operaciones-demo",
            "password": SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_OPERATIONS"],
        },
    )
    assert login_response.status_code == 200
    headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}
    path = {
        "create": "/tickets",
        "detail": f"/tickets/{ticket_id}",
        "list": "/tickets",
    }[route]
    ticket_count_before = _ticket_count(engine)
    body = {
        "client_id": 10001,
        "category": category_name,
        "priority": "Media",
        "description": "SYNTHETIC_T05_OPERATIONS_CREATE",
    }

    response = client.request(
        method,
        path,
        headers=headers,
        json=body if method == "POST" else None,
    )

    assert response.status_code == 403
    _assert_no_ticket_data(response, ticket_id, description_marker)
    assert _ticket_count(engine) == ticket_count_before


def _assert_no_ticket_data(response, ticket_id: int, description_marker: str) -> None:
    def contains_ticket_data(value) -> bool:
        if isinstance(value, dict):
            return bool(TICKET_RESPONSE_FIELDS.intersection(value)) or any(
                contains_ticket_data(item) for item in value.values()
            )
        if isinstance(value, list):
            return any(contains_ticket_data(item) for item in value)
        return value == ticket_id or value == description_marker

    assert not contains_ticket_data(response.json())


def _ticket_count(engine: Engine) -> int:
    with engine.connect() as connection:
        return connection.scalar(select(func.count()).select_from(Ticket))


def _run_seed(environment: dict[str, str]) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.seed"],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, (
        f"Seed command exited {result.returncode}.\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
