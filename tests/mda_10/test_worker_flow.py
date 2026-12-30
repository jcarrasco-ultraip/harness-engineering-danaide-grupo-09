import subprocess
import sys
from datetime import timedelta

from auth_helpers import insert_tickets, ticket_rows
from sqlalchemy import func, select

from app.models import Identity

_MARKS = ("first_response_breach_marked", "resolution_breach_marked")


def _run_worker():
    subprocess.run(
        [sys.executable, "-m", "app.sla_worker", "--once"],
        timeout=30,
        check=True,
    )


def _assert_ticket(ticket, ticket_id, client_id, *, marked, level, assignee_id):
    assert ticket["id"] == ticket_id
    assert ticket["client_id"] == client_id
    assert ticket["status"] == "abierto"
    assert ticket["level"] == level
    assert ticket["assignee_id"] == assignee_id
    for mark in _MARKS:
        assert ticket[mark] is marked


def _assert_lists(client, headers, visible, **state):
    marked = state["marked"]
    for value, expected in (("false", {} if marked else visible), ("true", visible if marked else {})):
        response = client.get("/tickets", headers=headers, params=dict.fromkeys(_MARKS, value))
        assert response.status_code == 200, response.text
        page = response.json()
        assert page["total"] == len(page["items"]) == len(expected)
        assert {ticket["id"] for ticket in page["items"]} == expected.keys()
        for ticket in page["items"]:
            ticket_id = ticket["id"]
            _assert_ticket(ticket, ticket_id, expected[ticket_id], **state)


def _assert_details(client, headers, tickets, **state):
    for ticket_id, client_id in tickets.items():
        response = client.get(f"/tickets/{ticket_id}", headers=headers)
        assert response.status_code == 200, response.text
        detail = response.json()
        _assert_ticket(detail, ticket_id, client_id, **state)
        assert detail["sla"]["first_response"]["status"] == "incumplido"
        assert detail["sla"]["resolution"]["status"] == "incumplido"


def test_r1_r2_r6_r7_worker_cycles_update_marked_lists_and_keep_client_scope(
    ticket_sessions, valid_ticket_payload, subtests,
):
    client, engine, sessions = ticket_sessions
    with engine.connect() as connection:
        agent_id, now = connection.execute(
            select(Identity.id, func.statement_timestamp()).where(Identity.username == "soporte-demo")
        ).one()
    overdue = {**valid_ticket_payload, "created_at": now - timedelta(days=1), "assignee_id": agent_id}
    (first,) = insert_tickets(engine, [overdue])
    tickets = {first["id"]: first["client_id"]}

    def check_readers(cycle, *, marked, level, assignee_id):
        state = {"marked": marked, "level": level, "assignee_id": assignee_id}
        with subtests.test(cycle=cycle, reader="soporte-demo"):
            _assert_details(client, sessions["soporte-demo"], tickets, **state)
            _assert_lists(client, sessions["soporte-demo"], tickets, **state)
        for username, owner in (("cliente-10001", 10001), ("cliente-10002", 10002)):
            with subtests.test(cycle=cycle, reader=username):
                visible = {
                    ticket_id: client_id for ticket_id, client_id in tickets.items()
                    if owner == client_id
                }
                _assert_lists(client, sessions[username], visible, **state)

    check_readers(0, marked=False, level=1, assignee_id=agent_id)
    # Insert the second ticket only after all initial GETs. Observe it in PostgreSQL first.
    (second,) = insert_tickets(engine, [{**overdue, "client_id": 10002}])
    tickets[second["id"]] = second["client_id"]
    pending = ticket_rows(engine)
    assert {row.id: row.client_id for row in pending} == tickets
    for row in pending:
        _assert_ticket(row._mapping, row.id, tickets[row.id], marked=False, level=1, assignee_id=agent_id)

    _run_worker()
    confirmed = ticket_rows(engine)
    assert [row._mapping for row in confirmed] == [
        {
            **row._mapping, "level": 2, "assignee_id": None,
            "first_response_breach_marked": True, "resolution_breach_marked": True,
        }
        for row in pending
    ]
    check_readers(1, marked=True, level=2, assignee_id=None)

    _run_worker()
    assert ticket_rows(engine) == confirmed
    check_readers(2, marked=True, level=2, assignee_id=None)
