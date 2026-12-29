import asyncio
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from time import monotonic

import pytest
from auth_helpers import login_as
from sqlalchemy import func, select, text
from test_application import (
    FIRST_MARK,
    RESOLUTION_DEADLINE,
    RESOLUTION_MARK,
    _create_ticket,
    _only_ticket,
)

from app.models import Ticket
from app.sla_breaches import Candidate, Detection


class Clock:
    origin = datetime(2026, 1, 1, tzinfo=UTC)

    def __init__(self):
        self.seconds = 0

    def monotonic(self):
        return self.seconds

    def now(self):
        return self.origin + timedelta(seconds=self.seconds)

    async def sleep(self, seconds):
        self.seconds += seconds
        await asyncio.sleep(0)


async def applied(ticket_id):
    return True


@pytest.mark.parametrize(
    ("failed_attempts", "read_seconds", "received_at"),
    [(0, 4, 31), (1, 10, 47), (2, 10, 57)],
)
def test_r1_receives_each_breach_within_60_seconds(failed_attempts, read_seconds, received_at):
    from app.sla_worker import AttemptFailed, SLAWorker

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
        async with SLAWorker(detect, applied, monotonic=clock.monotonic, utcnow=clock.now,
                             sleep=clock.sleep) as worker:
            first_cycle = await worker.scan()
            assert worker.next_scan_at == 20
            await first_cycle.completed
            await clock.sleep(27)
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
            assert attempts == [(0, 10), *[(27 + 10 * index, 10)
                                           for index in range(failed_attempts + 1)]]
            await cycle.completed

    asyncio.run(verify())


def test_r1_logs_a_detection_one_second_outside_the_slo(caplog):
    from app.sla_worker import SLAWorker

    clock = Clock()
    breached_at = 0.001

    async def detect(_budget):
        candidates = [Candidate(12, True, False)] if clock.seconds else []
        return Detection(clock.now(), candidates)

    async def verify():
        async with SLAWorker(detect, applied, monotonic=clock.monotonic, utcnow=clock.now,
                             sleep=clock.sleep) as worker:
            await (await worker.scan()).completed
            await clock.sleep(61 + breached_at)
            cycle = await worker.scan()
            assert cycle.received_at - breached_at > 60
            await cycle.completed

    asyncio.run(verify())
    assert "sla_detection_overdue" in caplog.text
    assert "excess_seconds=1.00" in caplog.text


@pytest.mark.parametrize(("restart_at", "expected"), [
    (37, [(37, 10), (47, 10), (57, 3)]),
    (45, [(45, 10), (55, 5)]),
])
def test_r1_exhausted_budget_switches_to_recovery(restart_at, expected, caplog):
    from app.sla_worker import AttemptFailed, SLAWorker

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
        async with SLAWorker(detect, applied, monotonic=clock.monotonic, utcnow=clock.now,
                             sleep=clock.sleep) as worker:
            await (await worker.scan()).completed
            await clock.sleep(restart_at)
            cycle = await worker.scan()
            assert cycle.detection.candidates == candidates
            await cycle.completed

    asyncio.run(verify())
    assert attempts == [(0, 10), *expected, (65, 10)]
    assert caplog.text.count("sla_detection_budget_exhausted") == 1
    assert "sla_detection_overdue excess_seconds=5.00" in caplog.text


@pytest.mark.parametrize("stage", ["connection", "read"])
def test_r9_recovers_in_the_first_cycle_after_a_stalled_attempt(stage):
    from app.sla_worker import AttemptFailed, SLAWorker

    clock = Clock()
    attempts = []
    available_at = 33
    candidates = [Candidate(12, True, False), Candidate(13, True, True)]

    async def detect(budget):
        attempts.append((clock.seconds, budget))
        if clock.seconds < available_at:
            await clock.sleep(budget)
            raise AttemptFailed("timeout", unavailable=stage == "connection")
        cutoff = clock.now()
        await clock.sleep(4)
        return Detection(cutoff, candidates)

    async def verify():
        async with SLAWorker(detect, applied, monotonic=clock.monotonic, utcnow=clock.now,
                             sleep=clock.sleep) as worker:
            cycle = await worker.scan()
            assert cycle.detection.candidates == candidates
            assert 0 <= cycle.received_at - available_at <= 60
            assert attempts == [(0, 10), (10, 10), (20, 10), (35, 10)]
            await cycle.completed

    asyncio.run(verify())


