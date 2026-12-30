from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import insert_tickets, session_for, ticket_rows
from sqlalchemy import select

from app.main import app
from app.models import Identity

_MARKS = ("first_response_breach_marked", "resolution_breach_marked")


def test_r1_r6_support_reads_confirmed_marks_across_clients_and_levels(
    auth_context, support_headers, valid_ticket_payload, subtests,
):
    client, engine = auth_context
    with engine.connect() as connection:
        agent_id = connection.execute(
            select(Identity.id).where(Identity.username == "soporte-demo")
        ).scalar_one()
    now = datetime.now(UTC)
    base = {
        **valid_ticket_payload,
        "created_at": now - timedelta(days=1),
        "level": 1,
        "assignee_id": None,
        "status": "abierto",
        "closed_at": None,
        "first_response_at": None,
        "first_response_text": None,
        "first_response_breach_marked": False,
        "resolution_breach_marked": False,
    }
    expected = insert_tickets(engine, [
        {**base, "assignee_id": agent_id},
        {**base, "created_at": now - timedelta(hours=2), "first_response_breach_marked": True},
        {
            **base, "client_id": 10002, "level": 2,
            "first_response_at": now - timedelta(hours=23, minutes=45),
            "first_response_text": "Respuesta sintética.",
            "resolution_breach_marked": True,
        },
        {
            **base, "client_id": 10002, "level": 3,
            "status": "cerrado", "closed_at": now - timedelta(hours=1),
            "first_response_breach_marked": True, "resolution_breach_marked": True,
        },
    ])
    before = ticket_rows(engine)
    assert {(row.first_response_breach_marked, row.resolution_breach_marked) for row in before} == {
        (False, False), (True, False), (False, True), (True, True),
    }

    listed = client.get("/tickets", headers=support_headers)
    assert listed.status_code == 200
    page = listed.json()
    assert page["total"] == len(page["items"]) == len(expected)
    items = {item["id"]: item for item in page["items"]}
    assert items == {ticket["id"]: ticket for ticket in expected}

    for row in before:
        with subtests.test(ticket_id=row.id, level=row.level):
            response = client.get(f"/tickets/{row.id}", headers=support_headers)
            assert response.status_code == 200
            detail = response.json()
            for ticket in (detail, items[row.id]):
                assert ticket["id"] == row.id
                assert ticket["client_id"] == row.client_id
                assert ticket["status"] == row.status
                assert ticket["level"] == row.level
                assert ticket["assignee_id"] == row.assignee_id
                for mark in _MARKS:
                    assert ticket[mark] is row._mapping[mark]
            if row.assignee_id is not None:
                assert detail["sla"]["first_response"]["status"] == "incumplido"
                assert detail["sla"]["resolution"]["status"] == "incumplido"
                assert all(detail[mark] is False for mark in _MARKS)

    assert ticket_rows(engine) == before


def test_r8_owner_can_read_own_ticket_and_foreign_detail_matches_missing(
    auth_context, client_headers, valid_ticket_payload,
):
    client, engine = auth_context
    base = {**valid_ticket_payload, "created_at": datetime.now(UTC) - timedelta(days=1)}
    own, foreign = insert_tickets(engine, [
        {**base, "first_response_breach_marked": True, "resolution_breach_marked": False},
        {**base, "client_id": 10002, "first_response_breach_marked": False, "resolution_breach_marked": True},
    ])

    visible = client.get(f"/tickets/{own['id']}", headers=client_headers)
    assert visible.status_code == 200
    assert visible.json()["first_response_breach_marked"] is True
    assert visible.json()["resolution_breach_marked"] is False

    denied = client.get(f"/tickets/{foreign['id']}", headers=client_headers)
    missing = client.get(f"/tickets/{max(own['id'], foreign['id']) + 1}", headers=client_headers)
    assert denied.status_code == missing.status_code == 404
    assert denied.content == missing.content
    assert denied.json() == {"detail": {"code": "ticket_not_found"}}


@pytest.fixture
def read_paths(auth_context, valid_ticket_payload):
    _, engine = auth_context
    ticket, = insert_tickets(engine, [{
        **valid_ticket_payload, "created_at": datetime.now(UTC) - timedelta(days=1),
        "first_response_breach_marked": True, "resolution_breach_marked": True,
    }])
    return "/tickets", f"/tickets/{ticket['id']}"


def test_r4_read_without_valid_session_denies_all_ticket_data(auth_context, read_paths, subtests):
    client, _ = auth_context
    for path in read_paths:
        for headers in ({}, {"Authorization": "Bearer synthetic-invalid-session"}):
            with subtests.test(path=path, session="invalid" if headers else "absent"):
                response = client.get(path, headers=headers)
                assert response.status_code == 401
                assert response.headers["WWW-Authenticate"] == "Bearer"
                assert response.json() == {"detail": {"code": "authentication_required"}}


def test_r5_operations_read_denies_all_ticket_data(auth_context, read_paths, subtests):
    client, engine = auth_context
    headers = session_for(engine, "operaciones-demo")
    for path in read_paths:
        with subtests.test(path=path):
            response = client.get(path, headers=headers)
            assert response.status_code == 403
            assert response.json() == {"detail": {"code": "forbidden"}}


def test_r1_r3_openapi_documents_read_marks_and_literal_query_filters():
    schema = app.openapi()
    components = schema["components"]["schemas"]

    def response_schema(path, method, status):
        responses = schema["paths"][path][method]["responses"]
        reference = responses[status]["content"]["application/json"]["schema"]["$ref"]
        return components[reference.rsplit("/", 1)[-1]]

    detail = response_schema("/tickets/{id}", "get", "200")
    listing = response_schema("/tickets", "get", "200")
    item_reference = listing["properties"]["items"]["items"]["$ref"]
    item = components[item_reference.rsplit("/", 1)[-1]]
    creation = response_schema("/tickets", "post", "201")

    for ticket_schema in (detail, item):
        for mark in _MARKS:
            assert mark in ticket_schema["required"]
            assert ticket_schema["properties"][mark]["type"] == "boolean"
            assert "default" not in ticket_schema["properties"][mark]
    assert "sla" in detail["required"]
    assert set(item["properties"]) == set(creation["properties"]) | set(_MARKS)
    assert set(creation["properties"]).isdisjoint((*_MARKS, "sla"))

    operation = schema["paths"]["/tickets"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}
    assert len(parameters) == len(operation["parameters"])
    assert set(parameters) == {
        "client_id", "category", "priority", "created_from", "created_to",
        "sort_by", "sort_direction", "page", "page_size", *_MARKS,
    }

    for field in _MARKS:
        parameter = parameters[field]
        assert parameter["in"] == "query"
        assert parameter["required"] is False
        assert parameter["schema"]["type"] == "string"
        assert parameter["schema"]["enum"] == ["true", "false"]
