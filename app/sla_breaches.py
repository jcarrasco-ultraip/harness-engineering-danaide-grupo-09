"""Read pending SLA breaches without locking or modifying tickets."""

from datetime import datetime
from typing import NamedTuple

from sqlalchemy import DateTime, and_, func, literal, or_, select
from sqlalchemy.engine import Connection

from app.models import Ticket


class Candidate(NamedTuple):
    ticket_id: int
    first_response: bool
    resolution: bool


class Detection(NamedTuple):
    cutoff: datetime
    candidates: list[Candidate]


def detect_breaches(connection: Connection, *, cutoff: datetime | None = None) -> Detection:
    """Use one PostgreSQL statement timestamp, including for an empty cycle."""
    if cutoff is not None and cutoff.utcoffset() is None:
        raise ValueError("cutoff must include a time zone")
    instant = func.statement_timestamp() if cutoff is None else literal(cutoff)
    cycle = select(instant.cast(DateTime(timezone=True)).label("cutoff")).subquery()
    closed = or_(Ticket.status == "cerrado", Ticket.closed_at.is_not(None))
    first = and_(
        ~Ticket.first_response_breach_marked,
        or_(
            Ticket.first_response_at > Ticket.first_response_due_at,
            and_(Ticket.first_response_at.is_(None), or_(closed, cycle.c.cutoff > Ticket.first_response_due_at)),
        ),
    )
    resolution = and_(
        ~Ticket.resolution_breach_marked,
        or_(
            Ticket.closed_at > Ticket.resolution_due_at,
            and_(Ticket.closed_at.is_(None), cycle.c.cutoff > Ticket.resolution_due_at),
        ),
    )
    # A missing event that is still in time must yield false, not SQL NULL.
    statement = select(
        cycle.c.cutoff, Ticket.id, first.is_(True), resolution.is_(True),
    ).select_from(cycle.outerjoin(Ticket.__table__, or_(first, resolution)))
    rows = connection.execute(statement)
    candidates = []
    for detected_at, ticket_id, missed_first, missed_resolution in rows:
        if ticket_id is not None:
            candidates.append(Candidate(ticket_id, missed_first, missed_resolution))
    return Detection(detected_at, candidates)