@pytest.mark.parametrize("forward_commit", [False, True])
def test_r7_r10_retries_the_original_cycle_with_postgresql(seeded_auth_engine, monkeypatch, forward_commit):
    from app.sla_worker import AttemptFailed, SLAWorker, WorkerProcess

    engine = seeded_auth_engine
    before = _create_ticket(engine)
    after = {**before, FIRST_MARK: True, RESOLUTION_MARK: True, "level": 2, "assignee_id": None}
    transport = WorkerProcess()
    selections = 0
    applications = 0

    async def detect(budget):
        nonlocal selections
        selections += 1
        assert selections == 1
        return await transport.detect(budget)

    async def apply(ticket_id):
        nonlocal applications
        applications += 1
        if applications > 1:
            await transport.apply(ticket_id)
            return
        async with _paused_postgresql(engine, monkeypatch, command=b"COMMIT\0",
                                      forward_stalled_command=forward_commit) as (stalled, disconnected):
            try:
                await asyncio.to_thread(transport._run, ("_apply", str(ticket_id)), 2)
            except AttemptFailed as error:
                assert str(error) == "timeout"
                assert stalled.is_set()
                await asyncio.wait_for(disconnected.wait(), timeout=1)
                assert _only_ticket(engine) == (after if forward_commit else before)
                raise

    async def verify():
        async with SLAWorker(detect, apply) as worker:
            cycle = await worker.scan()
            assert cycle.detection.candidates == [Candidate(before["id"], True, True)]
            await asyncio.wait_for(cycle.completed, timeout=10)

    asyncio.run(verify())
    assert applications == 2
    assert _only_ticket(engine) == after


@pytest.mark.parametrize("restart", [False, True], ids=["startup", "restart"])
def test_r9_r10_cli_applies_pending_breaches_without_ticket_traffic(auth_context, restart):
    client, engine = auth_context

    def run_worker():
        return subprocess.run(
            [sys.executable, "-m", "app.sla_worker", "--once"], env=os.environ,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10, check=False,
        )

    if restart:
        old_worker = run_worker()
        assert old_worker.returncode == 0, old_worker.stdout
        assert "first_response=0 resolution=0" in old_worker.stdout
    assert client.get("/health/ready").status_code == 200
    before = _create_ticket(engine)
    assert before["level"] == 1 and before["assignee_id"] is not None
    assert before[FIRST_MARK] is False and before[RESOLUTION_MARK] is False
    worker = run_worker()
    output = worker.stdout
    assert worker.returncode == 0, output
    assert "first_response=1 resolution=1" in output and "sla_cycle_confirmed" in output
    assert before["description"] not in output
    assert engine.url.password not in output
    with engine.connect() as observer:
        stored = observer.execute(select(Ticket.__table__).where(Ticket.id == before["id"])).mappings().one()
        assert dict(stored) == {
            **before, "level": 2, "assignee_id": None, FIRST_MARK: True, RESOLUTION_MARK: True,
        }
    assert client.get("/health/ready").status_code == 200
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    headers = {"Authorization": f"Bearer {token}"}
    detail = client.get(f"/tickets/{before['id']}", headers=headers)
    page = client.get("/tickets", headers=headers)
    assert detail.status_code == page.status_code == 200
    (item,) = page.json()["items"]
    for ticket in (detail.json(), item):
        assert ticket["id"] == before["id"]
        assert ticket["status"] == "abierto"
        assert ticket["level"] == 2
        assert ticket["assignee_id"] is None


async def _wait_for(predicate):
    while not predicate():
        await asyncio.sleep(0.02)


