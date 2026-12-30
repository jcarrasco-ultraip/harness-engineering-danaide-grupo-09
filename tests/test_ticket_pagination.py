from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import login_as
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from app.models import Category, Ticket


@pytest.fixture
def pagination_context(auth_context):
    """Controlled PostgreSQL data with ties and more than one default page."""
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
    with engine.begin() as connection:
        category_ids = dict(connection.execute(select(Category.name, Category.id)).all())
        for index in range(48):
            category = "Accesos" if index % 2 == 0 else "Conectividad"
            created_at = datetime(2026, 2, 10, 12, tzinfo=UTC) + timedelta(days=(index // 4) % 3)
            values = {
                "client_id": 10002 if index % 3 == 0 else 10001,
                "category_id": category_ids[category],
                "priority": ("Baja", "Media", "Alta", "Urgente")[index % 4],
                "description": f"synthetic-pagination-ticket-{index}",
                "created_at": created_at,
            }
            ticket_id = connection.scalar(
                Ticket.__table__.insert().values(**values).returning(Ticket.id)
            )
            tickets.append({
                "id": ticket_id,
                "client_id": values["client_id"],
                "category": category,
                "priority": values["priority"],
                "description": values["description"],
                "created_at": created_at.isoformat().replace("+00:00", "Z"),
                "status": "abierto",
                "assignee_id": None,
                "level": 1,
                "first_response_breach_marked": False,
                "resolution_breach_marked": False,
            })
    return client, engine, headers, tickets


def assert_page(response, expected, *, page, page_size, total):
    assert response.status_code == 200, response.text
    assert response.json() == {
        "items": expected,
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@pytest.mark.parametrize("username", ["cliente-10001", "cliente-10002", "soporte-demo"])
def test_r17_r25_default_page_and_total_use_only_authorized_tickets(pagination_context, username):
    client, _engine, headers, tickets = pagination_context
    visible = tickets if username == "soporte-demo" else [
        ticket for ticket in tickets if ticket["client_id"] == int(username.removeprefix("cliente-"))
    ]
    ordered = sorted(visible, key=lambda ticket: ticket["created_at"], reverse=True)

    response = client.get("/tickets", headers=headers[username])

    assert_page(response, ordered[:20], page=1, page_size=20, total=len(visible))


@pytest.mark.parametrize("sort_by", ["created_at", "priority"])
@pytest.mark.parametrize("sort_direction", ["asc", "desc"])
@pytest.mark.parametrize(
    ("username", "client_filter"),
    [("cliente-10001", {}), ("soporte-demo", {}), ("soporte-demo", {"client_id": 10002})],
)
def test_r17_r25_r28_walks_all_pages_without_duplicates_or_omissions(
    pagination_context, username, client_filter, sort_by, sort_direction
):
    client, _engine, headers, tickets = pagination_context
    client_id = 10001 if username == "cliente-10001" else client_filter.get("client_id")
    visible = [ticket for ticket in tickets if client_id is None or ticket["client_id"] == client_id]
    priority_rank = {"Baja": 1, "Media": 2, "Alta": 3, "Urgente": 4}
    ordered = sorted(
        visible,
        key=lambda ticket: ticket["created_at"] if sort_by == "created_at" else priority_rank[ticket["priority"]],
        reverse=sort_direction == "desc",
    )
    page_size = 7
    page_count = (len(ordered) + page_size - 1) // page_size
    visited_ids = []
    for page in range(1, page_count + 2):
        response = client.get(
            "/tickets",
            headers=headers[username],
            params={
                **client_filter,
                "sort_by": sort_by,
                "sort_direction": sort_direction,
                "page": page,
                "page_size": page_size,
            },
        )
        start = (page - 1) * page_size
        assert_page(
            response, ordered[start:start + page_size],
            page=page, page_size=page_size, total=len(ordered),
        )
        visited_ids.extend(ticket["id"] for ticket in response.json()["items"])

    assert visited_ids == [ticket["id"] for ticket in ordered]
    assert len(set(visited_ids)) == len(ordered)


@pytest.mark.parametrize("username", ["cliente-10001", "soporte-demo"])
def test_r17_r25_counts_filtered_tickets_before_paginating(pagination_context, username):
    client, _engine, headers, tickets = pagination_context
    expected = [
        ticket for ticket in tickets
        if (username == "soporte-demo" or ticket["client_id"] == 10001)
        and ticket["category"] == "Accesos"
        and ticket["priority"] == "Alta"
        and ticket["created_at"] <= "2026-02-11T12:00:00Z"
    ]
    expected.sort(key=lambda ticket: ticket["created_at"], reverse=True)

    response = client.get(
        "/tickets",
        headers=headers[username],
        params={
            "category": "Accesos",
            "priority": "Alta",
            "created_from": "2026-02-10T12:00:00Z",
            "created_to": "2026-02-11T12:00:00Z",
            "page": 2,
            "page_size": 3,
        },
    )

    assert len(expected) > 3
    assert_page(response, expected[3:6], page=2, page_size=3, total=len(expected))


@pytest.mark.parametrize("page_size", [1, 100])
def test_r25_applies_the_requested_page_size_at_both_limits(pagination_context, page_size):
    client, _engine, headers, tickets = pagination_context
    ordered = sorted(tickets, key=lambda ticket: ticket["created_at"], reverse=True)

    response = client.get(
        "/tickets", headers=headers["soporte-demo"], params={"page_size": page_size}
    )

    assert_page(response, ordered[:page_size], page=1, page_size=page_size, total=len(tickets))


@pytest.mark.parametrize("page", [1, 3])
def test_r27_no_matches_preserves_requested_pagination_and_zero_total(pagination_context, page):
    client, _engine, headers, _tickets = pagination_context

    response = client.get(
        "/tickets",
        headers=headers["cliente-10001"],
        params={"category": "Equipamiento", "page": page, "page_size": 7},
    )

    assert_page(response, [], page=page, page_size=7, total=0)


@pytest.mark.parametrize("page", [8, 2**63, 10**100])
def test_r27_out_of_range_pages_preserve_the_filtered_total(pagination_context, page):
    client, _engine, headers, tickets = pagination_context
    total = sum(ticket["client_id"] == 10001 for ticket in tickets)

    response = client.get(
        "/tickets",
        headers=headers["soporte-demo"],
        params={"client_id": 10001, "page": str(page), "page_size": 7},
    )

    assert_page(response, [], page=page, page_size=7, total=total)


def test_r25_count_and_items_share_a_read_only_snapshot_during_a_concurrent_insert(pagination_context):
    client, engine, headers, tickets = pagination_context
    reads = []
    inserted_ids = []
    with engine.connect() as connection:
        category_id = connection.scalar(select(Category.id).where(Category.name == "Accesos"))

    def insert_after_first_ticket_read(connection, _cursor, statement, *_args):
        if not statement.lstrip().upper().startswith("SELECT") or "FROM tickets" not in statement:
            return
        reads.append((
            connection.exec_driver_sql("SHOW transaction_isolation").scalar_one(),
            connection.exec_driver_sql("SHOW transaction_read_only").scalar_one(),
        ))
        if len(reads) == 1:
            with engine.begin() as writer:
                inserted_ids.append(writer.scalar(
                    Ticket.__table__.insert().values(
                        client_id=10001,
                        category_id=category_id,
                        priority="Alta",
                        description="synthetic-concurrent-pagination-ticket",
                        created_at=datetime(2026, 2, 14, 12, tzinfo=UTC),
                    ).returning(Ticket.id)
                ))

    event.listen(Engine, "after_cursor_execute", insert_after_first_ticket_read)
    try:
        response = client.get(
            "/tickets", headers=headers["soporte-demo"], params={"page_size": 100}
        )
    finally:
        event.remove(Engine, "after_cursor_execute", insert_after_first_ticket_read)

    ordered = sorted(tickets, key=lambda ticket: ticket["created_at"], reverse=True)
    assert_page(response, ordered, page=1, page_size=100, total=len(tickets))
    assert reads == [("repeatable read", "on"), ("repeatable read", "on")]
    assert len(inserted_ids) == 1

    following = client.get(
        "/tickets", headers=headers["soporte-demo"], params={"page_size": 100}
    )
    assert following.status_code == 200
    assert following.json()["total"] == len(tickets) + 1
    assert following.json()["items"][0]["id"] == inserted_ids[0]
