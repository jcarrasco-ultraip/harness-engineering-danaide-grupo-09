"""Operations report for historical SLA compliance."""

import re
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import QueryParams

from app.reports import require_operations_access
from app.reports import router as reports_router
from app.sla_compliance import SlaComplianceSummary, summarize_sla_evaluations
from app.sla_history import read_sla_evaluations

_PERIOD_FIELDS = ("created_from", "created_to")
_DATE_FORMAT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_router = APIRouter()


class SlaMetricReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    met: int = Field(ge=0)
    breached: int = Field(ge=0)
    pending: int = Field(ge=0)
    denominator: int = Field(ge=0)
    compliance_percentage: float | None = Field(ge=0, le=100)


class SlaComplianceReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_response: SlaMetricReport
    resolution: SlaMetricReport


class PeriodValidationDetail(BaseModel):
    type: Literal["value_error"]
    loc: tuple[Literal["query"]]
    msg: Literal["Invalid report period"]


class PeriodValidationError(BaseModel):
    detail: list[PeriodValidationDetail] = Field(min_length=1, max_length=1)


def _invalid_period() -> RequestValidationError:
    return RequestValidationError(
        [{"type": "value_error", "loc": ("query",), "msg": "Invalid report period"}]
    )


def _parse_period(params: QueryParams) -> tuple[date, date]:
    if set(params) != set(_PERIOD_FIELDS) or len(params.multi_items()) != len(_PERIOD_FIELDS):
        raise _invalid_period()
    start_text, end_text = (params[name] for name in _PERIOD_FIELDS)
    if not (_DATE_FORMAT.fullmatch(start_text) and _DATE_FORMAT.fullmatch(end_text)):
        raise _invalid_period()
    try:
        first_day = date.fromisoformat(start_text)
        last_day = date.fromisoformat(end_text)
    except ValueError:
        raise _invalid_period() from None

    today = datetime.now(UTC).date()
    if not first_day <= last_day < today:
        raise _invalid_period()
    return first_day, last_day


@_router.get(
    "/sla-compliance",
    dependencies=[Depends(require_operations_access)],
    response_model=SlaComplianceReport,
    responses={
        200: {"headers": {"Cache-Control": {"schema": {"type": "string", "const": "no-store"}}}},
        422: {"model": PeriodValidationError, "description": "A completed UTC date range is required."},
    },
    # Raw query validation runs after authorization and can reject duplicates.
    openapi_extra={
        "parameters": [
            {
                "name": name,
                "in": "query",
                "required": True,
                "description": "Inclusive UTC calendar date in YYYY-MM-DD format.",
                "schema": {"type": "string", "format": "date"},
            }
            for name in _PERIOD_FIELDS
        ]
    },
)
def sla_compliance(request: Request, response: Response) -> SlaComplianceSummary:
    first_day, last_day = _parse_period(request.query_params)
    engine = request.state.database.engine()
    with read_sla_evaluations(engine, first_day=first_day, last_day=last_day) as evaluations:
        summary = summarize_sla_evaluations(evaluations)
    response.headers["Cache-Control"] = "no-store"
    return summary


def register_sla_compliance_report() -> None:
    """Mount SLA compliance on the shared operations reports router."""
    reports_router.include_router(_router)
