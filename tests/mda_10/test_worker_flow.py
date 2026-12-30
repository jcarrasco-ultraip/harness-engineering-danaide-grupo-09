import subprocess
import sys
from datetime import timedelta

from auth_helpers import login_as
from sqlalchemy import func, select

from app.models import Category, Identity, Ticket

_MARKS = ("first_response_breach_marked", "resolution_breach_marked")


def _insert_overdue_ticket(engine, client_id, category_id, agent_id):
    with engine.begin() as connection:
        now = connection.scalar(select(func.statement_timestamp()))
        return connection.scalar(
            Ticket.__table__.insert()
            .values(
                client_id=client_id,
                category_id=category_id,
                priority="Alta",
                description="Ticket sintético vencido.",
                created_at=now - timedelta(days=1),
                assignee_id=agent_id,
                status="abierto",
                level=1,
            )
            .returning(Ticket.id)
        )


def _run_worker(expected_count):
    result = subprocess.run(
        [sys.executable, "-m", "app.sla_worker", "--once"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stdout
    assert f"first_response={expected_count} resolution={expected_count} " in result.stdout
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


def test_r1_r2_r6_r7_worker_cycles_update_marked_lists_and_keep_client_scope(auth_context):
    client, engine = auth_context
    headers = {}
    for scope, username, password_name in (
        ("support", "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT"),
        (10001, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001"),
        (10002, "cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002"),
    ):
        token = login_as(client, username, password_name)
        headers[scope] = {"Authorization": f"Bearer {token}"}

    with engine.connect() as connection:
        category_id = connection.scalar(select(Category.id).where(Category.name == "Accesos"))
        agent_id = connection.scalar(select(Identity.id).where(Identity.username == "soporte-demo"))

    ticket_ids = {10001: _insert_overdue_ticket(engine, 10001, category_id, agent_id)}

    def assert_http_views(*, marked, level, assignee_id):
        state = {"marked": marked, "level": level, "assignee_id": assignee_id}
        for scope, authorization in headers.items():
            visible = {
                ticket_id: client_id
                for client_id, ticket_id in ticket_ids.items()
                if scope == "support" or scope == client_id
            }
            for value, expected in (("false", {} if marked else visible),
                                    ("true", visible if marked else {})):
                response = client.get(
                    "/tickets", headers=authorization, params=dict.fromkeys(_MARKS, value),
                )
                assert response.status_code == 200, response.text
                page = response.json()
                assert page["total"] == len(expected)
                assert len(page["items"]) == len(expected)
                assert {ticket["id"] for ticket in page["items"]} == expected.keys()
                for ticket in page["items"]:
                    ticket_id = ticket["id"]
                    _assert_ticket(ticket, ticket_id, expected[ticket_id], **state)

            for ticket_id, client_id in visible.items():
                response = client.get(f"/tickets/{ticket_id}", headers=authorization)
                assert response.status_code == 200, response.text
                detail = response.json()
                _assert_ticket(detail, ticket_id, client_id, **state)
                assert detail["sla"]["first_response"]["status"] == "incumplido"
                assert detail["sla"]["resolution"]["status"] == "incumplido"

    assert_http_views(marked=False, level=1, assignee_id=agent_id)
    ticket_ids[10002] = _insert_overdue_ticket(engine, 10002, category_id, agent_id)

    # Read committed state from PostgreSQL before making any HTTP request for the second ticket.
    for expected_count in (2, 0):
        _run_worker(expected_count)
        with engine.connect() as observer:
            tickets = observer.execute(select(Ticket.__table__)).mappings().all()
        assert len(tickets) == len(ticket_ids)
        assert {ticket["id"] for ticket in tickets} == set(ticket_ids.values())
        for ticket in tickets:
            client_id = ticket["client_id"]
            _assert_ticket(ticket, ticket_ids[client_id], client_id, marked=True, level=2, assignee_id=None)
        assert_http_views(marked=True, level=2, assignee_id=None)
