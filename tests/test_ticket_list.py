from datetime import datetime

import pytest
from auth_helpers import login_as, ticket_rows
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.main import app
from app.models import Client, Ticket


@pytest.fixture
def list_context(
    auth_context: tuple[TestClient, Engine], valid_ticket_payload: dict[str, int | str]
) -> tuple[TestClient, Engine, dict[str, dict[str, str]], list[dict]]:
    client, engine = auth_context
    headers = {}
    for username, password_name in (
        ("cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001"),
        ("cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002"),
        ("soporte-demo", "MDA_SEED_PASSWORD_SUPPORT"),
    ):
        token = login_as(client, username, password_name)
        headers[username] = {"Authorization": f"Bearer {token}"}

    tickets = []
    for client_id, category, priority in (
        (10001, "Accesos", "Alta"),
        (10002, "Conectividad", "Urgente"),
        (10001, "Aplicaciones", "Media"),
    ):
        created = client.post(
            "/tickets",
            headers=headers[f"cliente-{client_id}"],
            json={
                **valid_ticket_payload,
                "client_id": client_id,
                "category": category,
                "priority": priority,
            },
        )
        assert created.status_code == 201
        tickets.append({
            **created.json(),
            "first_response_breach_marked": False,
            "resolution_breach_marked": False,
        })

    return client, engine, headers, tickets


def assert_ticket_list(response, expected_tickets: list[dict]) -> None:
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == len(expected_tickets)
    assert sorted(body["items"], key=lambda ticket: ticket["id"]) == expected_tickets


@pytest.mark.parametrize("client_id", [10001, 10002])
def test_r17_ticket_list_contains_only_own_tickets_and_total(list_context, client_id: int) -> None:
    client, engine, headers, tickets = list_context
    before = ticket_rows(engine)
    queries = []

    def record_ticket_queries(_connection, _cursor, statement, parameters, *_args):
        if "FROM tickets" in statement:
            queries.append((statement, parameters))

    event.listen(Engine, "before_cursor_execute", record_ticket_queries)
    try:
        response = client.get("/tickets", headers=headers[f"cliente-{client_id}"])
    finally:
        event.remove(Engine, "before_cursor_execute", record_ticket_queries)

    assert_ticket_list(response, [ticket for ticket in tickets if ticket["client_id"] == client_id])
    assert queries
    for statement, parameters in queries:
        assert "tickets.client_id =" in statement.partition("WHERE")[2]
        assert client_id in parameters.values()
    assert ticket_rows(engine) == before


def test_r18_ticket_list_includes_all_clients_for_support(list_context) -> None:
    client, _engine, headers, tickets = list_context

    response = client.get("/tickets", headers=headers["soporte-demo"])

    assert_ticket_list(response, tickets)


@pytest.mark.parametrize(
    ("username", "client_id"),
    [("cliente-10001", 10001), ("soporte-demo", 10001), ("soporte-demo", 10002)],
)
def test_r20_ticket_list_filters_by_allowed_client_id(list_context, username: str, client_id: int) -> None:
    client, _engine, headers, tickets = list_context

    response = client.get("/tickets", headers=headers[username], params={"client_id": client_id})

    assert_ticket_list(response, [ticket for ticket in tickets if ticket["client_id"] == client_id])


@pytest.mark.parametrize("client_id", [10002, 99999, 2**63, pytest.param("9" * 5000, id="oversized-decimal")])
def test_r20_ticket_list_denies_foreign_client_without_querying_tickets_or_clients(
    list_context, client_id: int | str
) -> None:
    client, _engine, headers, _tickets = list_context
    queries = []

    def record_data_queries(_connection, _cursor, statement, *_args):
        if "FROM tickets" in statement or "FROM clients" in statement:
            queries.append(statement)

    event.listen(Engine, "before_cursor_execute", record_data_queries)
    try:
        response = client.get(
            "/tickets", headers=headers["cliente-10001"], params={"client_id": client_id}
        )
    finally:
        event.remove(Engine, "before_cursor_execute", record_data_queries)

    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "forbidden"}}
    assert queries == []


