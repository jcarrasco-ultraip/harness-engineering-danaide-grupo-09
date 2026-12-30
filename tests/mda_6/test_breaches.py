from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import NullPool

from app.sla import evaluate_sla
from app.sla_breaches import detect_breaches

PREVIOUS = "0005_ticket_sla_deadlines"
REVISION = "0006_ticket_sla_breaches"
MARKS = {"first_response_breach_marked": False, "resolution_breach_marked": False}
CREATED = datetime(2026, 1, 1, tzinfo=UTC)
FIRST = CREATED + timedelta(minutes=15)
RESOLUTION = CREATED + timedelta(hours=4)
TICK = timedelta(microseconds=1)


def _catalog(conn):
    conn.exec_driver_sql("INSERT INTO clients (id) VALUES (10001)")
    conn.exec_driver_sql("INSERT INTO categories (name) VALUES ('Accesos')")


def _ticket(conn, status="abierto", reply=None, closed=None, *, created=CREATED, assignee_id=None):
    return conn.execute(text("""
        INSERT INTO tickets (client_id, category_id, priority, description, created_at,
            status, receipt_acknowledged, first_response_text, first_response_at, closed_at, assignee_id)
        VALUES (10001, (SELECT id FROM categories WHERE name = 'Accesos'),
                'Urgente', 'Caso sintético', :created, :status, true, :message, :reply, :closed, :assignee)
        RETURNING *
    """), {
        "created": created,
        "status": status,
        "message": "Respuesta" if reply is not None else None,
        "reply": reply,
        "closed": closed,
        "assignee": assignee_id,
    }).mappings().one()


def _rows(conn):
    return conn.exec_driver_sql("SELECT * FROM tickets ORDER BY id").mappings().all()


