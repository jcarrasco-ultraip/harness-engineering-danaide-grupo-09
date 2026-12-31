from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import pytest
from sqlalchemy import select, text

from app.models import Ticket


def _wait_for_blocked_request(observer, blocker_pid, request):
    blocked_pid = text(
        "SELECT pid FROM pg_stat_activity "
        "WHERE datname = current_database() AND :blocker = ANY(pg_blocking_pids(pid))"
    )
    deadline = monotonic() + 10
    while monotonic() < deadline:
        pid = observer.scalar(blocked_pid, {"blocker": blocker_pid})
        if pid is not None:
            return pid
        if request.done():
            pytest.fail(f"Request finished without waiting for the ticket lock: {request.result().status_code}")
        sleep(0.01)
    pytest.fail(f"No request was observed waiting for PostgreSQL backend {blocker_pid}")


def queue_ticket_mutations(client, engine, ticket_id, first, second):
    """Run two HTTP actions in a known lock order, each with its own session and payload."""
    with pytest.MonkeyPatch.context() as env, ThreadPoolExecutor(max_workers=2) as executor:
        # Bound PostgreSQL waits even if a worker cannot be cancelled.
        env.setenv("PGOPTIONS", "-c statement_timeout=30s")
        with engine.begin() as holder, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            holder.execute(select(Ticket.id).where(Ticket.id == ticket_id).with_for_update())
            blocker = holder.scalar(text("SELECT pg_backend_pid()"))
            requests = []
            # Confirm that each request waits behind the previous locker before releasing the row.
            for action, headers, body in (first, second):
                request = executor.submit(
                    client.post, f"/tickets/{ticket_id}/{action}", headers=headers, json=body
                )
                requests.append(request)
                blocker = _wait_for_blocked_request(observer, blocker, request)

        return tuple(request.result(timeout=10) for request in requests)