@pytest.mark.parametrize("client_id", [99999, 2**63, pytest.param("9" * 5000, id="oversized-decimal")])
def test_r29_ticket_list_support_rejects_unknown_client_without_querying_tickets(
    list_context, client_id: int | str
) -> None:
    client, _engine, headers, _tickets = list_context
    ticket_queries = []

    def record_ticket_queries(_connection, _cursor, statement, *_args):
        if "FROM tickets" in statement:
            ticket_queries.append(statement)

    event.listen(Engine, "before_cursor_execute", record_ticket_queries)
    try:
        response = client.get(
            "/tickets", headers=headers["soporte-demo"], params={"client_id": client_id}
        )
    finally:
        event.remove(Engine, "before_cursor_execute", record_ticket_queries)

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    (error,) = body["detail"]
    assert error["loc"] == ["query", "client_id"]
    assert set(error) == {"type", "loc", "msg"}
    assert str(client_id) not in response.text
    assert ticket_queries == []


def test_r29_ticket_list_support_accepts_existing_client_without_tickets(list_context) -> None:
    client, engine, headers, _tickets = list_context
    client_id = 2**63 - 1
    with engine.begin() as connection:
        connection.execute(Client.__table__.insert().values(id=client_id))

    response = client.get("/tickets", headers=headers["soporte-demo"], params={"client_id": client_id})

    assert_ticket_list(response, [])


@pytest.mark.parametrize("client_id", ["", "0", "-1", "10001.0", "invalid"])
def test_ticket_list_rejects_invalid_client_id(list_context, client_id: str) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params={"client_id": client_id})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["query", "client_id"]
    assert set(response.json()["detail"][0]) == {"type", "loc", "msg"}


def test_ticket_list_authenticates_and_authorizes_before_validating_client_id(auth_context) -> None:
    client, _engine = auth_context
    token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")

    unauthenticated = client.get("/tickets", params={"client_id": "invalid"})
    forbidden = client.get(
        "/tickets", headers={"Authorization": f"Bearer {token}"}, params={"client_id": "invalid"}
    )

    assert unauthenticated.status_code == 401
    assert forbidden.status_code == 403


@pytest.fixture
def filtered_list_context(list_context, valid_ticket_payload):
    client, engine, headers, tickets = list_context
    for client_id, category, priority in (
        (10001, "Accesos", "Alta"),
        (10001, "Accesos", "Alta"),
        (10001, "Accesos", "Alta"),
        (10002, "Accesos", "Alta"),
        (10001, "Accesos", "Baja"),
        (10001, "Equipamiento", "Alta"),
    ):
        created = client.post(
            "/tickets",
            headers=headers[f"cliente-{client_id}"],
            json={
                **valid_ticket_payload,
                "client_id": client_id,
                "category": category,
                "priority": priority,
            },
        )
        assert created.status_code == 201
        tickets.append({
            **created.json(),
            "first_response_breach_marked": False,
            "resolution_breach_marked": False,
        })

    with engine.begin() as connection:
        for ticket, day in zip(tickets, [10, 11, 12, 12, 9, 13, 11, 11, 11], strict=True):
            created_at = f"2026-02-{day:02d}T12:00:00Z"
            connection.execute(
                Ticket.__table__.update()
                .where(Ticket.id == ticket["id"])
                .values(created_at=datetime.fromisoformat(created_at))
            )
            ticket["created_at"] = created_at
    return client, headers, tickets


