import asyncio
import json
import logging
import subprocess
import sys
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic

import pytest
from auth_helpers import insert_tickets, ticket_rows
from sqlalchemy import func, select, text

from app.models import Identity, Ticket
from app.sla_breaches import Candidate, Detection, detect_breaches
from app.sla_worker import AttemptFailed, SLAWorker, WorkerProcess


class Clock:
    origin = datetime(2026, 1, 1, tzinfo=UTC)

    def __init__(self):
        self.seconds = 0
        self.applied = []

    def monotonic(self):
        return self.seconds

    def now(self):
        return self.origin + timedelta(seconds=self.seconds)

    async def sleep(self, seconds):
        self.seconds += seconds
        await asyncio.sleep(0)

    async def apply(self, ticket_id):
        self.applied.append(ticket_id)

    def worker(self, detect, apply=None):
        return SLAWorker(detect, apply or self.apply, monotonic=self.monotonic, utcnow=self.now, sleep=self.sleep)


@pytest.mark.parametrize(
    ("failed_attempts", "read_seconds", "received_at"),
    [(0, 4, 31), (1, 10, 47), (2, 10, 57)],
    ids=["normal", "one-timeout", "two-timeouts"],
)
def test_r1_receives_each_breach_within_60_seconds(failed_attempts, read_seconds, received_at, caplog):
    caplog.set_level(logging.INFO, logger="app.sla_worker")
    clock = Clock()
    breaches = {(12, "first_response"): 0.001, (12, "resolution"): 1, (47, "resolution"): 2}
    attempts = []

    async def detect(budget):
        cutoff = clock.now()
        attempts.append((clock.seconds, budget))
        if len(attempts) == 1:
            return Detection(cutoff, [])
        if len(attempts) <= 1 + failed_attempts:
            await clock.sleep(budget)
            raise AttemptFailed("timeout")
        await clock.sleep(read_seconds)
        return Detection(cutoff, [Candidate(12, True, True), Candidate(47, False, True)])

    async def verify():
        async with clock.worker(detect) as worker:
            first_cycle = await worker.scan()
            assert worker.next_scan_at == 20
            await first_cycle.completed
            await clock.sleep(worker.next_scan_at - clock.monotonic() + 7)
            cycle = await worker.scan()
            observed = {
                (candidate.ticket_id, sla): cycle.received_at
                for candidate in cycle.detection.candidates
                for sla in ("first_response", "resolution")
                if getattr(candidate, sla)
            }
            assert observed.keys() == breaches.keys()
            for pair, breached_at in breaches.items():
                assert 0 <= observed[pair] - breached_at <= 60
                assert observed[pair] == received_at
            starts = [0, 27, 37, 47][:failed_attempts + 2]
            assert attempts == [(start, 10) for start in starts]
            assert worker.next_scan_at == starts[-1] + 20
            await cycle.completed
            assert sorted(clock.applied) == [12, 47]

    asyncio.run(asyncio.wait_for(verify(), timeout=2))
    assert caplog.text.count("sla_recovery_detected") == 1  # Startup only.
    assert "sla_detection_overdue" not in caplog.text


def test_r1_logs_a_detection_one_second_outside_the_slo(caplog):
    clock = Clock()
    breached_at = 0.001

    async def detect(_budget):
        candidates = [Candidate(12, True, False)] if clock.seconds else []
        return Detection(clock.now(), candidates)

    async def verify():
        async with clock.worker(detect) as worker:
            await (await worker.scan()).completed
            await clock.sleep(61 + breached_at)
            cycle = await worker.scan()
            assert cycle.received_at - breached_at == pytest.approx(61)
            await cycle.completed

    asyncio.run(asyncio.wait_for(verify(), timeout=2))
    assert "sla_detection_overdue excess_seconds=1.00" in caplog.text