def test_r2_migration_preserves_existing_tickets(fresh_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", fresh_database_url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    command.upgrade(config, PREVIOUS)
    engine = create_engine(fresh_database_url, poolclass=NullPool)
    with engine.begin() as conn:
        _catalog(conn)
        original = [_ticket(conn), _ticket(conn, "cerrado", FIRST, RESOLUTION + TICK)]

    command.upgrade(config, REVISION)
    with engine.begin() as conn:
        assert _rows(conn) == [{**row, **MARKS} for row in original]
        conn.exec_driver_sql("UPDATE tickets SET resolution_breach_marked = true")
    command.downgrade(config, PREVIOUS)
    with engine.connect() as conn:
        assert _rows(conn) == original
    command.upgrade(config, REVISION)
    with engine.connect() as conn:
        assert _rows(conn) == [{**row, **MARKS} for row in original]


def test_r2_empty_database_and_new_ticket(fresh_migrated_engine):
    with fresh_migrated_engine.begin() as conn:
        _catalog(conn)
        row = _ticket(conn)
        columns = {col["name"]: col for col in inspect(conn).get_columns("tickets")}
        for name in MARKS:
            assert row[name] is False
            assert columns[name]["nullable"] is False


def test_r2_offline_migration(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://synthetic.invalid/mesa_ayuda_test")
    output = StringIO()
    command.upgrade(Config("alembic.ini", output_buffer=output), f"{PREVIOUS}:{REVISION}", sql=True)
    for name in MARKS:
        assert f"ADD COLUMN {name} BOOLEAN DEFAULT false NOT NULL" in output.getvalue()


def _assert_matches_mda4(conn, cutoff):
    before = _rows(conn)
    expected = []
    for row in before:
        sla = evaluate_sla(
            first_response_due_at=row["first_response_due_at"],
            resolution_due_at=row["resolution_due_at"],
            first_response_at=row["first_response_at"],
            closed_at=row["closed_at"],
            is_closed=row["status"] == "cerrado",
            evaluated_at=cutoff,
        )
        first = sla.first_response == "incumplido"
        resolution = sla.resolution == "incumplido"
        if first or resolution:
            expected.append((row["id"], first, resolution))

    result = detect_breaches(conn, cutoff=cutoff)
    assert result.cutoff == cutoff
    assert sorted(result.candidates) == expected
    assert _rows(conn) == before


def test_r1_r3_unanswered_tickets_at_both_deadlines(db_connection, subtests):
    _catalog(db_connection)
    # Align one ticket's first response with the other ticket's resolution.
    _ticket(db_connection, created=CREATED + (RESOLUTION - FIRST))
    _ticket(db_connection)
    _ticket(db_connection, "cerrado")  # Without closed_at, resolution still depends on the cutoff.
    for offset in (-TICK, timedelta(), TICK):
        with subtests.test(offset=offset):
            _assert_matches_mda4(db_connection, RESOLUTION + offset)


def test_r2_r3_either_closure_signal_without_reply_before_deadlines(db_connection):
    _catalog(db_connection)
    for status in ("abierto", "cerrado"):
        for closed in (None, CREATED):
            _ticket(db_connection, status, closed=closed)

    _assert_matches_mda4(db_connection, FIRST - TICK)


def test_r2_r3_events_at_or_after_deadlines_before_detection(db_connection):
    _catalog(db_connection)
    _ticket(db_connection, reply=FIRST)
    _ticket(db_connection, reply=FIRST + TICK)
    _ticket(db_connection, "cerrado", FIRST + TICK, RESOLUTION)
    _ticket(db_connection, "cerrado", FIRST, RESOLUTION)
    _ticket(db_connection, "cerrado", FIRST, RESOLUTION + TICK)
    _ticket(db_connection, "cerrado", FIRST + TICK, RESOLUTION + TICK)

    _assert_matches_mda4(db_connection, RESOLUTION + TICK)


def test_r2_only_unmarked_breaches_remain_candidates(db_connection):
    _catalog(db_connection)
    first_marked = _ticket(db_connection)
    resolution_marked = _ticket(db_connection)
    both_marked = _ticket(db_connection)
    db_connection.execute(text("""
        UPDATE tickets SET first_response_breach_marked = :first,
                           resolution_breach_marked = :resolution WHERE id = :id
    """), [
        {"id": first_marked["id"], "first": True, "resolution": False},
        {"id": resolution_marked["id"], "first": False, "resolution": True},
        {"id": both_marked["id"], "first": True, "resolution": True},
    ])
    before = _rows(db_connection)

    result = detect_breaches(db_connection, cutoff=RESOLUTION + TICK)

    assert sorted(result.candidates) == [
        (first_marked["id"], False, True),
        (resolution_marked["id"], True, False),
    ]
    assert _rows(db_connection) == before


def test_r1_database_cutoff_even_without_candidates(db_connection):
    clock = text("SELECT clock_timestamp()")
    start = db_connection.scalar(clock)
    result = detect_breaches(db_connection)
    assert start <= result.cutoff <= db_connection.scalar(clock)
    assert not result.candidates


@pytest.mark.usefixtures("seeded_auth_engine")
def test_r1_r4_database_cutoff_preserves_level_and_assignment(db_connection):
    clock = text("SELECT clock_timestamp()")
    now = db_connection.scalar(clock)
    agent = db_connection.exec_driver_sql(
        "SELECT id FROM identities WHERE username = 'soporte-demo'"
    ).scalar_one()
    yesterday = now - timedelta(days=1)
    expired = _ticket(db_connection, created=yesterday)
    answered = _ticket(db_connection, created=yesterday, reply=yesterday)
    assigned = _ticket(db_connection, created=now - timedelta(hours=1), assignee_id=agent)
    before = _rows(db_connection)

    start = db_connection.scalar(clock)
    result = detect_breaches(db_connection)

    assert start <= result.cutoff <= db_connection.scalar(clock)
    assert sorted(result.candidates) == [
        (expired["id"], True, True),
        (answered["id"], False, True),
        (assigned["id"], True, False),
    ]
    assert _rows(db_connection) == before