@pytest.mark.parametrize(
    ("params", "matches"),
    [
        ({"category": "Accesos"}, [0, 3, 4, 5, 6, 7]),
        ({"priority": "Alta"}, [0, 3, 4, 5, 6, 8]),
        ({"created_from": "2026-02-10T07:00:00-05:00"}, [0, 1, 2, 3, 5, 6, 7, 8]),
        ({"created_to": "2026-02-12T15:00:00+03:00"}, [0, 1, 2, 3, 4, 6, 7, 8]),
        (
            {"created_from": "2026-02-11T15:00:00+03:00", "created_to": "2026-02-11T07:00:00-05:00"},
            [1, 6, 7, 8],
        ),
        ({"created_to": "2026-02-09T11:59:59.999999Z"}, []),
    ],
)
def test_r19_ticket_list_applies_individual_filters_and_inclusive_instants(
    filtered_list_context, params, matches
) -> None:
    client, headers, tickets = filtered_list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert_ticket_list(response, [tickets[index] for index in matches])


@pytest.mark.parametrize(
    ("username", "client_filter", "matches"),
    [
        ("cliente-10001", {}, [0, 3]),
        ("soporte-demo", {}, [0, 3, 6]),
        ("soporte-demo", {"client_id": 10002}, [6]),
    ],
)
def test_r19_ticket_list_combines_filters_with_authorized_client_scope(
    filtered_list_context, username, client_filter, matches
) -> None:
    client, headers, tickets = filtered_list_context

    response = client.get(
        "/tickets",
        headers=headers[username],
        params={
            **client_filter,
            "category": "Accesos",
            "priority": "Alta",
            "created_from": "2026-02-10T14:00:00+02:00",
            "created_to": "2026-02-12T08:00:00-04:00",
        },
    )

    assert_ticket_list(response, [tickets[index] for index in matches])


@pytest.mark.parametrize(
    ("params", "invalid_fields"),
    [
        ({"category": "accesos"}, {"category"}),
        ({"category": "Accesos "}, {"category"}),
        ({"priority": "alta"}, {"priority"}),
        ({"priority": " Alta"}, {"priority"}),
        ({"category": "catalog-marker", "priority": "priority-marker"}, {"category", "priority"}),
        ({"created_from": "date-marker"}, {"created_from"}),
        ({"created_to": "2026-02-30T12:00:00Z"}, {"created_to"}),
        ({"created_from": "2026-02-11T12:00:00"}, {"created_from"}),
        ({"created_to": "2026-02-11"}, {"created_to"}),
        ({"created_to": "1770811200"}, {"created_to"}),
        ({"created_from": "2026-02-11T12:00:00+00:60"}, {"created_from"}),
        ({"created_to": "2026-02-11T12:00:00.1234567Z"}, {"created_to"}),
        (
            {"created_from": "2026-02-11T12:00:00-03:00", "created_to": "2026-02-11T13:00:00Z"},
            {"created_from", "created_to"},
        ),
    ],
)
def test_r23_ticket_list_rejects_invalid_filters_without_echoing_values(
    list_context, params, invalid_fields
) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert {tuple(error["loc"]) for error in body["detail"]} == {
        ("query", field) for field in invalid_fields
    }
    assert all(set(error) == {"type", "loc", "msg"} for error in body["detail"])
    assert all(value not in response.text for value in params.values())


def test_r20_ticket_list_denies_foreign_client_before_other_filter_validation(list_context) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get(
        "/tickets",
        headers=headers["cliente-10001"],
        params={"client_id": 99999, "category": "catalog-marker", "created_from": "date-marker"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "forbidden"}}


def test_r19_ticket_list_documents_optional_filters() -> None:
    operation = app.openapi()["paths"]["/tickets"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}

    for name in ("category", "priority", "created_from", "created_to"):
        assert parameters[name]["in"] == "query"
        assert not parameters[name]["required"]

    for name in ("created_from", "created_to"):
        description = parameters[name]["description"]
        assert "YYYY-MM-DD" in description
        assert "HH:MM" in description
        assert "A time zone is required" in description
        assert "up to six fractional digits" in description


