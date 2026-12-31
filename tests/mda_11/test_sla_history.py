from collections import Counter
from datetime import UTC, date, datetime, timedelta

import pytest
from auth_helpers import insert_tickets
from sqlalchemy import update
from sqlalchemy.engine import Engine

from app.models import Ticket
from app.sla import SlaEvaluation
from app.sla_history import read_sla_evaluations

DAY = date(2026, 3, 31)
CUTOFF = datetime(2026, 4, 1, tzinfo=UTC)


def _ticket(
    created_at: datetime,
    *,
    client_id: int = 10001,
    first_response_at: datetime | None = None,
    closed_at: datetime | None = None,
) -> dict:
    return {
        "client_id": client_id,
        "category": "Accesos",
        "priority": "Urgente",
        "description": "Solicitud sintética de SLA",
        "created_at": created_at,
        "first_response_at": first_response_at,
        "first_response_text": "Respuesta sintética" if first_response_at is not None else None,
        "closed_at": closed_at,
        "status": "cerrado" if closed_at is not None else "abierto",
    }


def _read_day(engine: Engine) -> Counter[SlaEvaluation]:
    with read_sla_evaluations(engine, first_day=DAY, last_day=DAY) as evaluations:
        return Counter(evaluations)


def test_r5_selects_both_clients_within_the_utc_period(seeded_auth_engine):
    first_day = date(2026, 3, 30)
    start = datetime(2026, 3, 30, tzinfo=UTC)
    tick = timedelta(microseconds=1)
    last_instant = CUTOFF - tick
    insert_tickets(
        seeded_auth_engine,
        [
            _ticket(start - tick),
            _ticket(
                start,
                first_response_at=start + timedelta(minutes=5),
                closed_at=start + timedelta(hours=1),
            ),
            _ticket(last_instant, client_id=10002, closed_at=last_instant),
            _ticket(CUTOFF, client_id=10002),
        ],
    )

    with read_sla_evaluations(seeded_auth_engine, first_day=first_day, last_day=DAY) as evaluations:
        actual = Counter(evaluations)
    assert actual == {
        SlaEvaluation("cumplido", "cumplido"): 1,
        SlaEvaluation("incumplido", "cumplido"): 1,
    }


@pytest.mark.parametrize(
    ("created_minutes", "response_minutes", "closed_minutes", "expected"),
    [
        (-300, -285, -60, SlaEvaluation("cumplido", "cumplido")),
        (-300, -240, -30, SlaEvaluation("incumplido", "incumplido")),
        (-300, None, None, SlaEvaluation("incumplido", "incumplido")),
        (-240, None, None, SlaEvaluation("incumplido", "pendiente")),
        (-15, None, None, SlaEvaluation("pendiente", "pendiente")),
        (-10, None, -5, SlaEvaluation("incumplido", "cumplido")),
    ],
    ids=[
        "events-at-deadlines",
        "late-events",
        "both-deadlines-passed",
        "resolution-due-at-cutoff",
        "response-due-at-cutoff",
        "closed-without-response",
    ],
)
def test_r6_applies_sla_rules_at_cutoff(
    seeded_auth_engine, created_minutes, response_minutes, closed_minutes, expected,
):
    answered_at = CUTOFF + timedelta(minutes=response_minutes) if response_minutes is not None else None
    closed_at = CUTOFF + timedelta(minutes=closed_minutes) if closed_minutes is not None else None
    insert_tickets(
        seeded_auth_engine,
        [_ticket(
            CUTOFF + timedelta(minutes=created_minutes),
            first_response_at=answered_at,
            closed_at=closed_at,
        )],
    )

    assert _read_day(seeded_auth_engine) == {expected: 1}


def test_r6_events_at_or_after_cutoff_preserve_historical_results(seeded_auth_engine):
    created_at = CUTOFF - timedelta(minutes=10)
    at_cutoff, after_cutoff, late_close = insert_tickets(
        seeded_auth_engine, [_ticket(created_at) for _ in range(3)],
    )
    expected = {SlaEvaluation("pendiente", "pendiente"): 3}
    assert _read_day(seeded_auth_engine) == expected

    with seeded_auth_engine.begin() as connection:
        for ticket, answered_at in (
            (at_cutoff, CUTOFF),
            (after_cutoff, CUTOFF + timedelta(minutes=1)),
        ):
            connection.execute(
                update(Ticket).where(Ticket.id == ticket["id"]).values(
                    first_response_at=answered_at,
                    first_response_text="Respuesta sintética posterior",
                    closed_at=answered_at,
                    status="cerrado",
                    reporter_name=None, reporter_contact=None,
                ),
            )
        connection.execute(
            update(Ticket).where(Ticket.id == late_close["id"]).values(
                closed_at=CUTOFF + timedelta(hours=5),
                status="cerrado",
                reporter_name=None, reporter_contact=None,
                first_response_breach_marked=True,
                resolution_breach_marked=True,
            ),
        )

    assert _read_day(seeded_auth_engine) == expected