@pytest.mark.parametrize(("restart_at", "expected"), [
    (37, [(37, 10), (47, 10), (57, 3)]),
    (45, [(45, 10), (55, 5)]),
])
def test_r1_exhausted_budget_switches_to_recovery(restart_at, expected, caplog):
    clock = Clock()
    attempts = []
    candidates = [Candidate(12, True, True)]

    async def detect(budget):
        started = clock.seconds
        attempts.append((started, budget))
        if started == 0:
            return Detection(clock.now(), [])
        if started < 65:
            await clock.sleep(budget)
            raise AttemptFailed("timeout")
        return Detection(clock.now(), candidates)

    async def verify():
        async with clock.worker(detect) as worker:
            await (await worker.scan()).completed
            await clock.sleep(restart_at)
            cycle = await worker.scan()
            assert cycle.detection.candidates == candidates
            await cycle.completed

    asyncio.run(asyncio.wait_for(verify(), timeout=2))
    assert attempts == [(0, 10), *expected, (65, 10)]
    assert caplog.text.count("sla_detection_budget_exhausted") == 1
    assert "sla_detection_overdue excess_seconds=5.00" in caplog.text


def test_r9_first_cycle_recovers_all_pending_breaches_after_backoff():
    clock = Clock()
    attempts = []
    available_at = 33
    candidates = [Candidate(12, True, False), Candidate(13, True, True)]

    async def detect(budget):
        attempts.append((clock.seconds, budget))
        if clock.seconds < available_at:
            await clock.sleep(budget)
            raise AttemptFailed("timeout", unavailable=True)
        cutoff = clock.now()
        await clock.sleep(4)
        return Detection(cutoff, candidates)

    async def verify():
        async with clock.worker(detect) as worker:
            cycle = await worker.scan()
            assert cycle.detection.candidates == candidates
            assert cycle.received_at - available_at == 6  # Two seconds to retry and four to read.
            assert attempts == [(0, 10), (10, 10), (20, 10), (35, 10)]
            await cycle.completed
            assert sorted(clock.applied) == [12, 13]

    asyncio.run(asyncio.wait_for(verify(), timeout=2))


def test_r10_second_detection_while_applying_requires_another_evaluation():
    clock = Clock()
    started = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def detect(_budget):
        return Detection(clock.now(), [Candidate(12, True, clock.seconds > 0)])

    async def apply(ticket_id):
        calls.append(ticket_id)
        if len(calls) == 1:
            started.set()
            await release.wait()

    async def verify():
        async with clock.worker(detect, apply) as worker:
            first = await worker.scan()
            await started.wait()
            await clock.sleep(20)
            second = await worker.scan()
            assert not second.completed.done()
            release.set()
            await asyncio.gather(first.completed, second.completed)
            assert calls == [12, 12]

    asyncio.run(asyncio.wait_for(verify(), timeout=2))


def _overdue_ticket(engine, *, age=timedelta(hours=5)):
    with engine.connect() as connection:
        now = connection.scalar(select(func.clock_timestamp()))
        agent = connection.execute(select(Identity.id).where(Identity.username == "soporte-demo")).scalar_one()
    (inserted,) = insert_tickets(engine, [{
        "client_id": 10001, "category": "Accesos", "priority": "Urgente",
        "description": "Caso sintético del verificador", "created_at": now - age, "assignee_id": agent,
    }])
    return dict(_stored(engine)[inserted["id"]])


def _stored(engine):
    return {row.id: row._mapping for row in ticket_rows(engine)}


def _escalated(before):
    return {
        **before, "first_response_breach_marked": True, "resolution_breach_marked": True,
        "level": 2, "assignee_id": None,
    }


