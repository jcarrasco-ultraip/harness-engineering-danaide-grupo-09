from datetime import datetime, timedelta

import pytest
from auth_helpers import login_as, ticket_rows
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.main import app


@pytest.fixture
def detail_context(
    auth_context: tuple[TestClient, Engine], valid_ticket_payload: dict[str, int | str]
) -> tuple[TestClient, Engine, dict[str, str], dict[str, str], list[dict]]:
    client, engine = auth_context
    client_token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    other_token = login_as(client, "cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002")
    support_token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    client_headers = {"Authorization": f"Bearer {client_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    support_headers = {"Authorization": f"Bearer {support_token}"}
    tickets = []
    for headers, payload in (
        (client_headers, valid_ticket_payload),
        (
            other_headers,
            {
                **valid_ticket_payload,
                "client_id": 10002,
                "category": "Conectividad",
                "priority": "Urgente",
                "description": "  Solicitud sintética de otro cliente áñ\t ",
            },
        ),
    ):
        created = client.post("/tickets", headers=headers, json=payload)
        assert created.status_code == 201
        tickets.append(created.json())
    return client, engine, client_headers, support_headers, tickets


def test_r12_r13_ticket_detail_returns_the_complete_created_ticket(detail_context) -> None:
    client, engine, client_headers, support_headers, tickets = detail_context
    before = ticket_rows(engine)

    for headers, expected in (
        (client_headers, tickets[0]),
        (support_headers, tickets[0]),
        (support_headers, tickets[1]),
    ):
        response = client.get(f"/tickets/{expected['id']}", headers=headers)
        created_at = datetime.fromisoformat(expected["created_at"])
        first_response_window, resolution_window = {
            "Alta": (timedelta(hours=1), timedelta(hours=8)),
            "Urgente": (timedelta(minutes=15), timedelta(hours=4)),
        }[expected["priority"]]

        assert response.status_code == 200
        assert response.json() == {
            **expected, "receipt_acknowledgment": "Recibimos tu solicitud.", "first_response": None, "closed_at": None,
            "first_response_breach_marked": False,
            "resolution_breach_marked": False,
            "sla": {
                "first_response": {
                    "due_at": (created_at + first_response_window).isoformat().replace("+00:00", "Z"),
                    "status": "pendiente",
                },
                "resolution": {
                    "due_at": (created_at + resolution_window).isoformat().replace("+00:00", "Z"),
                    "status": "pendiente",
                },
            },
        }

    assert ticket_rows(engine) == before


def test_r14_r15_ticket_detail_hides_foreign_and_missing_tickets(detail_context) -> None:
    client, engine, client_headers, support_headers, tickets = detail_context
    foreign_id = tickets[1]["id"]
    missing_id = 2**63 - 1
    queries = []

    def track_ticket_select(_connection, _cursor, statement, parameters, *_args):
        if "FROM tickets" in statement:
            queries.append((statement, parameters))

    event.listen(Engine, "before_cursor_execute", track_ticket_select)
    try:
        foreign = client.get(f"/tickets/{foreign_id}", headers=client_headers)
        missing = client.get(f"/tickets/{missing_id}", headers=client_headers)
        missing_for_support = client.get(f"/tickets/{missing_id}", headers=support_headers)
    finally:
        event.remove(Engine, "before_cursor_execute", track_ticket_select)

    for response in (foreign, missing, missing_for_support):
        assert response.status_code == 404
        assert response.json() == {"detail": {"code": "ticket_not_found"}}
        assert response.content == foreign.content

    assert len(queries) == 3
    for (statement, parameters), ticket_id in zip(queries[:2], (foreign_id, missing_id)):
        where = statement.partition("WHERE")[2]
        assert "tickets.id =" in where
        assert "tickets.client_id =" in where
        assert set(parameters.values()) == {ticket_id, 10001}
    support_statement, support_parameters = queries[2]
    support_where = support_statement.partition("WHERE")[2]
    assert "tickets.id =" in support_where
    assert "tickets.client_id =" not in support_where
    assert set(support_parameters.values()) == {missing_id}


@pytest.mark.parametrize(
    "invalid_id",
    ["synthetic-invalid-id", "0", "-1", "1.0", "1e1", str(2**63), pytest.param("9" * 5000, id="long")],
)
def test_ticket_detail_rejects_invalid_ids_without_querying_tickets(auth_context, invalid_id: str) -> None:
    client, _ = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    queries = []

    def track_ticket_select(_connection, _cursor, statement, *_args):
        if "FROM tickets" in statement:
            queries.append(statement)

    event.listen(Engine, "before_cursor_execute", track_ticket_select)
    try:
        response = client.get(f"/tickets/{invalid_id}", headers={"Authorization": f"Bearer {token}"})
    finally:
        event.remove(Engine, "before_cursor_execute", track_ticket_select)

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert len(errors) == 1
    assert errors[0]["loc"] == ["path", "id"]
    assert set(errors[0]) == {"type", "loc", "msg"}
    assert "synthetic-invalid-id" not in response.text
    assert not queries


def test_ticket_detail_authenticates_and_authorizes_before_validating_id(auth_context) -> None:
    client, _ = auth_context
    token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    path = "/tickets/synthetic-invalid-id"

    anonymous = client.get(path)
    operations = client.get(path, headers={"Authorization": f"Bearer {token}"})

    assert anonymous.status_code == 401
    assert anonymous.json() == {"detail": {"code": "authentication_required"}}
    assert anonymous.headers["WWW-Authenticate"] == "Bearer"
    assert operations.status_code == 403
    assert operations.json() == {"detail": {"code": "forbidden"}}


def test_ticket_detail_documents_the_ticket_and_error_contract() -> None:
    schema = app.openapi()
    paths = schema["paths"]
    detail = paths["/tickets/{id}"]["get"]
    responses = detail["responses"]
    assert set(responses) == {"200", "401", "403", "404", "422", "500"}
    unexpected = responses["500"]["content"]["application/json"]["schema"]
    assert unexpected["properties"]["detail"]["properties"]["code"]["const"] == "internal_error"
    schemas = schema["components"]["schemas"]
    detail_ref = responses["200"]["content"]["application/json"]["schema"]["$ref"]
    creation_ref = paths["/tickets"]["post"]["responses"]["201"]["content"]["application/json"]["schema"]["$ref"]
    detail_schema = schemas[detail_ref.rsplit("/", 1)[-1]]
    detail_fields = detail_schema["properties"]
    creation_fields = schemas[creation_ref.rsplit("/", 1)[-1]]["properties"]
    assert set(detail_fields) == set(creation_fields) | {
        "receipt_acknowledgment", "first_response", "closed_at", "sla",
        "first_response_breach_marked", "resolution_breach_marked",
    }
    assert {field: detail_fields[field] for field in creation_fields} == creation_fields
    assert "closed_at" in detail_schema["required"]
    closed_at_types = detail_fields["closed_at"]["anyOf"]
    assert len(closed_at_types) == 2
    assert {"type": "string", "format": "date-time"} in closed_at_types
    assert {"type": "null"} in closed_at_types

    assert "sla" in detail_schema["required"]
    sla = schemas[detail_fields["sla"]["$ref"].rsplit("/", 1)[-1]]
    assert set(sla["required"]) == set(sla["properties"]) == {"first_response", "resolution"}
    for metric in sla["properties"].values():
        metric_schema = schemas[metric["$ref"].rsplit("/", 1)[-1]]
        fields = metric_schema["properties"]
        assert set(metric_schema["required"]) == set(fields) == {"due_at", "status"}
        assert fields["due_at"]["type"] == "string"
        assert fields["due_at"]["format"] == "date-time"
        assert set(fields["status"]["enum"]) == {"pendiente", "cumplido", "incumplido"}

    (parameter,) = detail["parameters"]
    assert parameter["name"] == "id"
    assert parameter["in"] == "path"
    assert parameter["required"] is True
    assert parameter["schema"]["type"] == "integer"
    assert parameter["schema"]["exclusiveMinimum"] == 0
    assert parameter["schema"]["maximum"] == 2**63 - 1

    error = responses["404"]["content"]["application/json"]["schema"]["properties"]["detail"]
    assert error["properties"]["code"]["const"] == "ticket_not_found"
    validation_schema = paths["/tickets"]["post"]["responses"]["422"]["content"]["application/json"]["schema"]
    assert validation_schema["$ref"] == "#/components/schemas/TicketCreationValidationError"
    assert responses["422"]["content"]["application/json"]["schema"] == validation_schema