def test_ticket_list_documents_response_and_optional_client_filter() -> None:
    schema = app.openapi()
    operation = schema["paths"]["/tickets"]["get"]
    (client_filter,) = [parameter for parameter in operation["parameters"] if parameter["name"] == "client_id"]

    assert client_filter["in"] == "query"
    assert not client_filter["required"]
    responses = operation["responses"]
    assert "422" in responses
    assert "501" not in responses
    response_ref = responses["200"]["content"]["application/json"]["schema"]["$ref"]
    properties = schema["components"]["schemas"][response_ref.rsplit("/", 1)[-1]]["properties"]
    assert properties["items"]["items"] == {"$ref": "#/components/schemas/TicketReadResponse"}
    assert properties["total"]["type"] == "integer"


@pytest.mark.parametrize(
    ("sort_by", "sort_direction", "matches"),
    [
        ("created_at", "asc", [4, 0, 1, 6, 7, 8, 2, 3, 5]),
        ("created_at", "desc", [5, 2, 3, 1, 6, 7, 8, 0, 4]),
        ("priority", "asc", [7, 2, 0, 3, 4, 5, 6, 8, 1]),
        ("priority", "desc", [1, 0, 3, 4, 5, 6, 8, 2, 7]),
    ],
)
def test_r21_ticket_list_applies_requested_order_and_ascending_id_tiebreaker(
    filtered_list_context, sort_by, sort_direction, matches
) -> None:
    client, headers, tickets = filtered_list_context

    response = client.get(
        "/tickets",
        headers=headers["soporte-demo"],
        params={"sort_by": sort_by, "sort_direction": sort_direction},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [tickets[index] for index in matches]
    assert body["total"] == len(matches)


def test_r21_ticket_list_sorts_only_matching_authorized_rows(filtered_list_context) -> None:
    client, headers, tickets = filtered_list_context

    response = client.get(
        "/tickets",
        headers=headers["cliente-10001"],
        params={
            "category": "Accesos",
            "created_from": "2026-02-10T12:00:00Z",
            "created_to": "2026-02-12T12:00:00Z",
            "sort_by": "priority",
            "sort_direction": "asc",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [tickets[7], tickets[0], tickets[3]]
    assert body["total"] == 3


@pytest.mark.parametrize(
    ("params", "matches"),
    [
        ({}, [5, 2, 3, 1, 6, 7, 8, 0, 4]),
        ({"sort_by": "priority"}, [1, 0, 3, 4, 5, 6, 8, 2, 7]),
        ({"sort_direction": "asc"}, [4, 0, 1, 6, 7, 8, 2, 3, 5]),
    ],
)
def test_r22_ticket_list_defaults_each_omitted_sort_parameter(
    filtered_list_context, params, matches
) -> None:
    client, headers, tickets = filtered_list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert response.status_code == 200
    body = response.json()
    assert body["items"] == [tickets[index] for index in matches]
    assert body["total"] == len(matches)


@pytest.mark.parametrize(
    ("params", "invalid_fields"),
    [
        ({"sort_by": "description"}, {"sort_by"}),
        ({"sort_direction": "ASC"}, {"sort_direction"}),
        ({"sort_by": ""}, {"sort_by"}),
        ({"sort_direction": ""}, {"sort_direction"}),
        (
            {"sort_by": "field-marker", "sort_direction": "direction-marker", "category": "catalog-marker"},
            {"sort_by", "sort_direction", "category"},
        ),
    ],
)
def test_r23_ticket_list_rejects_invalid_sort_without_echoing_values(
    list_context, params, invalid_fields
) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert {tuple(error["loc"]) for error in body["detail"]} == {
        ("query", field) for field in invalid_fields
    }
    assert all(set(error) == {"type", "loc", "msg"} for error in body["detail"])
    assert all(value not in response.text for value in params.values() if value)


def test_ticket_list_authenticates_and_authorizes_before_validating_sort(auth_context) -> None:
    client, _engine = auth_context
    ops_token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    client_token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    params = {"sort_by": "field-marker", "sort_direction": "direction-marker"}

    unauthenticated = client.get("/tickets", params=params)
    forbidden = client.get(
        "/tickets", headers={"Authorization": f"Bearer {ops_token}"}, params=params
    )
    foreign_client = client.get(
        "/tickets",
        headers={"Authorization": f"Bearer {client_token}"},
        params={**params, "client_id": 10002},
    )

    assert unauthenticated.status_code == 401
    assert forbidden.status_code == 403
    assert foreign_client.status_code == 403


def test_r21_ticket_list_documents_sort_options_and_defaults() -> None:
    operation = app.openapi()["paths"]["/tickets"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}

    for name, options, default in (
        ("sort_by", ["created_at", "priority"], "created_at"),
        ("sort_direction", ["asc", "desc"], "desc"),
    ):
        parameter = parameters[name]
        assert parameter["in"] == "query"
        assert not parameter["required"]
        assert parameter["schema"]["enum"] == options
        assert parameter["schema"]["default"] == default


@pytest.fixture
def list_sql_queries():
    queries = []

    def record_list_queries(_connection, _cursor, statement, *_args):
        if "FROM tickets" in statement or "FROM clients" in statement:
            queries.append(statement)

    event.listen(Engine, "before_cursor_execute", record_list_queries)
    try:
        yield queries
    finally:
        event.remove(Engine, "before_cursor_execute", record_list_queries)


def assert_invalid_query_shape(response, invalid_fields, submitted_values) -> None:
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert len(body["detail"]) == len(invalid_fields)
    assert {tuple(error["loc"]) for error in body["detail"]} == {
        ("query", field) for field in invalid_fields
    }
    assert all(set(error) == {"type", "loc", "msg"} for error in body["detail"])
    assert all(value not in response.text for value in submitted_values)


@pytest.mark.parametrize(
    ("name", "first", "second"),
    [
        ("client_id", "10001", "10002"),
        ("category", "Accesos", "Aplicaciones"),
        ("priority", "Alta", "Media"),
        ("created_from", "2026-02-10T12:00:00Z", "2026-02-11T12:00:00Z"),
        ("created_to", "2026-02-10T12:00:00Z", "2026-02-11T12:00:00Z"),
        ("sort_by", "priority", "created_at"),
        ("sort_direction", "desc", "asc"),
        ("page", "1", "2"),
        ("page_size", "10", "30"),
    ],
    ids=[
        "client-id", "category", "priority", "created-from", "created-to",
        "sort-by", "sort-direction", "page", "page-size",
    ],
)
@pytest.mark.parametrize("same_value", [True, False], ids=["equal", "different"])
def test_r30_ticket_list_rejects_each_repeated_parameter(
    list_context, list_sql_queries, name, first, second, same_value
) -> None:
    client, _engine, headers, _tickets = list_context
    repeated = first if same_value else second

    response = client.get(
        "/tickets", headers=headers["soporte-demo"], params=[(name, first), (name, repeated)]
    )

    assert_invalid_query_shape(response, {name}, {first, repeated})
    assert list_sql_queries == []


def test_r30_ticket_list_rejects_an_unknown_parameter(list_context, list_sql_queries) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get(
        "/tickets", headers=headers["cliente-10001"], params={"unexpected": "unknown-value-marker"}
    )

    assert_invalid_query_shape(response, {"unexpected"}, {"unknown-value-marker"})
    assert list_sql_queries == []


def test_r30_ticket_list_reports_every_invalid_name_once(list_context, list_sql_queries) -> None:
    client, _engine, headers, _tickets = list_context
    unknown_name = 'unknown-"\u0000-é'
    query = [
        ("client_id", "10001"),
        ("unexpected", "unknown-value-marker"),
        ("client_id", "malformed-client-marker"),
        (unknown_name, "another-unknown-marker"),
        ("unexpected", "duplicate-unknown-marker"),
        ("sort_by", "created_at"),
        ("sort_by", "priority"),
        ("sort_by", "another-sort-marker"),
        ("sort_direction", "desc"),
    ]

    response = client.get("/tickets", headers=headers["soporte-demo"], params=query)

    assert_invalid_query_shape(
        response, {"client_id", "unexpected", unknown_name, "sort_by"}, {value for _, value in query}
    )
    assert list_sql_queries == []


def test_r30_ticket_list_checks_access_before_query_shape(auth_context, list_sql_queries) -> None:
    client, _engine = auth_context
    token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    query = [("unexpected", "unknown-value-marker"), ("page", "1"), ("page", "1")]

    anonymous = client.get("/tickets", params=query)
    operations = client.get("/tickets", headers={"Authorization": f"Bearer {token}"}, params=query)

    assert anonymous.status_code == 401
    assert anonymous.json() == {"detail": {"code": "authentication_required"}}
    assert anonymous.headers["WWW-Authenticate"] == "Bearer"
    assert operations.status_code == 403
    assert operations.json() == {"detail": {"code": "forbidden"}}
    assert list_sql_queries == []


def test_r30_ticket_list_accepts_all_allowed_parameters_once(filtered_list_context) -> None:
    client, headers, tickets = filtered_list_context

    response = client.get(
        "/tickets",
        headers=headers["soporte-demo"],
        params={
            "client_id": 10001,
            "category": "Accesos",
            "priority": "Alta",
            "created_from": "2026-02-10T12:00:00Z",
            "created_to": "2026-02-12T12:00:00Z",
            "sort_by": "created_at",
            "sort_direction": "asc",
            "page": 1,
            "page_size": 20,
        },
    )

    assert_ticket_list(response, [tickets[0], tickets[3]])


def test_r30_ticket_list_preserves_client_scope_with_invalid_parameter_names(
    list_context, list_sql_queries
) -> None:
    client, _engine, headers, _tickets = list_context
    query = [
        ("client_id", "10002"),
        ("unexpected", "unknown-value-marker"),
        ("page", "1"),
        ("page", "2"),
    ]

    response = client.get("/tickets", headers=headers["cliente-10001"], params=query)

    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "forbidden"}}
    assert list_sql_queries == []


def test_r30_ticket_list_reports_nonexistent_client_with_other_invalid_parameters(
    list_context, list_sql_queries
) -> None:
    client, _engine, headers, _tickets = list_context
    query = [
        ("client_id", "99999"),
        ("unexpected", "unknown-value-marker"),
        ("page", "1"),
        ("page", "2"),
    ]

    response = client.get("/tickets", headers=headers["soporte-demo"], params=query)

    assert_invalid_query_shape(
        response, {"client_id", "unexpected", "page"}, {value for _, value in query}
    )
    assert len(list_sql_queries) == 1
    assert "FROM clients" in list_sql_queries[0]


@pytest.mark.parametrize("client_ids", [("10001", "10002"), ("10002", "10001")])
def test_r30_ticket_list_rejects_repeated_client_id_without_checking_either_id(
    list_context, list_sql_queries, client_ids
) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get(
        "/tickets",
        headers=headers["cliente-10001"],
        params=[("client_id", client_id) for client_id in client_ids],
    )

    assert_invalid_query_shape(response, {"client_id"}, client_ids)
    assert list_sql_queries == []


@pytest.mark.parametrize(
    ("params", "page", "page_size"),
    [
        ({}, 1, 20),
        ({"page": "2"}, 2, 20),
        ({"page_size": "7"}, 1, 7),
    ],
)
def test_r24_ticket_list_defaults_each_omitted_pagination_parameter(
    list_context, params, page, page_size
) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert response.status_code == 200
    body = response.json()
    assert body["page"] == page
    assert body["page_size"] == page_size


@pytest.mark.parametrize(
    ("params", "page", "page_size"),
    [
        ({"page": "1", "page_size": "1"}, 1, 1),
        ({"page": "0002", "page_size": "0100"}, 2, 100),
        ({"page": "9223372036854775808", "page_size": "20"}, 9223372036854775808, 20),
    ],
)
def test_r26_ticket_list_accepts_decimal_integers_and_size_limits(
    list_context, params, page, page_size
) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert response.status_code == 200
    body = response.json()
    assert body["page"] == page
    assert body["page_size"] == page_size


@pytest.mark.parametrize(
    ("params", "invalid_fields"),
    [
        ({"page": "0"}, {"page"}),
        ({"page": "-1"}, {"page"}),
        ({"page": "1.0"}, {"page"}),
        ({"page": "1e2"}, {"page"}),
        ({"page": "page-marker"}, {"page"}),
        ({"page": ""}, {"page"}),
        ({"page_size": "0"}, {"page_size"}),
        ({"page_size": "-1"}, {"page_size"}),
        ({"page_size": "101"}, {"page_size"}),
        ({"page_size": "2.0"}, {"page_size"}),
        ({"page_size": "size-marker"}, {"page_size"}),
        ({"page": "page-marker", "page_size": "size-marker"}, {"page", "page_size"}),
    ],
)
def test_r26_ticket_list_rejects_invalid_pagination(
    list_context, list_sql_queries, params, invalid_fields
) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert_invalid_query_shape(
        response, invalid_fields, {value for value in params.values() if "marker" in value}
    )
    assert list_sql_queries == []


def test_r26_ticket_list_validates_access_before_pagination(auth_context, list_sql_queries) -> None:
    client, _engine = auth_context
    ops_token = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    client_token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    params = {"page": "page-marker", "page_size": "size-marker"}

    anonymous = client.get("/tickets", params=params)
    operations = client.get(
        "/tickets", headers={"Authorization": f"Bearer {ops_token}"}, params=params
    )
    foreign_client = client.get(
        "/tickets",
        headers={"Authorization": f"Bearer {client_token}"},
        params={**params, "client_id": "10002"},
    )

    assert anonymous.status_code == 401
    for response in (operations, foreign_client):
        assert response.status_code == 403
        assert response.json() == {"detail": {"code": "forbidden"}}
    assert list_sql_queries == []


@pytest.mark.parametrize("unknown_client", [False, True], ids=["unfiltered", "unknown-client"])
def test_r23_r26_ticket_list_reports_invalid_filters_order_and_pagination_together(
    list_context, list_sql_queries, unknown_client
) -> None:
    client, _engine, headers, _tickets = list_context
    params = {
        "category": "catalog-marker",
        "sort_by": "field-marker",
        "page": "page-marker",
        "page_size": "size-marker",
    }
    if unknown_client:
        params["client_id"] = "99999"

    response = client.get("/tickets", headers=headers["soporte-demo"], params=params)

    assert_invalid_query_shape(response, set(params), set(params.values()))
    if unknown_client:
        assert len(list_sql_queries) == 1
        assert "FROM clients" in list_sql_queries[0]
    else:
        assert list_sql_queries == []


def test_r26_ticket_list_reports_invalid_pagination_and_nonexistent_client(
    list_context, list_sql_queries
) -> None:
    client, _engine, headers, _tickets = list_context

    response = client.get(
        "/tickets",
        headers=headers["soporte-demo"],
        params={"client_id": "99999", "page": "page-marker"},
    )

    assert_invalid_query_shape(response, {"client_id", "page"}, {"99999", "page-marker"})
    assert len(list_sql_queries) == 1
    assert "FROM clients" in list_sql_queries[0]


def test_r24_r26_ticket_list_documents_pagination_contract() -> None:
    schema = app.openapi()
    operation = schema["paths"]["/tickets"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}

    for field, default in (("page", 1), ("page_size", 20)):
        parameter = parameters[field]
        assert parameter["in"] == "query"
        assert not parameter["required"]
        assert parameter["schema"]["type"] == "integer"
        assert parameter["schema"]["minimum"] == 1
        assert parameter["schema"]["default"] == default
    assert "maximum" not in parameters["page"]["schema"]
    assert parameters["page_size"]["schema"]["maximum"] == 100

    response_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    response_schema = schema["components"]["schemas"][response_ref.rsplit("/", 1)[-1]]
    for field in ("page", "page_size"):
        assert field in response_schema["required"]
        assert response_schema["properties"][field]["type"] == "integer"
