from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import login_as
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.main import app
from app.models import Category, Session, Ticket

REPORT_PATH = "/reports/open-tickets-by-level"


@pytest.fixture
def operations_headers(auth_context: tuple[TestClient, Engine]) -> dict[str, str]:
    client, _ = auth_context
    token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("query", ["", "?client_id=10001"])
@pytest.mark.parametrize("credential", ["missing", "wrong-scheme", "malformed", "unknown", "expired"])
def test_r1_report_requires_active_session(
    auth_context: tuple[TestClient, Engine], query: str, credential: str
) -> None:
    client, engine = auth_context
    headers = {
        "missing": {},
        "wrong-scheme": {"Authorization": "Basic synthetic-credential"},
        "malformed": {"Authorization": "Bearer synthetic malformed token"},
        "unknown": {"Authorization": "Bearer " + "A" * 43},
    }
    if credential == "expired":
        token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
        expired_at = datetime.now(UTC) - timedelta(seconds=1)
        with engine.begin() as connection:
            connection.execute(Session.__table__.update().values(expires_at=expired_at))
        headers[credential] = {"Authorization": f"Bearer {token}"}

    response = client.get(f"{REPORT_PATH}{query}", headers=headers[credential])

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {"detail": {"code": "authentication_required"}}


@pytest.mark.parametrize("query", ["", "?client_id=10001"])
@pytest.mark.parametrize(
    ("username", "password_name"),
    [
        pytest.param("cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001", id="client"),
        pytest.param("soporte-demo", "MDA_SEED_PASSWORD_SUPPORT", id="support"),
    ],
)
def test_r2_report_requires_operations_role(
    auth_context: tuple[TestClient, Engine], query: str, username: str, password_name: str
) -> None:
    client, _ = auth_context
    token = login_as(client, username, password_name)

    response = client.get(f"{REPORT_PATH}{query}", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "forbidden"}}


@pytest.mark.parametrize(
    "query",
    [
        "client_id=10001",
        "synthetic-parameter=synthetic-value",
        "synthetic-parameter=",
        "synthetic-parameter",
        "=synthetic-value",
        "synthetic-parameter=synthetic-value&synthetic-parameter=synthetic-other-value",
        "client_id=10002&synthetic-parameter=synthetic-value",
    ],
)
def test_r3_report_rejects_any_query_parameter(
    auth_context: tuple[TestClient, Engine], operations_headers: dict[str, str], query: str
) -> None:
    client, _ = auth_context

    response = client.get(f"{REPORT_PATH}?{query}", headers=operations_headers)

    assert response.status_code == 422
    assert response.json() == {
        "detail": [{"type": "extra_forbidden", "loc": ["query"], "msg": "Query parameters are not allowed"}]
    }


@pytest.mark.parametrize("level_two_count", [0, 1])
def test_r4_report_counts_open_tickets_globally_by_current_level(
    auth_context: tuple[TestClient, Engine], operations_headers: dict[str, str], level_two_count: int
) -> None:
    client, engine = auth_context
    timestamp = datetime(2025, 1, 1, tzinfo=UTC)
    with engine.begin() as connection:
        category_id = connection.scalar(select(Category.id).where(Category.name == "Accesos"))
        open_ticket = {
            "category_id": category_id,
            "priority": "Alta",
            "description": "synthetic-report-description",
            "created_at": timestamp,
            "first_response_text": None,
            "first_response_at": None,
            "first_response_breach_marked": False,
            "resolution_breach_marked": False,
        }
        connection.execute(
            Ticket.__table__.insert(),
            [
                {**open_ticket, "client_id": 10001, "level": 1},
                *[{**open_ticket, "client_id": 10002, "level": 2}] * level_two_count,
                {
                    **open_ticket,
                    "client_id": 10002,
                    "level": 1,
                    "first_response_text": "synthetic-first-response",
                    "first_response_at": timestamp + timedelta(minutes=1),
                },
                {
                    **open_ticket,
                    "client_id": 10002,
                    "level": 3,
                    "first_response_breach_marked": True,
                    "resolution_breach_marked": True,
                },
            ],
        )
        connection.execute(
            Ticket.__table__.insert(),
            [
                {
                    **open_ticket,
                    "client_id": 10001,
                    "level": level,
                    "status": "cerrado",
                    "closed_at": timestamp + timedelta(hours=1),
                }
                for level in (2, 3)
            ],
        )

    response = client.get(REPORT_PATH, headers=operations_headers)

    assert response.status_code == 200
    assert response.json() == [
        {"level": 1, "count": 2},
        {"level": 2, "count": level_two_count},
        {"level": 3, "count": 1},
    ]
    assert all(type(value) is int for pair in response.json() for value in pair.values())


def test_r5_report_returns_three_zero_counts_with_no_tickets(
    auth_context: tuple[TestClient, Engine], operations_headers: dict[str, str]
) -> None:
    client, _ = auth_context

    response = client.get(REPORT_PATH, headers=operations_headers)

    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "no-store"
    assert response.json() == [
        {"level": 1, "count": 0},
        {"level": 2, "count": 0},
        {"level": 3, "count": 0},
    ]
    assert all(type(value) is int for pair in response.json() for value in pair.values())


def test_r5_openapi_documents_bearer_and_three_count_pairs() -> None:
    schema = app.openapi()
    operation = schema["paths"][REPORT_PATH]["get"]
    assert not operation.get("parameters")
    assert operation["security"] == [{"TicketBearer": []}]
    assert schema["components"]["securitySchemes"]["TicketBearer"] == {
        "type": "http",
        "scheme": "bearer",
    }

    responses = operation["responses"]
    assert responses["200"]["headers"]["Cache-Control"]["schema"] == {
        "type": "string", "const": "no-store"
    }
    count_array = responses["200"]["content"]["application/json"]["schema"]
    assert count_array["type"] == "array"
    assert count_array["minItems"] == count_array["maxItems"] == 3
    pair_name = count_array["items"]["$ref"].rsplit("/", 1)[-1]
    pair = schema["components"]["schemas"][pair_name]
    assert set(pair["required"]) == set(pair["properties"]) == {"level", "count"}
    assert pair["properties"]["level"]["type"] == "integer"
    assert pair["properties"]["level"]["minimum"] == 1
    assert pair["properties"]["level"]["maximum"] == 3
    assert pair["properties"]["count"]["type"] == "integer"
    assert pair["properties"]["count"]["minimum"] == 0

    for status_code, code in (("401", "authentication_required"), ("403", "forbidden")):
        error = responses[status_code]["content"]["application/json"]["schema"]
        assert error["properties"]["detail"]["properties"]["code"]["const"] == code
    assert responses["401"]["headers"]["WWW-Authenticate"]["schema"] == {
        "type": "string",
        "const": "Bearer",
    }
    validation_ref = responses["422"]["content"]["application/json"]["schema"]["$ref"]
    validation_name = validation_ref.rsplit("/", 1)[-1]
    errors = schema["components"]["schemas"][validation_name]["properties"]["detail"]
    assert errors["minItems"] == errors["maxItems"] == 1
    error_name = errors["items"]["$ref"].rsplit("/", 1)[-1]
    error = schema["components"]["schemas"][error_name]
    assert set(error["required"]) == set(error["properties"]) == {"type", "loc", "msg"}
    assert error["properties"]["type"]["const"] == "extra_forbidden"
    location = error["properties"]["loc"]
    assert location["minItems"] == location["maxItems"] == 1
    assert location["prefixItems"][0]["const"] == "query"
