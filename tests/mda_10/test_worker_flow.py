import subprocess
import sys
from datetime import timedelta

from auth_helpers import insert_tickets, ticket_rows
from sqlalchemy import func, select

from app.models import Identity

_MARKS = ("first_response_breach_marked", "resolution_breach_marked")


def _run_worker(expected_count):
    result = subprocess.run(
        [sys.executable, "-m", "app.sla_worker", "--once"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
        check=True,
    )
    assert result.stdout.count("sla_detection cutoff=") == 1
    assert f"first_response={expected_count} resolution={expected_count} " in result.stdout
    assert result.stdout.count("sla_cycle_confirmed") == 1
    assert any(
        "sla_cycle_confirmed" in line and f"tickets={expected_count} " in line
        for line in result.stdout.splitlines()
    ), result.stdout


def _assert_ticket(ticket, ticket_id, client_id, *, marked, level, assignee_id):
    assert ticket["id"] == ticket_id
    assert ticket["client_id"] == client_id
    assert ticket["status"] == "abierto"
    assert ticket["level"] == level
    assert ticket["assignee_id"] == assignee_id
    for mark in _MARKS:
        assert ticket[mark] is marked


def _assert_http_views(client, headers, visible, *, marked, level, assignee_id):
    state = {"marked": marked, "level": level, "assignee_id": assignee_id}
    for value, expected in (("false", {} if marked else visible), ("true", visible if marked else {})):
        response = client.get("/tickets", headers=headers, params=dict.fromkeys(_MARKS, value))
        assert response.status_code == 200, response.text
        page = response.json()
        assert page["total"] == len(page["items"]) == len(expected)
        assert {ticket["id"] for ticket in page["items"]} == expected.keys()
        for ticket in page["items"]:
            ticket_id = ticket["id"]
            _assert_ticket(ticket, ticket_id, expected[ticket_id], **state)

    for ticket_id, client_id in visible.items():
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
        for username, owner in (("soporte-demo", None), ("cliente-10001", 10001), ("cliente-10002", 10002)):
            with subtests.test(cycle=cycle, reader=username):
                visible = {
                    ticket_id: client_id for ticket_id, client_id in tickets.items()
                    if owner is None or owner == client_id
                }
                _assert_http_views(
                    client, sessions[username], visible, marked=marked, level=level, assignee_id=assignee_id,
                )

    check_readers(0, marked=False, level=1, assignee_id=agent_id)
    # Insert the second ticket only after all initial GETs. Observe it in PostgreSQL first.
    (second,) = insert_tickets(engine, [{**overdue, "client_id": 10002}])
    tickets[second["id"]] = second["client_id"]
    _run_worker(2)
    confirmed = ticket_rows(engine)
    assert {row.id: row.client_id for row in confirmed} == tickets
    for row in confirmed:
        _assert_ticket(row._mapping, row.id, tickets[row.id], marked=True, level=2, assignee_id=None)
    check_readers(1, marked=True, level=2, assignee_id=None)

    _run_worker(0)
    assert ticket_rows(engine) == confirmed
    check_readers(2, marked=True, level=2, assignee_id=None)
