from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import insert_tickets, session_for
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.main import app
from app.models import Session, Ticket

FIRST_RESPONSE_MARK = "first_response_breach_marked"
RESOLUTION_MARK = "resolution_breach_marked"
CREATED_AT = datetime(2026, 2, 11, 12, tzinfo=UTC)


@pytest.fixture
def insert_marked_ids(seeded_auth_engine, valid_ticket_payload):
    """Insert one batch per scenario and use only the IDs assigned by PostgreSQL."""
    base = {
        **valid_ticket_payload,
        "created_at": CREATED_AT,
        "level": 3,
        FIRST_RESPONSE_MARK: True,
        RESOLUTION_MARK: True,
    }

    def insert(*cases):
        tickets = insert_tickets(seeded_auth_engine, [{**base, **case} for case in cases])
        return [ticket["id"] for ticket in tickets]

    return insert


def _assert_page(response, expected_ids, *, total, page=1, page_size=20):
    assert response.status_code == 200, response.text
    body = response.json()
    assert [ticket["id"] for ticket in body["items"]] == expected_ids
    assert body["total"] == total
    assert body["page"] == page
    assert body["page_size"] == page_size


def test_r2_filters_by_each_persisted_mark(auth_context, support_headers, insert_marked_ids, subtests):
    client, _ = auth_context
    neither, first, resolution, both = insert_marked_ids(
        {FIRST_RESPONSE_MARK: False, RESOLUTION_MARK: False, "created_at": CREATED_AT + timedelta(days=1)},
        {RESOLUTION_MARK: False},
        {FIRST_RESPONSE_MARK: False},
        {},
    )
    for params, expected in (
        ({}, [neither, first, resolution, both]),
        ({FIRST_RESPONSE_MARK: "true"}, [first, both]),
        ({FIRST_RESPONSE_MARK: "false"}, [neither, resolution]),
        ({RESOLUTION_MARK: "true"}, [resolution, both]),
        ({RESOLUTION_MARK: "false"}, [neither, first]),
        ({FIRST_RESPONSE_MARK: "false", RESOLUTION_MARK: "false"}, [neither]),
        ({FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "false"}, [first]),
        ({FIRST_RESPONSE_MARK: "false", RESOLUTION_MARK: "true"}, [resolution]),
        ({FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "true"}, [both]),
    ):
        with subtests.test(filters=params):
            response = client.get("/tickets", headers=support_headers, params=params)
            _assert_page(response, expected, total=len(expected))


def test_r2_combines_mark_and_existing_filters_before_ordering_and_paging(
    auth_context, support_headers, insert_marked_ids, subtests,
):
    client, _ = auth_context
    # Each extra row misses one predicate. The urgent ticket must precede both tied IDs.
    high_a, high_b, urgent, *_ = insert_marked_ids(
        {}, {}, {"priority": "Urgente"},
        {"client_id": 10002},
        {"category": "Conectividad"},
        {"created_at": CREATED_AT - timedelta(seconds=1)},
        {"created_at": CREATED_AT + timedelta(seconds=1)},
        {FIRST_RESPONSE_MARK: False},
        {RESOLUTION_MARK: False},
    )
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
    for page, expected in enumerate(([urgent], [high_a], [high_b], []), start=1):
        with subtests.test(page=page):
            response = client.get("/tickets", headers=support_headers, params={**params, "page": page})
            _assert_page(response, expected, total=3, page=page, page_size=1)

    response = client.get("/tickets", headers=support_headers, params={**params, "priority": "Alta"})
    _assert_page(response, [high_a], total=2, page_size=1)


def test_r2_count_and_page_use_the_same_read_only_snapshot_when_a_mark_changes(
    auth_context, support_headers, insert_marked_ids,
):
    client, engine = auth_context
    changed, unchanged = insert_marked_ids({RESOLUTION_MARK: False}, {RESOLUTION_MARK: False})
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
                    .where(Ticket.id == changed)
                    .values(resolution_breach_marked=True)
                )

    params = {RESOLUTION_MARK: "false", "sort_direction": "asc"}
    event.listen(Engine, "after_cursor_execute", commit_mark_after_count)
    try:
        response = client.get("/tickets", headers=support_headers, params=params)
    finally:
        event.remove(Engine, "after_cursor_execute", commit_mark_after_count)

    _assert_page(response, [changed, unchanged], total=2)
    assert reads == [("repeatable read", "on"), ("repeatable read", "on")]
    following = client.get("/tickets", headers=support_headers, params=params)

    _assert_page(following, [unchanged], total=1)


def _assert_validation_errors(response, fields):
    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"detail"}
    assert len(body["detail"]) == len(fields)
    assert {tuple(error["loc"]) for error in body["detail"]} == {
        ("query", field) for field in fields
    }
    assert all(set(error) == {"type", "loc", "msg"} for error in body["detail"])


def test_r3_rejects_invalid_marks_and_accumulates_query_errors(auth_context, support_headers, subtests):
    client, _ = auth_context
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
        with subtests.test(query=query):
            response = client.get("/tickets", headers=support_headers, params=query)
            _assert_validation_errors(response, expected_fields)
            assert "private-marker" not in response.text


