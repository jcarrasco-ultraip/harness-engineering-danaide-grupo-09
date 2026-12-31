from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import psycopg
import pytest
from auth_helpers import ticket_rows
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
        category = select(Category.id).where(Category.name == "Accesos").scalar_subquery()
        agent = select(Identity.id).where(Identity.username == "soporte-demo").scalar_subquery()
        statement = Ticket.__table__.insert().values(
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
        ).returning(Ticket.__table__)
        return dict(connection.execute(statement).mappings().one())


def _tickets_by_id(engine):
    return {row.id: row._mapping for row in ticket_rows(engine)}


def _assert_application(engine, before, **changes):
    ticket_id = before["id"]
    expected = _tickets_by_id(engine)
    expected[ticket_id] = {**before, **changes}

    assert apply_breaches(engine, ticket_id) is bool(changes)
    assert _tickets_by_id(engine) == expected
    if changes:
        assert apply_breaches(engine, ticket_id) is False
        assert _tickets_by_id(engine) == expected


def test_r3_pending_or_met_deadlines_leave_tickets_unchanged(seeded_auth_engine, subtests):
    engine = seeded_auth_engine
    with subtests.test(sla="pending"):
        _assert_application(engine, _create_ticket(engine, age=timedelta(minutes=1)))
    with subtests.test(sla="met-at-deadlines"):
        before = _create_ticket(
            engine, status="cerrado", response_after=FIRST_DEADLINE, close_after=RESOLUTION_DEADLINE,
        )
        _assert_application(engine, before)


def test_r2_r4_first_breach_alone_preserves_assignment(seeded_auth_engine, subtests):
    engine = seeded_auth_engine
    for assigned in (True, False):
        with subtests.test(assigned=assigned):
            before = _create_ticket(engine, age=timedelta(minutes=16), assigned=assigned)
            _assert_application(engine, before, first_response_breach_marked=True)


def test_r2_r3_early_close_without_reply_marks_only_first_response(seeded_auth_engine):
    engine = seeded_auth_engine
    before = _create_ticket(
        engine, status="cerrado", age=timedelta(minutes=2), close_after=timedelta(minutes=1),
    )
    _assert_application(engine, before, first_response_breach_marked=True)


def test_r3_r5_reply_at_deadline_leaves_only_resolution_to_escalate(seeded_auth_engine):
    engine = seeded_auth_engine
    before = _create_ticket(engine, response_after=FIRST_DEADLINE)
    _assert_application(engine, before, resolution_breach_marked=True, level=2, assignee_id=None)


def test_r2_r5_both_breaches_escalate_one_level(seeded_auth_engine, subtests):
    engine = seeded_auth_engine
    for level, fields in (
        (1, {"response_after": timedelta(minutes=16), "assigned": False}),
        (2, {}),
    ):
        with subtests.test(level=level):
            before = _create_ticket(engine, level=level, **fields)
            _assert_application(
                engine, before, first_response_breach_marked=True, resolution_breach_marked=True,
                level=level + 1, assignee_id=None,
            )


def test_r6_closed_or_top_level_tickets_keep_level_and_assignee(seeded_auth_engine, subtests):
    engine = seeded_auth_engine
    late_close = RESOLUTION_DEADLINE + timedelta(microseconds=1)
    for case, fields in (
        ("level-three", {"level": 3}),
        ("late-close", {"status": "cerrado", "close_after": late_close}),
        ("closure-date-only", {"close_after": late_close}),
    ):
        with subtests.test(case=case):
            before = _create_ticket(engine, **fields)
            _assert_application(engine, before, first_response_breach_marked=True, resolution_breach_marked=True)


def test_r4_r5_r10_marks_in_separate_cycles_and_escalates_from_manual_level(
    auth_context, support_headers, monkeypatch,
):
    client, engine = auth_context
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

    response = client.post(
        f"/tickets/{ticket_id}/escalate", headers=support_headers, json={"target_level": 2},
    )
    assert response.status_code == 200
    assert response.json() == {"level": 2, "assignee_id": None}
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
    assert _only_ticket(engine) == expected
    restarted = create_engine(engine.url, poolclass=NullPool)
    try:
        assert apply_breaches(restarted, ticket_id) is False
        assert _only_ticket(restarted) == expected
    finally:
        restarted.dispose()


