from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import insert_tickets, session_for
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.main import app
from app.models import Session

REPORT_PATH = "/reports/open-tickets-by-level"


@pytest.fixture
def operations_headers(seeded_auth_engine: Engine) -> dict[str, str]:
    return session_for(seeded_auth_engine, "operaciones-demo")


def test_r1_report_requires_active_session(auth_context, operations_headers, subtests) -> None:
    client, engine = auth_context
    with engine.begin() as connection:
        connection.execute(
            Session.__table__.update().values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )

    cases = {
        "missing": {},
        "malformed": {"Authorization": "Bearer synthetic malformed token"},
        "unknown": {"Authorization": "Bearer " + "A" * 43},
        "expired": operations_headers,
    }
    for credential, headers in cases.items():
        for query in ("", "?client_id=10001"):
            with subtests.test(credential=credential, with_query=bool(query)):
                response = client.get(f"{REPORT_PATH}{query}", headers=headers)

                assert response.status_code == 401
                assert response.headers["WWW-Authenticate"] == "Bearer"
                assert response.json() == {"detail": {"code": "authentication_required"}}


def test_r2_report_requires_operations_role(auth_context, client_headers, support_headers, subtests) -> None:
    client, _ = auth_context
    for role, headers in (("client", client_headers), ("support", support_headers)):
        for query in ("", "?client_id=10001"):
            with subtests.test(role=role, with_query=bool(query)):
                response = client.get(f"{REPORT_PATH}{query}", headers=headers)

                assert response.status_code == 403
                assert response.json() == {"detail": {"code": "forbidden"}}


def test_r3_report_rejects_any_query_parameter(auth_context, operations_headers, subtests) -> None:
    client, _ = auth_context
    cases = {
        "ticket filter": "client_id=10001",
        "unknown name": "synthetic-parameter=synthetic-value",
        "empty value": "synthetic-parameter=",
        "bare name": "synthetic-parameter",
        "empty name": "=synthetic-value",
        "repeated name": "synthetic-parameter=synthetic-value&synthetic-parameter=synthetic-other-value",
        "mixed filters": "client_id=10002&synthetic-parameter=synthetic-value",
    }
    for case, query in cases.items():
        with subtests.test(case=case):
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
    ticket = {
        "client_id": 10001,
        "category": "Accesos",
        "priority": "Alta",
        "description": "synthetic-report-description",
        "created_at": timestamp,
    }
    tickets = [
        ticket,
        {
            **ticket,
            "client_id": 10002,
            "first_response_text": "synthetic-first-response",
            "first_response_at": timestamp + timedelta(minutes=1),
        },
        {
            **ticket,
            "client_id": 10002,
            "level": 3,
            "first_response_breach_marked": True,
            "resolution_breach_marked": True,
        },
        {
            **ticket,
            "level": 2,
            "status": "cerrado",
            "closed_at": timestamp + timedelta(hours=1),
        },
        {
            **ticket,
            "level": 3,
            "status": "cerrado",
            "closed_at": timestamp + timedelta(hours=1),
        },
    ]
    if level_two_count:
        tickets.append({**ticket, "client_id": 10002, "level": 2})
    insert_tickets(engine, tickets)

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
