from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import login_as
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from app.main import app
from app.models import Category, Session, Ticket

FIRST_RESPONSE_MARK = "first_response_breach_marked"
RESOLUTION_MARK = "resolution_breach_marked"


def _headers(client, username, password_name):
    token = login_as(client, username, password_name)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def marked_tickets(auth_context):
    client, engine = auth_context
    support = _headers(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    owner = _headers(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    early = datetime(2026, 2, 10, 12, tzinfo=UTC)
    later = early + timedelta(days=1)
    records = (
        ("unmarked", 10001, "Accesos", "Alta", early, False, False),
        ("first-only", 10001, "Accesos", "Alta", early, True, False),
        ("resolution-only", 10001, "Accesos", "Alta", early, False, True),
        ("both-earlier", 10001, "Accesos", "Alta", early, True, True),
        ("both-a", 10001, "Accesos", "Alta", later, True, True),
        ("both-b", 10001, "Accesos", "Alta", later, True, True),
        ("both-other-category", 10001, "Conectividad", "Alta", later, True, True),
        ("both-other-priority", 10001, "Accesos", "Urgente", later, True, True),
        ("both-other-client", 10002, "Accesos", "Alta", later, True, True),
    )
    ids = {}
    with engine.begin() as connection:
        category_ids = dict(connection.execute(select(Category.name, Category.id)).all())
        for name, client_id, category, priority, created_at, first_mark, resolution_mark in records:
            ids[name] = connection.scalar(
                Ticket.__table__.insert()
                .values(
                    client_id=client_id,
                    category_id=category_ids[category],
                    priority=priority,
                    description=f"synthetic-breach-filter-{name}",
                    created_at=created_at,
                    level=3,
                    first_response_breach_marked=first_mark,
                    resolution_breach_marked=resolution_mark,
                )
                .returning(Ticket.id)
            )
    return client, engine, support, owner, ids


def _assert_page(response, expected_ids, *, total, page=1, page_size=20):
    assert response.status_code == 200, response.text
    body = response.json()
    assert [ticket["id"] for ticket in body["items"]] == expected_ids
    assert body["total"] == total
    assert body["page"] == page
    assert body["page_size"] == page_size


def test_r2_filters_by_each_persisted_mark(marked_tickets):
    client, _engine, support, _owner, ids = marked_tickets
    marked_both = tuple(name for name in ids if name.startswith("both-"))
    for params, names in (
        ({}, ids),
        ({FIRST_RESPONSE_MARK: "true"}, ("first-only", *marked_both)),
        ({FIRST_RESPONSE_MARK: "false"}, ("unmarked", "resolution-only")),
        ({RESOLUTION_MARK: "true"}, ("resolution-only", *marked_both)),
        ({RESOLUTION_MARK: "false"}, ("unmarked", "first-only")),
        ({FIRST_RESPONSE_MARK: "false", RESOLUTION_MARK: "false"}, ("unmarked",)),
        ({FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "false"}, ("first-only",)),
        ({FIRST_RESPONSE_MARK: "false", RESOLUTION_MARK: "true"}, ("resolution-only",)),
        ({FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "true"}, marked_both),
    ):
        response = client.get(
            "/tickets", headers=support, params={"sort_direction": "asc", **params}
        )

        _assert_page(response, [ids[name] for name in names], total=len(names))


def test_r2_combines_mark_and_existing_filters_before_ordering_and_paging(marked_tickets):
    client, _engine, support, _owner, ids = marked_tickets
    params = {
        FIRST_RESPONSE_MARK: "true",
        RESOLUTION_MARK: "true",
        "client_id": "10001",
        "category": "Accesos",
        "created_from": "2026-02-11T12:00:00Z",
        "created_to": "2026-02-11T12:00:00Z",
        "sort_by": "priority",
        "sort_direction": "desc",
        "page_size": "1",
    }
    # The urgent ticket has a higher ID and must come before the high-priority pair.
    ordered_matches = ("both-other-priority", "both-a", "both-b")
    expected_pages = [[ids[name]] for name in ordered_matches] + [[]]
    for page, expected in enumerate(expected_pages, start=1):
        response = client.get("/tickets", headers=support, params={**params, "page": page})

        _assert_page(response, expected, total=3, page=page, page_size=1)

    response = client.get("/tickets", headers=support, params={**params, "priority": "Alta"})

    _assert_page(response, [ids["both-a"]], total=2, page_size=1)


def test_r2_count_and_page_use_the_same_read_only_snapshot_when_a_mark_changes(marked_tickets):
    client, engine, support, _owner, ids = marked_tickets
    reads = []

    def commit_mark_after_count(connection, _cursor, statement, *_args):
        if not statement.lstrip().upper().startswith("SELECT") or "FROM tickets" not in statement:
            return
        reads.append((
            connection.exec_driver_sql("SHOW transaction_isolation").scalar_one(),
            connection.exec_driver_sql("SHOW transaction_read_only").scalar_one(),
        ))
        if len(reads) == 1:
            with engine.begin() as writer:
                writer.execute(
                    Ticket.__table__.update()
                    .where(Ticket.id == ids["unmarked"])
                    .values(resolution_breach_marked=True)
                )

    params = {RESOLUTION_MARK: "false", "sort_direction": "asc"}
    event.listen(Engine, "after_cursor_execute", commit_mark_after_count)
    try:
        response = client.get("/tickets", headers=support, params=params)
    finally:
        event.remove(Engine, "after_cursor_execute", commit_mark_after_count)

    _assert_page(response, [ids["unmarked"], ids["first-only"]], total=2)
    assert reads == [("repeatable read", "on"), ("repeatable read", "on")]
    following = client.get("/tickets", headers=support, params=params)

    _assert_page(following, [ids["first-only"]], total=1)


def _assert_validation_errors(response, fields):
    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"detail"}
    assert len(body["detail"]) == len(fields)
    assert {tuple(error["loc"]) for error in body["detail"]} == {
        ("query", field) for field in fields
    }
    assert all(set(error) == {"type", "loc", "msg"} for error in body["detail"])


def test_r3_rejects_invalid_marks_and_accumulates_query_errors(auth_context):
    client, _engine = auth_context
    support = _headers(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    cases = [
        ([(RESOLUTION_MARK, "true"), (RESOLUTION_MARK, "true")], {RESOLUTION_MARK}),
        ([(FIRST_RESPONSE_MARK, "true"), (FIRST_RESPONSE_MARK, "false")], {FIRST_RESPONSE_MARK}),
        ({"page": "0", RESOLUTION_MARK: "1"}, {"page", RESOLUTION_MARK}),
        ({FIRST_RESPONSE_MARK: "false", "page": "0", "page_size": "101"}, {"page", "page_size"}),
        (
            [("client_id", "10001"), ("client_id", "10002"), (RESOLUTION_MARK, "TRUE")],
            {"client_id", RESOLUTION_MARK},
        ),
        (
            {FIRST_RESPONSE_MARK: "true", "unexpected": "private-marker", "client_id": "bad", "page": "0"},
            {"unexpected", "client_id", "page"},
        ),
        (
            {RESOLUTION_MARK: "false", "client_id": "99999", "sort_direction": "bad"},
            {"client_id", "sort_direction"},
        ),
        (
            {
                FIRST_RESPONSE_MARK: "",
                RESOLUTION_MARK: "False",
                "category": "bad",
                "priority": "bad",
                "created_from": "2026-02-12T12:00:00Z",
                "created_to": "2026-02-11T12:00:00Z",
                "sort_by": "bad",
            },
            {FIRST_RESPONSE_MARK, RESOLUTION_MARK, "category", "priority", "created_from", "created_to", "sort_by"},
        ),
    ]
    for query, expected_fields in cases:
        response = client.get("/tickets", headers=support, params=query)

        _assert_validation_errors(response, expected_fields)
        assert "private-marker" not in response.text


@pytest.mark.parametrize("credential", ["missing", "invalid", "expired", "operations"])
def test_r4_r5_denies_access_before_validating_mark_filters(auth_context, credential):
    client, engine = auth_context
    if credential == "operations":
        headers = _headers(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    elif credential == "expired":
        headers = _headers(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
        with engine.begin() as connection:
            connection.execute(
                Session.__table__.update().values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
    elif credential == "invalid":
        headers = {"Authorization": "Bearer nonexistent-synthetic-session"}
    else:
        headers = {}

    for value in ("true", "INVALID"):
        response = client.get("/tickets", headers=headers, params={FIRST_RESPONSE_MARK: value})

        if credential == "operations":
            assert response.status_code == 403
            assert response.json() == {"detail": {"code": "forbidden"}}
        else:
            assert response.status_code == 401
            assert response.json() == {"detail": {"code": "authentication_required"}}
            assert response.headers["WWW-Authenticate"] == "Bearer"


def test_r6_level_one_support_lists_level_three_tickets_of_both_clients(marked_tickets):
    client, _engine, support, _owner, ids = marked_tickets
    params = {FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "true", "sort_direction": "asc"}
    global_response = client.get("/tickets", headers=support, params=params)
    client_response = client.get(
        "/tickets", headers=support, params={**params, "client_id": "10002"}
    )

    both = [ticket_id for name, ticket_id in ids.items() if name.startswith("both-")]
    _assert_page(global_response, both, total=len(both))
    assert {(item["client_id"], item["level"]) for item in global_response.json()["items"]} == {
        (10001, 3), (10002, 3)
    }
    _assert_page(client_response, [ids["both-other-client"]], total=1)


def test_r7_client_scope_applies_to_filtered_and_unfiltered_rows_and_totals(marked_tickets):
    client, _engine, _support, owner, ids = marked_tickets
    own_ids = [ticket_id for name, ticket_id in ids.items() if name != "both-other-client"]
    both_ids = [
        ticket_id for name, ticket_id in ids.items()
        if name.startswith("both-") and name != "both-other-client"
    ]
    for filters, expected in (
        ({}, own_ids),
        ({FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "true"}, both_ids),
    ):
        params = {"sort_direction": "asc", **filters}
        response = client.get("/tickets", headers=owner, params=params)
        empty = client.get("/tickets", headers=owner, params={**params, "page": "2"})

        _assert_page(response, expected, total=len(expected))
        assert all(item["client_id"] == 10001 for item in response.json()["items"])
        _assert_page(empty, [], total=len(expected), page=2)


def test_r9_single_foreign_client_takes_precedence_over_invalid_filters(auth_context):
    client, _engine = auth_context
    owner = _headers(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    queries = []

    def capture_data_query(_connection, _cursor, statement, *_args):
        if "FROM tickets" in statement or "FROM clients" in statement:
            queries.append(statement)

    event.listen(Engine, "before_cursor_execute", capture_data_query)
    try:
        for client_id in ("10002", "99999", str(2**63), "9" * 5000):
            for mark in ("true", "INVALID"):
                response = client.get(
                    "/tickets", headers=owner,
                    params={"client_id": client_id, RESOLUTION_MARK: mark},
                )

                assert response.status_code == 403
                assert response.json() == {"detail": {"code": "forbidden"}}
    finally:
        event.remove(Engine, "before_cursor_execute", capture_data_query)
    assert queries == []


def test_r9_repeated_client_id_yields_one_error_with_the_invalid_mark(auth_context):
    client, _engine = auth_context
    owner = _headers(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    for first_id, second_id in (("10001", "10002"), ("10002", "10001")):
        response = client.get(
            "/tickets", headers=owner,
            params=[("client_id", first_id), ("client_id", second_id), (RESOLUTION_MARK, "INVALID")],
        )

        _assert_validation_errors(response, {"client_id", RESOLUTION_MARK})


def test_r3_openapi_documents_optional_literal_mark_parameters():
    operation = app.openapi()["paths"]["/tickets"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}

    for field in (FIRST_RESPONSE_MARK, RESOLUTION_MARK):
        parameter = parameters[field]
        assert parameter["in"] == "query"
        assert parameter["required"] is False
        assert parameter["schema"]["type"] == "string"
        assert parameter["schema"]["enum"] == ["true", "false"]