def test_r4_denies_missing_invalid_and_expired_sessions_before_validation(
    auth_context, client_headers, subtests,
):
    client, engine = auth_context
    with engine.begin() as connection:
        connection.execute(Session.__table__.update().values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))

    for credential, headers in (
        ("missing", {}),
        ("invalid", {"Authorization": "Bearer nonexistent-synthetic-session"}),
        ("expired", client_headers),
    ):
        for value in ("true", "INVALID"):
            with subtests.test(credential=credential, mark=value):
                response = client.get("/tickets", headers=headers, params={FIRST_RESPONSE_MARK: value})
                assert response.status_code == 401
                assert response.json() == {"detail": {"code": "authentication_required"}}
                assert response.headers["WWW-Authenticate"] == "Bearer"


def test_r5_denies_operations_before_validating_mark_filters(auth_context, subtests):
    client, engine = auth_context
    headers = session_for(engine, "operaciones-demo")
    for value in ("true", "INVALID"):
        with subtests.test(mark=value):
            response = client.get("/tickets", headers=headers, params={FIRST_RESPONSE_MARK: value})
            assert response.status_code == 403
            assert response.json() == {"detail": {"code": "forbidden"}}


def test_r6_level_one_support_lists_level_three_tickets_of_both_clients(
    auth_context, support_headers, insert_marked_ids,
):
    client, _ = auth_context
    first, other, _excluded = insert_marked_ids(
        {}, {"client_id": 10002}, {"client_id": 10002, RESOLUTION_MARK: False},
    )
    params = {FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "true"}
    global_response = client.get("/tickets", headers=support_headers, params=params)
    _assert_page(global_response, [first, other], total=2)
    assert [(item["client_id"], item["level"]) for item in global_response.json()["items"]] == [
        (10001, 3), (10002, 3),
    ]

    filtered = client.get("/tickets", headers=support_headers, params={**params, "client_id": "10002"})
    _assert_page(filtered, [other], total=1)


def test_r7_client_scope_applies_to_filtered_and_unfiltered_rows_and_totals(
    auth_context, client_headers, insert_marked_ids, subtests,
):
    client, _ = auth_context
    own, unmarked, _foreign = insert_marked_ids(
        {}, {FIRST_RESPONSE_MARK: False, RESOLUTION_MARK: False}, {"client_id": 10002},
    )
    for params, expected in (
        ({}, [own, unmarked]),
        ({FIRST_RESPONSE_MARK: "true", RESOLUTION_MARK: "true"}, [own]),
    ):
        with subtests.test(filters=params):
            response = client.get("/tickets", headers=client_headers, params=params)
            _assert_page(response, expected, total=len(expected))
            assert all(item["client_id"] == 10001 for item in response.json()["items"])
            empty = client.get("/tickets", headers=client_headers, params={**params, "page": 2})
            _assert_page(empty, [], total=len(expected), page=2)


def test_r9_single_foreign_client_takes_precedence_over_invalid_filters(auth_context, client_headers, subtests):
    client, _ = auth_context
    queries = []

    def capture_data_query(_connection, _cursor, statement, *_args):
        if "FROM tickets" in statement or "FROM clients" in statement:
            queries.append(statement)

    event.listen(Engine, "before_cursor_execute", capture_data_query)
    try:
        for case, client_id in (
            ("existing", "10002"), ("missing", "99999"),
            ("overflow", str(2**63)), ("long", "9" * 5000),
        ):
            for mark in ("true", "INVALID"):
                with subtests.test(client=case, mark=mark):
                    queries.clear()
                    response = client.get(
                        "/tickets", headers=client_headers,
                        params={"client_id": client_id, RESOLUTION_MARK: mark},
                    )
                    assert response.status_code == 403
                    assert response.json() == {"detail": {"code": "forbidden"}}
                    assert queries == []
    finally:
        event.remove(Engine, "before_cursor_execute", capture_data_query)


def test_r9_repeated_client_id_yields_one_error_with_the_invalid_mark(auth_context, client_headers, subtests):
    client, _ = auth_context
    for first_id, second_id in (("10001", "10002"), ("10002", "10001")):
        with subtests.test(first_id=first_id):
            response = client.get(
                "/tickets", headers=client_headers,
                params=[("client_id", first_id), ("client_id", second_id), (RESOLUTION_MARK, "INVALID")],
            )
            _assert_validation_errors(response, {"client_id", RESOLUTION_MARK})


def test_r3_openapi_documents_optional_literal_mark_parameters():
    operation = app.openapi()["paths"]["/tickets"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}
    assert len(parameters) == len(operation["parameters"])
    assert set(parameters) == {
        "client_id", "category", "priority", "created_from", "created_to",
        "sort_by", "sort_direction", "page", "page_size", FIRST_RESPONSE_MARK, RESOLUTION_MARK,
    }

    for field in (FIRST_RESPONSE_MARK, RESOLUTION_MARK):
        parameter = parameters[field]
        assert parameter["in"] == "query"
        assert parameter["required"] is False
        assert parameter["schema"]["type"] == "string"
        assert parameter["schema"]["enum"] == ["true", "false"]
