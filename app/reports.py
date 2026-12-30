"""Read-only aggregate reports for operations."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, func, select

from app.auth import ACCESS_ERROR_RESPONSES, FORBIDDEN_CODE, ActiveIdentity
from app.database import get_database_url
from app.models import Ticket

router = APIRouter(prefix="/reports", tags=["reports"], responses=ACCESS_ERROR_RESPONSES)


class OpenTicketCount(BaseModel):
    level: int = Field(ge=1, le=3)
    count: int = Field(ge=0)


class UnexpectedReportQuery(BaseModel):
    type: Literal["extra_forbidden"]
    loc: tuple[Literal["query"]]
    msg: str


class ReportQueryValidationError(BaseModel):
    detail: list[UnexpectedReportQuery] = Field(min_length=1, max_length=1)


def require_operations_access(identity: ActiveIdentity) -> None:
    if identity.role != "operations":
        raise HTTPException(status_code=403, detail={"code": FORBIDDEN_CODE})


@router.get(
    "/open-tickets-by-level",
    dependencies=[Depends(require_operations_access)],
    responses={
        200: {
            "headers": {
                "Cache-Control": {"schema": {"type": "string", "const": "no-store"}},
            },
        },
        422: {
            "model": ReportQueryValidationError,
            "description": "This report does not accept query parameters.",
        },
    },
)
def open_tickets_by_level(
    request: Request,
    response: Response,
) -> Annotated[list[OpenTicketCount], Field(min_length=3, max_length=3)]:
    if request.query_params:
        raise RequestValidationError(
            [{"type": "extra_forbidden", "loc": ("query",), "msg": "Query parameters are not allowed"}]
        )

    response.headers["Cache-Control"] = "no-store"

    statement = (
        select(Ticket.level, func.count())
        .where(Ticket.status == "abierto")
        .group_by(Ticket.level)
    )
    engine = create_engine(
        get_database_url(),
        hide_parameters=True,
        isolation_level="READ COMMITTED",
        execution_options={"postgresql_readonly": True},
    )
    try:
        with engine.begin() as connection:
            counts = {level: count for level, count in connection.execute(statement)}
    finally:
        engine.dispose()

    return [OpenTicketCount(level=level, count=counts.get(level, 0)) for level in (1, 2, 3)]
