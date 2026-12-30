from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import NullPool

from app.sla import evaluate_sla

PREVIOUS = "0005_ticket_sla_deadlines"
REVISION = "0006_ticket_sla_breaches"
MARKS = {"first_response_breach_marked": False, "resolution_breach_marked": False}
CREATED = datetime(2026, 1, 1, tzinfo=UTC)
FIRST = CREATED + timedelta(minutes=15)
RESOLUTION = CREATED + timedelta(hours=4)
TICK = timedelta(microseconds=1)


def _catalog(conn):
    conn.exec_driver_sql("INSERT INTO clients (id) VALUES (10001)")
    conn.exec_driver_sql("INSERT INTO categories (id, name) VALUES (1, 'Accesos')")


def _ticket(conn, status="abierto", reply=None, closed=None, *, created=CREATED):
    return conn.execute(text("""
        INSERT INTO tickets (client_id, category_id, priority, description, created_at,
            status, receipt_acknowledged, first_response_text, first_response_at, closed_at)
        VALUES (10001, 1, 'Urgente', 'Caso sintético', :created, :status, true,
                :message, :reply, :closed)
        RETURNING *
    """), {
        "created": created,
        "status": status,
        "message": "Respuesta" if reply is not None else None,
        "reply": reply,
        "closed": closed,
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


@pytest.mark.parametrize("cutoff", [
    CREATED, FIRST - TICK, FIRST, FIRST + TICK,
    RESOLUTION - TICK, RESOLUTION, RESOLUTION + TICK,
])
def test_r1_r2_r3_r4_detection_matches_evaluation_without_writing(isolated_engine, cutoff):
    from app.sla_breaches import detect_breaches

    with isolated_engine.begin() as conn:
        _catalog(conn)
        for status in ("abierto", "cerrado"):
            for closed in (None, CREATED):
                _ticket(conn, status, closed=closed)
        if cutoff >= FIRST:
            _ticket(conn, reply=FIRST)
        if cutoff >= FIRST + TICK:
            _ticket(conn, reply=FIRST + TICK)
        if cutoff >= RESOLUTION:
            _ticket(conn, "cerrado", FIRST, RESOLUTION)
        if cutoff > RESOLUTION:
            _ticket(conn, "cerrado", FIRST, RESOLUTION + TICK)
            _ticket(conn, "cerrado", FIRST + TICK, RESOLUTION + TICK)
            for first, resolution in [(True, False), (False, True), (True, True)]:
                ticket = _ticket(conn)
                conn.execute(text("""
                    UPDATE tickets SET first_response_breach_marked = :first,
                        resolution_breach_marked = :resolution WHERE id = :id
                """), {"first": first, "resolution": resolution, "id": ticket["id"]})

        before = _rows(conn)
        expected = []
        for row in before:
            sla = evaluate_sla(
                first_response_due_at=row["first_response_due_at"],
                resolution_due_at=row["resolution_due_at"],
                first_response_at=row["first_response_at"], closed_at=row["closed_at"],
                is_closed=row["status"] == "cerrado", evaluated_at=cutoff,
            )
            first = sla.first_response == "incumplido" and not row["first_response_breach_marked"]
            resolution = sla.resolution == "incumplido" and not row["resolution_breach_marked"]
            if first or resolution:
                expected.append((row["id"], first, resolution))

        result = detect_breaches(conn, cutoff=cutoff)
        assert result.cutoff == cutoff
        assert sorted(result.candidates) == expected
        assert _rows(conn) == before


def test_r1_database_cutoff_even_without_candidates(isolated_engine):
    from app.sla_breaches import detect_breaches

    with isolated_engine.begin() as conn:
        clock = text("SELECT clock_timestamp()")
        start = conn.scalar(clock)
        result = detect_breaches(conn)
        assert start <= result.cutoff <= conn.scalar(clock)
        assert not result.candidates


def test_r1_detects_expired_candidates_with_database_cutoff(isolated_engine):
    from app.sla_breaches import detect_breaches

    with isolated_engine.begin() as conn:
        _catalog(conn)
        clock = text("SELECT clock_timestamp()")
        created = conn.scalar(clock) - timedelta(days=1)
        unanswered = _ticket(conn, created=created)
        answered_on_time = _ticket(conn, reply=created, created=created)

        start = conn.scalar(clock)
        result = detect_breaches(conn)
        end = conn.scalar(clock)

        assert start <= result.cutoff <= end
        assert len(result.candidates) == 2
        assert set(result.candidates) == {
            (unanswered["id"], True, True),
            (answered_on_time["id"], False, True),
        }
