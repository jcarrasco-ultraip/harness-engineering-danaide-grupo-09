from datetime import UTC, datetime
from typing import Literal, NamedTuple

SlaStatus = Literal["pendiente", "cumplido", "incumplido"]


class SlaEvaluation(NamedTuple):
    first_response: SlaStatus
    resolution: SlaStatus


def evaluate_sla(
    *,
    first_response_due_at: datetime,
    resolution_due_at: datetime,
    first_response_at: datetime | None,
    closed_at: datetime | None,
    is_closed: bool,
    evaluated_at: datetime,
) -> SlaEvaluation:
    evaluated_at_utc = evaluated_at.astimezone(UTC)
    first_response = _evaluate_metric(
        first_response_due_at,
        first_response_at,
        evaluated_at_utc,
        missed_if_absent=is_closed or closed_at is not None,
    )
    resolution = _evaluate_metric(resolution_due_at, closed_at, evaluated_at_utc)
    return SlaEvaluation(first_response=first_response, resolution=resolution)


def _evaluate_metric(
    due_at: datetime,
    event_at: datetime | None,
    evaluated_at_utc: datetime,
    *,
    missed_if_absent: bool = False,
) -> SlaStatus:
    due_at_utc = due_at.astimezone(UTC)
    if event_at is not None:
        return "cumplido" if event_at.astimezone(UTC) <= due_at_utc else "incumplido"
    if missed_if_absent or evaluated_at_utc > due_at_utc:
        return "incumplido"
    return "pendiente"
