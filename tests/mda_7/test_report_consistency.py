import subprocess
import sys
from datetime import UTC, datetime, timedelta

from auth_helpers import login_as, ticket_rows
from sqlalchemy import event, select, update
from sqlalchemy.engine import Engine

from app.models import Category, Identity, Ticket

REPORT_PATH = "/reports/open-tickets-by-level"


def _session_headers(client, username, password_name):
    return {"Authorization": f"Bearer {login_as(client, username, password_name)}"}


def _assert_counts(response, counts):
    assert response.status_code == 200
    assert response.json() == [
        {"level": level, "count": count} for level, count in enumerate(counts, start=1)
    ]


def _backdate_ticket(connection, ticket_id, now):
    # The SLA trigger sets both stored deadlines on INSERT only.
    connection.execute(
        update(Ticket).where(Ticket.id == ticket_id).values(
            created_at=now - timedelta(days=2),
            first_response_due_at=now - timedelta(days=2) + timedelta(hours=1),
            resolution_due_at=now - timedelta(days=2) + timedelta(hours=8),
        )
    )


def _reads_tickets(connection, engine, statement):
    sql = " ".join(statement.lower().split())
    return connection.engine is not engine and sql.startswith("select ") and " from tickets " in f" {sql} "


def test_r6_report_reads_one_confirmed_state_during_concurrent_changes(auth_context):
    client, engine = auth_context
    headers = _session_headers(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    tickets = Ticket.__table__
    with engine.begin() as connection:
        category_id = connection.scalar(select(Category.id).where(Category.name == "Accesos"))
        synthetic_ticket = {
            "client_id": 10001,
            "category_id": category_id,
            "priority": "Alta",
            "description": "synthetic-concurrent-report",
        }
        escalated_id, closed_id = connection.execute(
            tickets.insert().returning(Ticket.id),
            [{**synthetic_ticket, "level": 2}, {**synthetic_ticket, "level": 2}],
        ).scalars().all()

    reads = []
    committed_backend_pids = []

    def commit_after_first_read(connection, cursor, statement, parameters, context, executemany):
        if not _reads_tickets(connection, engine, statement):
            return
        with connection.connection.driver_connection.cursor() as observer:
            observer.execute("SHOW transaction_isolation")
            isolation, = observer.fetchone()
            observer.execute("SHOW transaction_read_only")
            read_only, = observer.fetchone()
        reads.append((statement, isolation, read_only))
        if len(reads) == 1:
            with engine.begin() as writer:
                writer.exec_driver_sql("SET LOCAL statement_timeout = '5s'")
                writer_pid = writer.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
                assert writer_pid != connection.connection.driver_connection.info.backend_pid
                writer.execute(tickets.insert().values(**synthetic_ticket, level=1))
                writer.execute(update(Ticket).where(Ticket.id == escalated_id).values(level=3))
                writer.execute(
                    update(Ticket).where(Ticket.id == closed_id).values(
                        status="cerrado", closed_at=datetime.now(UTC),
                    )
                )
            committed_backend_pids.append(writer_pid)

    event.listen(Engine, "after_cursor_execute", commit_after_first_read)
    try:
        response = client.get(REPORT_PATH, headers=headers)
    finally:
        event.remove(Engine, "after_cursor_execute", commit_after_first_read)

    assert len(committed_backend_pids) == 1
    _assert_counts(response, (0, 2, 0))
    read, = reads
    statement, isolation, read_only = read
    assert "GROUP BY" in statement.upper()
    assert (isolation, read_only) == ("read committed", "on")
    _assert_counts(client.get(REPORT_PATH, headers=headers), (1, 0, 1))


def test_r7_report_preserves_every_ticket_row_for_success_and_denials(
    auth_context, valid_ticket_payload,
):
    client, engine = auth_context
    operations = _session_headers(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    support = _session_headers(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    created = client.post("/tickets", headers=support, json=valid_ticket_payload)
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    other = client.post(
        "/tickets", headers=support, json={**valid_ticket_payload, "client_id": 10002},
    )
    assert other.status_code == 201
    closed = client.post(f"/tickets/{other.json()['id']}/close", headers=support)
    assert closed.status_code == 200
    now = datetime.now(UTC)
    with engine.begin() as connection:
        _backdate_ticket(connection, ticket_id, now)

    before = ticket_rows(engine)
    assert len(before) == 2
    pending = next(ticket for ticket in before if ticket.id == ticket_id)
    assert pending.status == "abierto"
    assert pending.level == 1
    assert pending.first_response_at is None
    assert pending.first_response_due_at < now
    assert pending.resolution_due_at < now
    assert pending.first_response_breach_marked is False
    assert pending.resolution_breach_marked is False

    reads = []

    def record_ticket_reads(connection, cursor, statement, parameters, context, executemany):
        if _reads_tickets(connection, engine, statement):
            reads.append(statement)

    for status, headers, params in (
        (200, operations, {}),
        (401, {}, {"client_id": "10001"}),
        (403, support, {"client_id": "10001"}),
        (422, operations, {"client_id": "10001"}),
    ):
        before = ticket_rows(engine)
        reads.clear()
        event.listen(Engine, "after_cursor_execute", record_ticket_reads)
        try:
            response = client.get(REPORT_PATH, headers=headers, params=params)
        finally:
            event.remove(Engine, "after_cursor_execute", record_ticket_reads)

        assert response.status_code == status
        assert ticket_rows(engine) == before, f"HTTP {status} changed persisted ticket rows"
        if status == 200:
            _assert_counts(response, (1, 0, 0))
        else:
            assert not reads, f"HTTP {status} read ticket rows"


def test_r4_report_tracks_confirmed_ticket_lifecycle(auth_context, valid_ticket_payload):
    client, engine = auth_context
    operations = _session_headers(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    with engine.begin() as connection:
        connection.execute(
            update(Identity).where(Identity.username == "soporte-demo").values(support_level=2)
        )
    support = _session_headers(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")

    _assert_counts(client.get(REPORT_PATH, headers=operations), (0, 0, 0))
    created = client.post("/tickets", headers=support, json=valid_ticket_payload)
    assert created.status_code == 201
    path = f"/tickets/{created.json()['id']}"
    _assert_counts(client.get(REPORT_PATH, headers=operations), (1, 0, 0))

    reply = client.post(
        f"{path}/first-response", headers=support, json={"text": "Respuesta sintética."},
    )
    assert reply.status_code == 201
    _assert_counts(client.get(REPORT_PATH, headers=operations), (1, 0, 0))

    escalated = client.post(f"{path}/escalate", headers=support, json={"target_level": 2})
    assert escalated.status_code == 200
    _assert_counts(client.get(REPORT_PATH, headers=operations), (0, 1, 0))

    second = client.post(
        "/tickets", headers=support, json={**valid_ticket_payload, "client_id": 10002},
    )
    assert second.status_code == 201
    _assert_counts(client.get(REPORT_PATH, headers=operations), (1, 1, 0))
    second_id = second.json()["id"]
    now = datetime.now(UTC)
    with engine.begin() as connection:
        _backdate_ticket(connection, second_id, now)
    pending = next(ticket for ticket in ticket_rows(engine) if ticket.id == second_id)
    assert pending.resolution_due_at < now
    assert pending.resolution_breach_marked is False

    worker = subprocess.run(
        [sys.executable, "-m", "app.sla_worker", "--once"],
        capture_output=True, text=True, check=False, timeout=30,
    )
    assert worker.returncode == 0, worker.stderr
    _assert_counts(client.get(REPORT_PATH, headers=operations), (0, 2, 0))

    closed = client.post(f"{path}/close", headers=support)
    assert closed.status_code == 200
    _assert_counts(client.get(REPORT_PATH, headers=operations), (0, 1, 0))
