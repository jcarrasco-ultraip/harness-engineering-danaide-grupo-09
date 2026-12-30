"""Run the PostgreSQL SLA verifier independently of the HTTP service."""

import asyncio
import json
import logging
import signal
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic

from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.database import get_database_url
from app.sla_breaches import Candidate, Detection, apply_breaches, detect_breaches

LOGGER = logging.getLogger(__name__)
INTERVAL = 20
DETECTION_LIMIT = 60
ATTEMPT_LIMIT = 10
RECOVERY_DELAY = 5
APPLY_RETRY_DELAY = 1
APPLY_CONCURRENCY = 4
APPLY_ATTEMPT_LIMIT = 15
CONNECTED = b"connected\n"
UNAVAILABLE = 2


class AttemptFailed(Exception):
    def __init__(self, reason: str, *, unavailable: bool = False):
        super().__init__(reason)
        self.unavailable = unavailable


class WorkerProcess:
    """Use a separate process so even stalled driver I/O can be ended and reaped."""

    def __init__(self, command: tuple[str, ...] = (sys.executable, "-m", "app.sla_worker")):
        self.command = command

    async def detect(self, budget: float) -> Detection:
        started = monotonic()
        output = await asyncio.to_thread(self._run, ("_detect",), budget)
        _, _, payload = output.partition(b"\n")
        cutoff, rows = json.loads(payload)
        detection = Detection(datetime.fromisoformat(cutoff), [Candidate(*row) for row in rows])
        if monotonic() - started > budget:
            raise AttemptFailed("timeout")
        return detection

    async def apply(self, ticket_id: int) -> None:
        await asyncio.to_thread(self._run, ("_apply", str(ticket_id)), APPLY_ATTEMPT_LIMIT)

    def _run(self, arguments: tuple[str, ...], budget: float) -> bytes:
        deadline = monotonic() + budget
        try:
            with subprocess.Popen(
                (*self.command, *arguments),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as child:
                try:
                    output, _ = child.communicate(timeout=max(0, deadline - monotonic()))
                except subprocess.TimeoutExpired as error:
                    child.kill()
                    child.wait()
                    received = error.output or b""
                    raise AttemptFailed("timeout", unavailable=not received.startswith(CONNECTED)) from None
            if child.returncode != 0:
                raise AttemptFailed("database", unavailable=child.returncode == UNAVAILABLE)
            return output
        except OSError:
            raise AttemptFailed("process") from None


@dataclass(eq=False)
class Cycle:
    detection: Detection
    received_at: float
    completed: asyncio.Future
    remaining: int


class SLAWorker:
    def __init__(
        self,
        detect: Callable[[float], Awaitable[Detection]],
        apply: Callable[[int], Awaitable[None]],
        *,
        monotonic: Callable[[], float] = monotonic,
        utcnow: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.detect = detect
        self.apply = apply
        self.monotonic = monotonic
        self.utcnow = utcnow
        self.sleep = sleep
        self.next_scan_at = monotonic()
        self.recovery_since: float | None = self.next_scan_at
        self.last_started: float | None = None
        self.last_cutoff: datetime | None = None
        self.cycles: set[Cycle] = set()
        self.pending: dict[int, list[Cycle]] = {}
        self.queue: asyncio.Queue[int] = asyncio.Queue()
        self.retries: dict[int, asyncio.TimerHandle] = {}

    async def __aenter__(self):
        self.workers = [asyncio.create_task(self._apply_pending()) for _ in range(APPLY_CONCURRENCY)]
        return self

    async def __aexit__(self, *_error):
        for retry in self.retries.values():
            retry.cancel()
        for worker in self.workers:
            worker.cancel()
        await asyncio.gather(*self.workers, return_exceptions=True)
        for cycle in self.cycles:
            cycle.completed.cancel()
            LOGGER.warning("sla_cycle_incomplete cutoff=%s remaining=%d",
                           cycle.detection.cutoff.isoformat(), cycle.remaining)

    async def run(self):
        while True:
            await self.sleep(max(0, self.next_scan_at - self.monotonic()))
            await self.scan()

    async def scan(self) -> Cycle:
        """Retry selection independently of applications awaiting locks or reconnection."""
        deadline: float | None = (
            self.last_started if self.last_started is not None else self.recovery_since
        ) + DETECTION_LIMIT
        failures = 0
        retry_at = self.monotonic()
        while True:
            started = self.monotonic()
            if deadline is not None and started >= deadline:
                LOGGER.warning("sla_detection_budget_exhausted seconds=%.2f", started - deadline)
                deadline = None

            # Outside the original window, continue polling with a pause after each failure.
            if deadline is None or failures == 3:
                wake_at = retry_at if deadline is None else min(retry_at, deadline)
                if started < wake_at:
                    await self.sleep(wake_at - started)
                    continue
                failures = 0

            budget = ATTEMPT_LIMIT if deadline is None else min(ATTEMPT_LIMIT, deadline - started)
            try:
                detection = await self.detect(budget)
            except AttemptFailed as error:
                LOGGER.warning("sla_detection_failed reason=%s", error)
                if error.unavailable:
                    self.recovery_since = started
                failures += 1
                retry_at = self.monotonic() + RECOVERY_DELAY
            else:
                return self._selected(started, detection)

    def _selected(self, started: float, detection: Detection) -> Cycle:
        received = self.monotonic()
        if self.last_cutoff is not None:
            elapsed = (self.utcnow() - self.last_cutoff).total_seconds()
            if elapsed > DETECTION_LIMIT:
                LOGGER.warning("sla_detection_overdue excess_seconds=%.2f", elapsed - DETECTION_LIMIT)
        if self.recovery_since is not None:
            elapsed = received - self.recovery_since
            LOGGER.info("sla_recovery_detected seconds=%.2f", elapsed)
            if elapsed > DETECTION_LIMIT:
                LOGGER.warning("sla_recovery_overdue excess_seconds=%.2f", elapsed - DETECTION_LIMIT)
        self.recovery_since = None
        self.last_started = started
        self.last_cutoff = detection.cutoff
        self.next_scan_at = started + INTERVAL
        first = sum(candidate.first_response for candidate in detection.candidates)
        resolution = sum(candidate.resolution for candidate in detection.candidates)
        LOGGER.info("sla_detection cutoff=%s first_response=%d resolution=%d seconds=%.2f",
                    detection.cutoff.isoformat(), first, resolution, received - started)
        cycle = Cycle(detection, received, asyncio.get_running_loop().create_future(), len(detection.candidates))
        self.cycles.add(cycle)
        for candidate in detection.candidates:
            ticket_id = candidate.ticket_id
            if ticket_id in self.pending:
                self.pending[ticket_id].append(cycle)
            else:
                self.pending[ticket_id] = [cycle]
                self.queue.put_nowait(ticket_id)
        if not cycle.remaining:
            self._confirmed(cycle)
        return cycle

    def _confirmed(self, cycle: Cycle):
        LOGGER.info("sla_cycle_confirmed cutoff=%s tickets=%d seconds=%.2f", cycle.detection.cutoff.isoformat(),
                    len(cycle.detection.candidates), self.monotonic() - cycle.received_at)
        cycle.completed.set_result(None)
        self.cycles.remove(cycle)

    async def _apply_pending(self):
        while True:
            ticket_id = await self.queue.get()
            self.retries.pop(ticket_id, None)
            # Selections arriving after this point require another locked evaluation.
            cycles, self.pending[ticket_id] = self.pending[ticket_id], []
            try:
                await self.apply(ticket_id)
            except AttemptFailed as error:
                LOGGER.warning("sla_application_failed reason=%s", error)
                self.pending[ticket_id][:0] = cycles
                self.retries[ticket_id] = asyncio.get_running_loop().call_later(
                    APPLY_RETRY_DELAY, self.queue.put_nowait, ticket_id,
                )
                continue
            for cycle in cycles:
                cycle.remaining -= 1
                if not cycle.remaining:
                    self._confirmed(cycle)
            if self.pending[ticket_id]:
                self.queue.put_nowait(ticket_id)
            else:
                del self.pending[ticket_id]


def _execute_attempt(arguments: list[str]) -> int:
    engine = create_engine(get_database_url(), poolclass=NullPool, hide_parameters=True, connect_args={
        "connect_timeout": 3,
        "options": "-c statement_timeout=5000",
    })
    connected = False
    try:
        if arguments[0] == "_apply":
            apply_breaches(engine, int(arguments[1]))
        else:
            with engine.connect() as connection:
                connected = True
                sys.stdout.buffer.write(CONNECTED)
                sys.stdout.buffer.flush()
                detection = detect_breaches(connection)
            print(json.dumps((detection.cutoff.isoformat(), detection.candidates)), flush=True)
    except DBAPIError as error:
        if (arguments[0] == "_detect" and not connected) or error.connection_invalidated:
            return UNAVAILABLE
        return 1
    except SQLAlchemyError:
        return 1
    finally:
        engine.dispose()
    return 0


async def _serve(once: bool):
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)
    transport = WorkerProcess()
    try:
        async with SLAWorker(transport.detect, transport.apply) as worker:
            if once:
                cycle = await worker.scan()
                await cycle.completed
            else:
                await worker.run()
    except asyncio.CancelledError:
        pass


def main() -> int:
    arguments = sys.argv[1:]
    if arguments and arguments[0] in {"_detect", "_apply"}:
        return _execute_attempt(arguments)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        get_database_url()
        asyncio.run(_serve(arguments == ["--once"]))
    except (RuntimeError, ValueError):
        LOGGER.error("sla_worker_failed")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
