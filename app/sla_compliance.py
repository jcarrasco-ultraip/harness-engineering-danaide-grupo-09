"""Aggregate evaluated SLA states for first response and resolution."""

from collections import Counter
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from typing import TypedDict

from app.sla import SlaEvaluation, SlaStatus


class SlaMetricSummary(TypedDict):
    met: int
    breached: int
    pending: int
    denominator: int
    compliance_percentage: float | None


class SlaComplianceSummary(TypedDict):
    first_response: SlaMetricSummary
    resolution: SlaMetricSummary


def summarize_sla_evaluations(evaluations: Iterable[SlaEvaluation]) -> SlaComplianceSummary:
    first_response: Counter[SlaStatus] = Counter()
    resolution: Counter[SlaStatus] = Counter()
    for evaluation in evaluations:
        first_response[evaluation.first_response] += 1
        resolution[evaluation.resolution] += 1

    return {
        "first_response": _summarize_metric(first_response),
        "resolution": _summarize_metric(resolution),
    }


def _summarize_metric(counts: Counter[SlaStatus]) -> SlaMetricSummary:
    met = counts["cumplido"]
    breached = counts["incumplido"]
    denominator = met + breached
    percentage = None
    if denominator:
        rate = Decimal(100 * met) / denominator
        percentage = float(rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return {
        "met": met,
        "breached": breached,
        "pending": counts["pendiente"],
        "denominator": denominator,
        "compliance_percentage": percentage,
    }
