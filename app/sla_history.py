"""Read the historical SLA evaluations for tickets created in a UTC period."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.models import Ticket
from app.sla import SlaEvaluation, evaluate_sla


@contextmanager
def read_sla_evaluations(
    engine: Engine, *, first_day: date, last_day: date,
) -> Iterator[Iterator[SlaEvaluation]]:
    """Stream evaluations for an inclusive date range within a read-only transaction."""
    start = datetime.combine(first_day, time.min, tzinfo=UTC)
    cutoff = datetime.combine(last_day + timedelta(days=1), time.min, tzinfo=UTC)
    statement = select(
        Ticket.first_response_due_at,
        Ticket.resolution_due_at,
        Ticket.first_response_at,
        Ticket.closed_at,
    ).where(Ticket.created_at >= start, Ticket.created_at < cutoff)

    with (
        engine.connect().execution_options(postgresql_readonly=True) as connection,
        connection.begin(),
        connection.execute(statement, execution_options={"yield_per": 1000}) as rows,
    ):
        yield (_evaluate_at_cutoff(*row, cutoff=cutoff) for row in rows)


def _evaluate_at_cutoff(
    first_response_due_at: datetime,
    resolution_due_at: datetime,
    first_response_at: datetime | None,
    closed_at: datetime | None,
    *,
    cutoff: datetime,
) -> SlaEvaluation:
    if first_response_at is not None and first_response_at >= cutoff:
        first_response_at = None
    if closed_at is not None and closed_at >= cutoff:
        closed_at = None

    return evaluate_sla(
        first_response_due_at=first_response_due_at,
        resolution_due_at=resolution_due_at,
        first_response_at=first_response_at,
        closed_at=closed_at,
        is_closed=closed_at is not None,
        evaluated_at=cutoff,
    )
