from datetime import timedelta

import pytest
from auth_helpers import login_as, ticket_rows
from sqlalchemy import func, select

from app.main import app
from app.models import Category, Identity, Ticket

_MARKS = ("first_response_breach_marked", "resolution_breach_marked")


@pytest.fixture
def marks_context(auth_context):
    client, engine = auth_context
    headers = {}
    for role, username, password_name in (
        ("owner", "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001"),
        ("support", "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT"),
        ("operations", "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS"),
    ):
        token = login_as(client, username, password_name)
        headers[role] = {"Authorization": f"Bearer {token}"}

    with engine.begin() as connection:
        now = connection.scalar(select(func.statement_timestamp()))
        category_id = connection.scalar(select(Category.id).where(Category.name == "Accesos"))
        agent_id = connection.scalar(select(Identity.id).where(Identity.username == "soporte-demo"))
        cases = [
            {
                "client_id": 10001,
                "created_at": now - timedelta(days=1),
                "level": 1,
                "assignee_id": agent_id,
                "status": "abierto",
                "closed_at": None,
                "first_response_at": None,
                "first_response_text": None,
                "first_response_breach_marked": False,
                "resolution_breach_marked": False,
            },
            {
                "client_id": 10001,
                "created_at": now - timedelta(hours=2),
                "level": 1,
                "assignee_id": None,
                "status": "abierto",
                "closed_at": None,
                "first_response_at": None,
                "first_response_text": None,
                "first_response_breach_marked": True,
                "resolution_breach_marked": False,
            },
            {
                "client_id": 10002,
                "created_at": now - timedelta(days=1),
                "level": 2,
                "assignee_id": None,
                "status": "abierto",
                "closed_at": None,
                "first_response_at": now - timedelta(hours=23, minutes=45),
                "first_response_text": "Respuesta sintética.",
                "first_response_breach_marked": False,
                "resolution_breach_marked": True,
            },
            {
                "client_id": 10002,
                "created_at": now - timedelta(days=1),
                "level": 3,
                "assignee_id": None,
                "status": "cerrado",
                "closed_at": now - timedelta(hours=1),
                "first_response_at": None,
                "first_response_text": None,
                "first_response_breach_marked": True,
                "resolution_breach_marked": True,
            },
        ]
        connection.execute(
            Ticket.__table__.insert(),
            [
                {**case, "category_id": category_id, "priority": "Alta", "description": "Ticket sintético."}
                for case in cases
            ],
        )
    return client, engine, headers


def test_r1_reads_confirmed_marks_level_and_assignment_without_writing(marks_context):
    client, engine, headers = marks_context
    before = ticket_rows(engine)
    assert {(row.first_response_breach_marked, row.resolution_breach_marked) for row in before} == {
        (False, False), (True, False), (False, True), (True, True),
    }

    listed = client.get("/tickets", headers=headers["support"])
    assert listed.status_code == 200
    assert listed.json()["total"] == len(before)
    items = {item["id"]: item for item in listed.json()["items"]}
    assert items.keys() == {row.id for row in before}

    for row in before:
        response = client.get(f"/tickets/{row.id}", headers=headers["support"])
        assert response.status_code == 200
        detail = response.json()
        item = items[row.id]
        for ticket in (detail, item):
            assert ticket["status"] == row.status
            assert ticket["level"] == row.level
            assert ticket["assignee_id"] == row.assignee_id
            for mark in _MARKS:
                assert ticket[mark] is row._mapping[mark]
        assert "sla" not in item
        if row.assignee_id is not None:
            assert detail["sla"]["first_response"]["status"] == "incumplido"
            assert detail["sla"]["resolution"]["status"] == "incumplido"
            assert all(detail[mark] is False for mark in _MARKS)

    assert ticket_rows(engine) == before


def test_r6_support_reads_tickets_for_multiple_clients_and_levels(marks_context):
    client, engine, headers = marks_context
    expected = {row.id: (row.client_id, row.level) for row in ticket_rows(engine)}

    listed = client.get("/tickets", headers=headers["support"])
    assert listed.status_code == 200
    assert listed.json()["total"] == len(expected)
    assert {ticket["id"]: (ticket["client_id"], ticket["level"]) for ticket in listed.json()["items"]} == expected

    for ticket_id, fields in expected.items():
        detail = client.get(f"/tickets/{ticket_id}", headers=headers["support"])
        assert detail.status_code == 200
        assert (detail.json()["client_id"], detail.json()["level"]) == fields


def test_r8_owner_can_read_own_ticket_and_foreign_detail_matches_missing(marks_context):
    client, engine, headers = marks_context
    tickets = ticket_rows(engine)
    own = next(row for row in tickets if row.client_id == 10001 and row.first_response_breach_marked)
    foreign = next(row for row in tickets if row.client_id == 10002 and row.resolution_breach_marked)

    visible = client.get(f"/tickets/{own.id}", headers=headers["owner"])
    assert visible.status_code == 200
    assert visible.json()["first_response_breach_marked"] is True
    assert visible.json()["resolution_breach_marked"] is False

    denied = client.get(f"/tickets/{foreign.id}", headers=headers["owner"])
    missing = client.get(f"/tickets/{max(row.id for row in tickets) + 1}", headers=headers["owner"])
    assert denied.status_code == missing.status_code == 404
    assert denied.content == missing.content
    assert denied.json() == {"detail": {"code": "ticket_not_found"}}


@pytest.mark.parametrize("detail", [False, True], ids=["list", "detail"])
def test_r4_read_without_valid_session_denies_all_ticket_data(marks_context, detail):
    client, engine, _headers = marks_context
    path = f"/tickets/{ticket_rows(engine)[0].id}" if detail else "/tickets"
    for headers in ({}, {"Authorization": "Bearer synthetic-invalid-session"}):
        response = client.get(path, headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json() == {"detail": {"code": "authentication_required"}}


@pytest.mark.parametrize("detail", [False, True], ids=["list", "detail"])
def test_r5_operations_read_denies_all_ticket_data(marks_context, detail):
    client, engine, headers = marks_context
    path = f"/tickets/{ticket_rows(engine)[0].id}" if detail else "/tickets"
    response = client.get(path, headers=headers["operations"])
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

    for field in _MARKS:
        parameter = parameters[field]
        assert parameter["in"] == "query"
        assert parameter["required"] is False
        assert parameter["schema"]["type"] == "string"
        assert parameter["schema"]["enum"] == ["true", "false"]
