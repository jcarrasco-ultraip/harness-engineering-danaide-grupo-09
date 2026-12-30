from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import psycopg
import pytest
from auth_helpers import login_as, ticket_rows
from sqlalchemy import create_engine, event, func, literal, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from app import sla_breaches, tickets
from app.models import Category, Identity, Ticket
from app.sla_breaches import Candidate, apply_breaches, detect_breaches

FIRST_MARK = "first_response_breach_marked"
RESOLUTION_MARK = "resolution_breach_marked"
ANSWER = "Revisamos tu caso."
FIRST_DEADLINE = timedelta(minutes=15)
RESOLUTION_DEADLINE = timedelta(hours=4)


def _only_ticket(engine):
    (row,) = ticket_rows(engine)
    return dict(row._mapping)


def _freeze_database_clock(monkeypatch, module, instant):
    functions = Mock(wraps=module.func)
    functions.clock_timestamp.return_value = literal(instant)
    monkeypatch.setattr(module, "func", functions)
    return functions.clock_timestamp


def _create_ticket(engine, *, age=timedelta(hours=5), level=1, assigned=True,
                   response_after=None, close_after=None, status="abierto"):
    with engine.begin() as connection:
        now = connection.scalar(select(func.clock_timestamp()))
        created_at = now - age
        category = connection.scalar(select(Category.id).where(Category.name == "Accesos"))
        agent = connection.scalar(select(Identity.id).where(Identity.username == "soporte-demo"))
        connection.execute(Ticket.__table__.insert().values(
            client_id=10001,
            category_id=category,
            priority="Urgente",
            description="Caso sintético",
            receipt_acknowledged=True,
            created_at=created_at,
            level=level,
            assignee_id=agent if assigned else None,
            first_response_text=ANSWER if response_after is not None else None,
            first_response_at=created_at + response_after if response_after is not None else None,
            closed_at=created_at + close_after if close_after is not None else None,
            status=status,
        ))
    return _only_ticket(engine)


@pytest.mark.parametrize(
    ("ticket_fields", "first", "resolution", "escalated"),
    [
        ({"age": timedelta(minutes=16)}, True, False, False),
        ({"age": timedelta(minutes=16), "assigned": False}, True, False, False),
        ({"response_after": FIRST_DEADLINE}, False, True, True),
        ({"response_after": timedelta(minutes=16), "assigned": False}, True, True, True),
        ({"level": 2}, True, True, True),
        ({"level": 3}, True, True, False),
        ({"status": "cerrado", "close_after": timedelta(hours=4, minutes=1)}, True, True, False),
        ({"status": "cerrado", "age": timedelta(minutes=2), "close_after": timedelta(minutes=1)},
         True, False, False),
        ({"status": "cerrado", "response_after": FIRST_DEADLINE, "close_after": RESOLUTION_DEADLINE},
         False, False, False),
        ({"age": timedelta(minutes=1)}, False, False, False),
    ],
    ids=[
        "first-only-assigned", "first-only-unassigned", "resolution-only", "both-tardy-response",
        "level-two", "level-three", "late-close", "early-close-without-response",
        "events-exactly-at-deadline", "both-pending",
    ],
)
def test_r2_r3_r4_r5_r6_applies_only_eligible_changes(seeded_auth_engine, ticket_fields, first, resolution, escalated):
    engine = seeded_auth_engine
    before = _create_ticket(engine, **ticket_fields)
    assert apply_breaches(engine, before["id"]) is (first or resolution)
    expected = {**before, FIRST_MARK: first, RESOLUTION_MARK: resolution}
    if escalated:
        expected.update(level=before["level"] + 1, assignee_id=None)
    assert _only_ticket(engine) == expected
    assert apply_breaches(engine, before["id"]) is False
    assert _only_ticket(engine) == expected


def test_r4_r5_r10_marks_in_separate_cycles_and_escalates_from_manual_level(auth_context, monkeypatch):
    client, engine = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    before = _create_ticket(engine)
    ticket_id = before["id"]
    due_at = before["resolution_due_at"]
    clock = _freeze_database_clock(monkeypatch, sla_breaches, due_at)
    with engine.connect() as observer:
        first_cycle = detect_breaches(observer, cutoff=due_at)
        assert first_cycle.candidates == [Candidate(ticket_id, True, False)]
        assert apply_breaches(engine, first_cycle.candidates[0].ticket_id)
        assert dict(observer.execute(select(Ticket.__table__)).mappings().one()) == {
            **before, FIRST_MARK: True,
        }

    response = client.post(f"/tickets/{ticket_id}/escalate",
                           headers={"Authorization": f"Bearer {token}"}, json={"target_level": 2})
    assert response.status_code == 200
    overdue_at = due_at + timedelta(seconds=1)
    clock.return_value = literal(overdue_at)
    with engine.connect() as observer:
        second_cycle = detect_breaches(observer, cutoff=overdue_at)
        assert second_cycle.candidates == [Candidate(ticket_id, False, True)]
        assert apply_breaches(engine, second_cycle.candidates[0].ticket_id)
        assert dict(observer.execute(select(Ticket.__table__)).mappings().one()) == {
            **before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 3, "assignee_id": None,
        }