def test_r1_r10_locked_ticket_does_not_delay_next_detection_or_other_tickets(seeded_auth_engine):
    from app.sla_worker import AttemptFailed, SLAWorker, WorkerProcess

    engine = seeded_auth_engine
    previous = _create_ticket(engine, age=RESOLUTION_DEADLINE - timedelta(seconds=4))
    blocked_id = previous["id"]
    transport = WorkerProcess()
    with engine.connect() as blocker, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
        blocker_pid = blocker.scalar(select(func.pg_backend_pid()))
        blocker.execute(select(Ticket.id).where(Ticket.id == blocked_id).with_for_update())

        def blocked():
            return observer.scalar(text("""
                SELECT EXISTS (SELECT 1 FROM pg_stat_activity
                    WHERE :pid = ANY(pg_blocking_pids(pid)))
            """), {"pid": blocker_pid})

        async def verify():
            retried = asyncio.Event()

            async def apply(ticket_id):
                try:
                    await transport.apply(ticket_id)
                except AttemptFailed:
                    if ticket_id == blocked_id:
                        retried.set()
                    raise

            async with SLAWorker(transport.detect, apply) as worker:
                first = await worker.scan()
                assert first.detection.candidates == [Candidate(blocked_id, True, False)]
                await asyncio.wait_for(_wait_for(blocked), timeout=3)
                with engine.begin() as connection:
                    other_id = connection.execute(text("""
                        INSERT INTO tickets (client_id, category_id, priority, description, created_at,
                            status, receipt_acknowledged)
                        SELECT client_id, category_id, priority, 'Otro caso sintético',
                            now() - interval '5 hours', status, true
                        FROM tickets WHERE id = :id RETURNING id
                    """), {"id": blocked_id}).scalar_one()
                await asyncio.sleep(max(0, (previous["resolution_due_at"] - datetime.now(UTC)).total_seconds()))
                second = await worker.scan()
                assert set(second.detection.candidates) == {
                    Candidate(blocked_id, True, True), Candidate(other_id, True, True),
                }
                assert 0 < (datetime.now(UTC) - previous["resolution_due_at"]).total_seconds() <= 60

                def other_confirmed():
                    return observer.scalar(select(Ticket.resolution_breach_marked).where(Ticket.id == other_id))

                await asyncio.wait_for(_wait_for(other_confirmed), timeout=4)
                await asyncio.wait_for(retried.wait(), timeout=5)
                assert not first.completed.done() and not second.completed.done()
                blocker.rollback()
                await asyncio.wait_for(asyncio.gather(first.completed, second.completed), timeout=8)
                assert observer.execute(
                    select(Ticket.level, Ticket.assignee_id, Ticket.first_response_breach_marked,
                           Ticket.resolution_breach_marked).order_by(Ticket.id)
                ).all() == [(2, None, True, True), (2, None, True, True)]

        asyncio.run(asyncio.wait_for(verify(), timeout=20))


@asynccontextmanager
async def _paused_postgresql(engine, monkeypatch, *, command=None, forward_stalled_command=True):
    """Proxy a database connection and stall the first client at the chosen operation."""
    stalled = asyncio.Event()
    disconnected = asyncio.Event()
    clients = 0

    async def proxy(client_reader, client_writer):
        nonlocal clients
        clients += 1
        stall_this_client = clients == 1
        server_writer = None
        output = None
        try:
            if stall_this_client and command is None:
                stalled.set()
                await client_reader.read()
                return

            server_reader, server_writer = await asyncio.open_connection(engine.url.host, engine.url.port or 5432)

            async def forward_results():
                while data := await server_reader.read(65536):
                    if not stall_this_client or not stalled.is_set():
                        client_writer.write(data)
                        await client_writer.drain()

            output = asyncio.create_task(forward_results())
            while data := await client_reader.read(65536):
                if stall_this_client and command in data:
                    stalled.set()
                if not (stall_this_client and stalled.is_set() and not forward_stalled_command):
                    server_writer.write(data)
                    await server_writer.drain()
        finally:
            if output:
                output.cancel()
                await asyncio.gather(output, return_exceptions=True)
            if server_writer:
                server_writer.close()
                await server_writer.wait_closed()
            client_writer.close()
            await client_writer.wait_closed()
            if stall_this_client:
                disconnected.set()

    listener = await asyncio.start_server(proxy, "127.0.0.1", 0)
    address, port = listener.sockets[0].getsockname()
    url = engine.url.set(host=address, port=port).update_query_dict({"sslmode": "disable"})
    with monkeypatch.context() as environment:
        environment.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        async with listener:
            yield stalled, disconnected


@pytest.mark.parametrize("stage", ["connection", "read"])
def test_r9_discards_stalled_transport_and_recovers_against_postgresql(seeded_auth_engine, monkeypatch, stage):
    from app.sla_worker import AttemptFailed, SLAWorker, WorkerProcess

    engine = seeded_auth_engine
    before = _create_ticket(engine)
    transport = WorkerProcess()

    async def verify():
        available_at = None
        failures = []

        async def detect(budget):
            nonlocal available_at
            try:
                return await transport.detect(min(2, budget))
            except AttemptFailed as error:
                assert stalled.is_set()
                assert error.unavailable is (stage == "connection")
                await asyncio.wait_for(disconnected.wait(), timeout=1)
                available_at = monotonic()
                failures.append(str(error))
                raise

        command = b"statement_timestamp" if stage == "read" else None
        async with (
            _paused_postgresql(engine, monkeypatch, command=command) as (stalled, disconnected),
            SLAWorker(detect, transport.apply) as worker,
        ):
            cycle = await worker.scan()
            assert failures == ["timeout"]
            assert cycle.detection.candidates == [Candidate(before["id"], True, True)]
            assert 0 <= cycle.received_at - available_at <= 60
            await asyncio.wait_for(cycle.completed, timeout=5)

    asyncio.run(asyncio.wait_for(verify(), timeout=10))
    assert _only_ticket(engine) == {**before, FIRST_MARK: True, RESOLUTION_MARK: True,
                                    "level": 2, "assignee_id": None}