def _queue_operations(engine, ticket_id, first, second):
    with ThreadPoolExecutor(max_workers=2) as executor:
        with engine.begin() as holder, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            holder.execute(select(Ticket.id).where(Ticket.id == ticket_id).with_for_update())
            blocker = holder.scalar(select(func.pg_backend_pid()))
            first_result = executor.submit(first)
            first_pid = _wait_for_blocked_backend(observer, blocker, first_result)
            second_result = executor.submit(second)
            _wait_for_blocked_backend(observer, first_pid, second_result)
        return first_result.result(timeout=5), second_result.result(timeout=5)


@pytest.fixture
def support_race(auth_context, support_headers, monkeypatch):
    client, engine = auth_context
    monkeypatch.setenv("PGOPTIONS", "-c statement_timeout=12s")
    before = _create_ticket(engine)
    ticket_id = before["id"]

    def run(action, *, auto_first=False, cutoff=None):
        with engine.connect() as connection:
            detection = detect_breaches(connection, cutoff=cutoff)
        (candidate,) = detection.candidates
        assert candidate == Candidate(ticket_id, True, detection.cutoff > before["resolution_due_at"])

        def support():
            body = {"first-response": {"text": ANSWER}, "close": None, "escalate": {"target_level": 2}}
            return client.post(f"/tickets/{ticket_id}/{action}", headers=support_headers, json=body[action])

        def verify():
            return apply_breaches(engine, candidate.ticket_id)

        if auto_first:
            applied, response = _queue_operations(engine, ticket_id, verify, support)
        else:
            response, applied = _queue_operations(engine, ticket_id, support, verify)
        return applied, response

    return engine, before, run


@pytest.mark.parametrize("action", ["first-response", "close", "escalate"])
def test_r8_automatic_escalation_revokes_level_one_access(support_race, action):
    engine, before, run = support_race
    applied, response = run(action, auto_first=True)

    assert applied is True
    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "forbidden"}}
    assert _only_ticket(engine) == {
        **before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None,
    }


def test_r8_authorized_agent_cannot_escalate_to_level_already_reached(support_race):
    engine, before, run = support_race
    with engine.begin() as connection:
        connection.execute(update(Identity).where(Identity.username == "soporte-demo").values(support_level=2))
    applied, response = run("escalate", auto_first=True)

    assert applied is True
    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "invalid_level_transition"}}
    assert _only_ticket(engine) == {
        **before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None,
    }


def test_r8_verifier_preserves_late_response_registered_first(support_race, support_id):
    engine, before, run = support_race
    applied, response = run("first-response")

    assert applied is True
    assert response.status_code == 201
    registered_at = datetime.fromisoformat(response.json()["registered_at"])
    assert registered_at > before["first_response_due_at"]
    assert _only_ticket(engine) == {
        **before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None,
        "first_response_text": ANSWER, "first_response_at": registered_at,
        "first_response_author_id": support_id,
    }


def test_r8_verifier_discards_candidate_after_timely_response(support_race, monkeypatch, support_id):
    engine, before, run = support_race
    due_at = before["first_response_due_at"]
    cutoff = due_at + timedelta(seconds=1)
    _freeze_database_clock(monkeypatch, tickets, due_at)
    _freeze_database_clock(monkeypatch, sla_breaches, cutoff)
    applied, response = run("first-response", cutoff=cutoff)

    assert applied is False
    assert response.status_code == 201
    assert datetime.fromisoformat(response.json()["registered_at"]) == due_at
    assert _only_ticket(engine) == {
        **before, "first_response_text": ANSWER, "first_response_at": due_at,
        "first_response_author_id": support_id,
    }


def test_r8_verifier_marks_without_escalating_after_close(support_race):
    engine, before, run = support_race
    applied, response = run("close")

    assert applied is True
    assert response.status_code == 200
    closed_at = datetime.fromisoformat(response.json()["closed_at"])
    assert closed_at > before["resolution_due_at"]
    assert _only_ticket(engine) == {
        **before, FIRST_MARK: True, RESOLUTION_MARK: True, "status": "cerrado", "closed_at": closed_at,
    }


def test_r8_verifier_escalates_from_level_reached_manually(support_race):
    engine, before, run = support_race
    applied, response = run("escalate")

    assert applied is True
    assert response.status_code == 200
    assert response.json() == {"level": 2, "assignee_id": None}
    assert _only_ticket(engine) == {
        **before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 3, "assignee_id": None,
    }
