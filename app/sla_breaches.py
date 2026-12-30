"""Detect pending SLA breaches and apply them transactionally."""

from datetime import datetime
from typing import NamedTuple

from sqlalchemy import DateTime, and_, func, literal, or_, select
from sqlalchemy.engine import Connection, Engine

from app.models import Ticket
from app.sla import evaluate_sla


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


def apply_breaches(engine: Engine, ticket_id: int) -> bool:
    """Attempt one transaction and report whether it committed new marks.

    The caller retains the ticket ID and can retry database failures, including
    an ambiguous commit. Every attempt reads the persisted marks under lock.
    """
    with engine.execution_options(isolation_level="READ COMMITTED").begin() as connection:
        connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
        connection.exec_driver_sql("SET LOCAL statement_timeout = '10s'")
        ticket = connection.execute(
            select(
                Ticket.status, Ticket.level, Ticket.first_response_due_at, Ticket.resolution_due_at,
                Ticket.first_response_at, Ticket.closed_at,
                Ticket.first_response_breach_marked, Ticket.resolution_breach_marked,
            ).where(Ticket.id == ticket_id).with_for_update()
        ).one_or_none()
        if ticket is None:
            return False

        evaluated_at = connection.scalar(select(func.clock_timestamp()))
        closed = ticket.status == "cerrado" or ticket.closed_at is not None
        sla = evaluate_sla(
            first_response_due_at=ticket.first_response_due_at,
            resolution_due_at=ticket.resolution_due_at,
            first_response_at=ticket.first_response_at,
            closed_at=ticket.closed_at,
            is_closed=closed,
            evaluated_at=evaluated_at,
        )
        changes = {}
        if sla.first_response == "incumplido" and not ticket.first_response_breach_marked:
            changes["first_response_breach_marked"] = True
        if sla.resolution == "incumplido" and not ticket.resolution_breach_marked:
            changes["resolution_breach_marked"] = True
            if ticket.status == "abierto" and not closed and ticket.level < 3:
                changes.update(level=ticket.level + 1, assignee_id=None)
        if changes:
            connection.execute(Ticket.__table__.update().where(Ticket.id == ticket_id).values(**changes))
    return bool(changes)