def test_r10_commits_detected_marks_and_escalation_in_one_cycle(seeded_auth_engine):
    engine = seeded_auth_engine
    before = _create_ticket(engine)
    with engine.connect() as observer:
        (candidate,) = detect_breaches(observer).candidates
        assert candidate == Candidate(before["id"], True, True)
        assert apply_breaches(engine, candidate.ticket_id)
        assert dict(observer.execute(select(Ticket.__table__)).mappings().one()) == {
            **before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None,
        }


def test_r7_rolls_back_if_confirmation_fails_and_retries_the_same_id(seeded_auth_engine):
    engine = seeded_auth_engine
    before = _create_ticket(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE FUNCTION reject_sla_update() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Synthetic commit failure' USING ERRCODE = '40001';
            END;
            $$
        """)
        connection.exec_driver_sql("""
            CREATE CONSTRAINT TRIGGER reject_sla_update
            AFTER UPDATE ON tickets DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION reject_sla_update()
        """)
    try:
        with engine.connect() as connection:
            (candidate,) = detect_breaches(connection).candidates
        with pytest.raises(DBAPIError) as failure:
            apply_breaches(engine, candidate.ticket_id)
        assert failure.value.orig.sqlstate == "40001"
        assert _only_ticket(engine) == before
    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql("DROP TRIGGER reject_sla_update ON tickets")
            connection.exec_driver_sql("DROP FUNCTION reject_sla_update()")
    assert apply_breaches(engine, candidate.ticket_id)
    assert _only_ticket(engine) == {**before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None}


def test_r7_retries_the_same_id_after_losing_confirmation(seeded_auth_engine, monkeypatch):
    engine = seeded_auth_engine
    before = _create_ticket(engine)
    with engine.connect() as connection:
        (candidate,) = detect_breaches(connection).candidates
    commit = engine.dialect.do_commit

    def lose_confirmation(dbapi_connection):
        commit(dbapi_connection)
        dbapi_connection.driver_connection.close()
        raise psycopg.OperationalError("Synthetic loss of commit acknowledgement")

    with monkeypatch.context() as patch:
        patch.setattr(engine.dialect, "do_commit", lose_confirmation)
        with pytest.raises(DBAPIError) as failure:
            apply_breaches(engine, candidate.ticket_id)
        assert failure.value.connection_invalidated
    expected = {**before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None}
    assert _only_ticket(engine) == expected

    restarted = create_engine(engine.url, poolclass=NullPool)
    try:
        assert apply_breaches(restarted, candidate.ticket_id) is False
        assert _only_ticket(restarted) == expected
    finally:
        restarted.dispose()


def _wait_for_blocked_backend(observer, blocker, worker):
    statement = text("""
        SELECT pid FROM pg_stat_activity
        WHERE datname = current_database() AND :blocker = ANY(pg_blocking_pids(pid))
    """)
    deadline = monotonic() + 4
    while monotonic() < deadline:
        pid = observer.scalar(statement, {"blocker": blocker})
        if pid is not None:
            return pid
        if worker.done():
            pytest.fail(f"Operation finished before waiting for backend {blocker}: {worker.result()!r}")
        sleep(0.01)
    pytest.fail(f"No PostgreSQL backend was observed waiting for backend {blocker}")


def test_r7_r10_reevaluates_both_sla_after_obtaining_the_lock(seeded_auth_engine, monkeypatch):
    engine = seeded_auth_engine
    before = _create_ticket(engine)
    ticket_id = before["id"]
    due_at = before["resolution_due_at"]
    clock = _freeze_database_clock(monkeypatch, sla_breaches, due_at)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with engine.begin() as holder, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            holder.execute(select(Ticket.id).where(Ticket.id == ticket_id).with_for_update())
            (candidate,) = detect_breaches(observer, cutoff=due_at).candidates
            assert candidate == Candidate(ticket_id, True, False)
            worker = executor.submit(apply_breaches, engine, candidate.ticket_id)
            _wait_for_blocked_backend(observer, holder.scalar(select(func.pg_backend_pid())), worker)
            clock.return_value = literal(due_at + timedelta(seconds=1))
        assert worker.result(timeout=5) is True
    assert _only_ticket(engine) == {**before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None}


def test_r7_two_verifiers_that_detected_the_same_candidate_escalate_once(seeded_auth_engine):
    engine = seeded_auth_engine
    before = _create_ticket(engine, response_after=FIRST_DEADLINE)
    ticket_id = before["id"]
    with engine.connect() as first_detection, engine.connect() as second_detection:
        (first,) = detect_breaches(first_detection).candidates
        (second,) = detect_breaches(second_detection).candidates
        assert first == second == Candidate(ticket_id, False, True)

    first_worker = create_engine(engine.url, poolclass=NullPool)
    ready_to_commit = Event()
    release_commit = Event()
    backend = []

    @event.listens_for(first_worker, "commit")
    def hold_first_verifier(connection):
        backend.append(connection.connection.driver_connection.info.backend_pid)
        ready_to_commit.set()
        assert release_commit.wait(10)

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first_result = executor.submit(apply_breaches, first_worker, first.ticket_id)
            try:
                assert ready_to_commit.wait(5)
                second_result = executor.submit(apply_breaches, engine, second.ticket_id)
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
                    _wait_for_blocked_backend(observer, backend[0], second_result)
                    assert dict(observer.execute(select(Ticket.__table__)).mappings().one()) == before
            finally:
                release_commit.set()
            assert first_result.result(timeout=5) is True
            assert second_result.result(timeout=5) is False
    finally:
        first_worker.dispose()

    expected = {**before, RESOLUTION_MARK: True, "level": 2, "assignee_id": None}
    restarted = create_engine(engine.url, poolclass=NullPool)
    try:
        assert apply_breaches(restarted, ticket_id) is False
        assert _only_ticket(restarted) == expected
    finally:
        restarted.dispose()


@pytest.mark.parametrize(
    ("action", "auto_first", "agent_level", "status", "response_on_time"),
    [
        ("first-response", False, 1, 201, False),
        ("close", False, 1, 200, False),
        ("escalate", False, 1, 200, False),
        ("first-response", True, 1, 403, False),
        ("close", True, 1, 403, False),
        ("escalate", True, 1, 403, False),
        ("escalate", True, 2, 409, False),
        pytest.param("first-response", False, 1, 201, True, id="timely-first-response"),
    ],
)
def test_r8_serializes_verification_and_support(
    auth_context, monkeypatch, action, auto_first, agent_level, status, response_on_time,
):
    client, engine = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    before = _create_ticket(engine)
    ticket_id = before["id"]
    with engine.begin() as connection:
        connection.execute(
            update(Identity).where(Identity.username == "soporte-demo").values(support_level=agent_level)
        )
    cutoff = None
    if response_on_time:
        response_due_at = before["first_response_due_at"]
        cutoff = response_due_at + timedelta(seconds=1)
        _freeze_database_clock(monkeypatch, tickets, response_due_at)
        _freeze_database_clock(monkeypatch, sla_breaches, cutoff)
    with engine.connect() as connection:
        (candidate,) = detect_breaches(connection, cutoff=cutoff).candidates
    assert candidate == Candidate(ticket_id, True, not response_on_time)

    def support():
        body = {"first-response": {"text": ANSWER}, "close": None, "escalate": {"target_level": 2}}
        return client.post(f"/tickets/{ticket_id}/{action}",
                           headers={"Authorization": f"Bearer {token}"}, json=body[action])

    def verify():
        return apply_breaches(engine, candidate.ticket_id)

    monkeypatch.setenv("PGOPTIONS", "-c statement_timeout=12s")
    ordered = (verify, support) if auto_first else (support, verify)
    with ThreadPoolExecutor(max_workers=2) as executor:
        with engine.begin() as holder, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            holder.execute(select(Ticket.id).where(Ticket.id == ticket_id).with_for_update())
            blocker = holder.scalar(select(func.pg_backend_pid()))
            futures = []
            for operation in ordered:
                future = executor.submit(operation)
                futures.append(future)
                blocker = _wait_for_blocked_backend(observer, blocker, future)
        first, second = (future.result(timeout=5) for future in futures)

    applied, response = (first, second) if auto_first else (second, first)
    assert applied is (not response_on_time)
    assert response.status_code == status
    expected = {**before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None}
    if response_on_time:
        assert datetime.fromisoformat(response.json()["registered_at"]) == response_due_at
        expected = {**before, "first_response_text": ANSWER, "first_response_at": response_due_at}
    elif status == 403:
        assert response.json() == {"detail": {"code": "forbidden"}}
    elif status == 409:
        assert response.json() == {"detail": {"code": "invalid_level_transition"}}
    elif action == "first-response":
        expected.update(
            first_response_text=ANSWER,
            first_response_at=datetime.fromisoformat(response.json()["registered_at"]),
        )
    elif action == "close":
        expected.update(status="cerrado", closed_at=datetime.fromisoformat(response.json()["closed_at"]),
                        level=before["level"], assignee_id=before["assignee_id"])
    else:
        expected["level"] = 3
    assert _only_ticket(engine) == expected