def test_r9_compose_restarts_worker_after_successful_migrations():
    config = subprocess.run(
        ["docker", "compose", "--profile", "test", "config", "--format", "json"],
        capture_output=True, text=True, timeout=15, check=True,
    )
    services = json.loads(config.stdout)["services"]
    worker = services["sla-worker"]
    assert worker["command"] == ["python", "-m", "app.sla_worker"]
    assert worker["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    assert worker["restart"] == "on-failure"
    assert worker["environment"]["DATABASE_URL"] == services["api"]["environment"]["DATABASE_URL"]
    assert not worker.get("ports")


def test_r9_r10_cli_applies_new_breaches_on_startup_and_restart(auth_context, support_headers, subtests):
    client, engine = auth_context
    expected = {}
    for cycle in ("startup", "restart"):
        assert client.get("/health/ready").status_code == 200
        before = _overdue_ticket(engine)
        assert before["level"] == 1 and before["assignee_id"] is not None
        assert not before["first_response_breach_marked"] and not before["resolution_breach_marked"]
        worker = subprocess.run(
            [sys.executable, "-m", "app.sla_worker", "--once"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30, check=True,
        )
        output = worker.stdout
        assert output.count("sla_detection cutoff=") == 1
        assert "first_response=1 resolution=1" in output
        assert output.count("sla_cycle_confirmed") == 1
        assert before["description"] not in output
        assert engine.url.password not in output
        expected[before["id"]] = _escalated(before)
        assert _stored(engine) == expected
        assert client.get("/health/ready").status_code == 200

        with subtests.test(cycle=cycle, view="detail"):
            detail = client.get(f"/tickets/{before['id']}", headers=support_headers)
            assert detail.status_code == 200
            assert detail.json()["id"] == before["id"]
            _assert_escalated_view(detail.json())
        with subtests.test(cycle=cycle, view="list"):
            page = client.get("/tickets", headers=support_headers)
            assert page.status_code == 200
            items = page.json()["items"]
            assert {item["id"] for item in items} == expected.keys()
            for item in items:
                _assert_escalated_view(item)


def _assert_escalated_view(ticket):
    assert ticket["status"] == "abierto"
    assert ticket["level"] == 2
    assert ticket["assignee_id"] is None


async def _wait_for(predicate):
    while not predicate():
        await asyncio.sleep(0.02)


def test_r1_r10_locked_ticket_does_not_delay_next_detection_or_other_tickets(seeded_auth_engine):
    engine = seeded_auth_engine
    previous = _overdue_ticket(engine, age=timedelta(hours=4, seconds=1))
    blocked_id = previous["id"]
    transport = WorkerProcess()
    with engine.connect() as blocker, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
        blocker_pid = blocker.scalar(select(func.pg_backend_pid()))
        blocker.execute(select(Ticket.id).where(Ticket.id == blocked_id).with_for_update())

        def blocked():
            return observer.scalar(text("""
                SELECT EXISTS (SELECT 1 FROM pg_stat_activity
                    WHERE datname = current_database() AND :pid = ANY(pg_blocking_pids(pid)))
            """), {"pid": blocker_pid})

        async def verify():
            retried = asyncio.Event()
            # At the first cutoff resolution is still pending. PostgreSQL is already past it.
            cutoffs = iter([previous["resolution_due_at"], None])

            async def detect(budget):
                cutoff = next(cutoffs)
                if cutoff is not None:
                    return detect_breaches(observer, cutoff=cutoff)
                return await transport.detect(budget)

            async def apply(ticket_id):
                try:
                    await transport.apply(ticket_id)
                except AttemptFailed:
                    if ticket_id == blocked_id:
                        retried.set()
                    raise

            async with SLAWorker(detect, apply) as worker:
                first = await worker.scan()
                assert first.detection.candidates == [Candidate(blocked_id, True, False)]
                await asyncio.wait_for(_wait_for(blocked), timeout=10)
                other = _overdue_ticket(engine)
                other_id = other["id"]
                second = await worker.scan()
                assert set(second.detection.candidates) == {
                    Candidate(blocked_id, True, True), Candidate(other_id, True, True),
                }
                received = observer.scalar(select(func.clock_timestamp()))
                assert 0 < (received - previous["resolution_due_at"]).total_seconds() <= 60

                def other_confirmed():
                    return observer.scalar(select(Ticket.resolution_breach_marked).where(Ticket.id == other_id))

                await asyncio.wait_for(_wait_for(other_confirmed), timeout=10)
                await asyncio.wait_for(retried.wait(), timeout=10)
                assert not first.completed.done() and not second.completed.done()
                assert _stored(engine) == {blocked_id: previous, other_id: _escalated(other)}
                blocker.rollback()
                await asyncio.wait_for(asyncio.gather(first.completed, second.completed), timeout=15)
                assert _stored(engine) == {blocked_id: _escalated(previous), other_id: _escalated(other)}

        asyncio.run(asyncio.wait_for(verify(), timeout=35))


@asynccontextmanager
async def _interrupted_postgresql(engine, monkeypatch, stage):
    """Stall a connection or query, or break the COMMIT exchange at a known point."""
    stalled = Event()
    disconnected = asyncio.Event()
    command = b"statement_timestamp" if stage == "read" else b"COMMIT\0"

    async def proxy(client_reader, client_writer):
        server_writer = output = None
        try:
            if stage == "connection":
                stalled.set()
                await client_reader.read()
                return
            server_reader, server_writer = await asyncio.open_connection(engine.url.host, engine.url.port or 5432)

            async def forward_results():
                while data := await server_reader.read(65536):
                    if stalled.is_set():
                        if stage == "lost-ack":
                            # PostgreSQL answered COMMIT, but the worker never receives the answer.
                            client_writer.close()
                            return
                        continue
                    client_writer.write(data)
                    await client_writer.drain()

            output = asyncio.create_task(forward_results())
            while data := await client_reader.read(65536):
                if command in data:
                    stalled.set()
                    if stage == "rollback":
                        return
                server_writer.write(data)
                await server_writer.drain()
        except ConnectionError:
            if not stalled.is_set():
                raise
        finally:
            if output:
                output.cancel()
                await asyncio.gather(output, return_exceptions=True)
            for writer in (server_writer, client_writer):
                if writer:
                    writer.close()
                    with suppress(ConnectionError):
                        await writer.wait_closed()
            disconnected.set()

    listener = await asyncio.start_server(proxy, "127.0.0.1", 0)
    address, port = listener.sockets[0].getsockname()
    url = engine.url.set(host=address, port=port).update_query_dict({"sslmode": "disable"})
    with monkeypatch.context() as environment:
        environment.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        async with listener:
            yield stalled, disconnected


@pytest.mark.parametrize("stage", ["rollback", "lost-ack"])
def test_r7_r10_retries_the_original_cycle_with_postgresql(seeded_auth_engine, monkeypatch, stage):
    engine = seeded_auth_engine
    before = _overdue_ticket(engine)
    ticket_id = before["id"]
    after = _escalated(before)
    transport = WorkerProcess()
    attempts = []
    interrupted = []
    selections = 0

    async def detect(_budget):
        nonlocal selections
        selections += 1
        assert selections == 1
        with engine.connect() as connection:
            return detect_breaches(connection)

    async def apply(candidate_id):
        attempts.append(candidate_id)
        if len(attempts) > 1:
            return await transport.apply(candidate_id)
        async with _interrupted_postgresql(engine, monkeypatch, stage) as (stalled, disconnected):
            try:
                await transport.apply(candidate_id)
            except AttemptFailed:
                await asyncio.wait_for(disconnected.wait(), timeout=3)
                interrupted.append((stalled.is_set(), _stored(engine)))
                raise

    async def verify():
        async with SLAWorker(detect, apply) as worker:
            cycle = await worker.scan()
            assert cycle.detection.candidates == [Candidate(ticket_id, True, True)]
            await cycle.completed

    asyncio.run(asyncio.wait_for(verify(), timeout=35))
    assert interrupted == [(True, {ticket_id: after if stage == "lost-ack" else before})]
    assert attempts == [ticket_id, ticket_id]
    assert _stored(engine) == {ticket_id: after}


@pytest.mark.parametrize("stage", ["connection", "read"])
def test_r9_r10_discards_stalled_transport_and_recovers_against_postgresql(seeded_auth_engine, monkeypatch, stage):
    engine = seeded_auth_engine
    before = _overdue_ticket(engine)
    transport = WorkerProcess()
    failures = []
    communicate = subprocess.Popen.communicate

    async def detect(budget):
        if failures:
            return await transport.detect(budget)
        async with _interrupted_postgresql(engine, monkeypatch, stage) as (stalled, disconnected):
            def wait_for_stall(child, *args, timeout, **kwargs):
                # Allow process startup, then exercise the real timeout and child cleanup.
                deadline = monotonic() + timeout
                stalled.wait(timeout)
                remaining = max(0, deadline - monotonic())
                return communicate(child, *args, timeout=min(0.2, remaining), **kwargs)

            with monkeypatch.context() as patch:
                patch.setattr(subprocess.Popen, "communicate", wait_for_stall)
                try:
                    return await transport.detect(budget)
                except AttemptFailed as error:
                    assert stalled.is_set()
                    assert str(error) == "timeout"
                    assert error.unavailable is (stage == "connection")
                    await asyncio.wait_for(disconnected.wait(), timeout=3)
                    failures.append(monotonic())
                    raise

    async def verify():
        async with SLAWorker(detect, transport.apply) as worker:
            cycle = await worker.scan()
            assert len(failures) == 1
            assert cycle.detection.candidates == [Candidate(before["id"], True, True)]
            assert 0 <= cycle.received_at - failures[0] <= 60
            await cycle.completed

    asyncio.run(asyncio.wait_for(verify(), timeout=35))
    assert _stored(engine) == {before["id"]: _escalated(before)}
