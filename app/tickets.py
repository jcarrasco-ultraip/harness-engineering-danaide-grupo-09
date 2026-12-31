"""Ticket creation, detail, list, and their shared authorization policy."""

import logging
import re
from collections import Counter
from datetime import UTC, datetime
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
)
from sqlalchemy import Engine, Select, case, func, select
from sqlalchemy.engine import Connection, Row
from sqlalchemy.exc import DBAPIError

from app import models
from app.auth import (
    ACCESS_ERROR_RESPONSES,
    FORBIDDEN_CODE,
    ActiveIdentity,
    AuthenticatedIdentity,
)
from app.catalogs import CATEGORY_NAMES, TICKET_PRIORITIES
from app.http import INTERNAL_ERROR_CODE
from app.http import coded_error_content as _coded_error_content
from app.models import Category, Client, Identity, Ticket
from app.sla import SlaStatus, evaluate_sla

logger = logging.getLogger(__name__)

_TICKET_NOT_FOUND = "ticket_not_found"
_TICKET_CREATION_FAILED = "ticket_creation_failed"
_TICKET_CLOSED = "ticket_closed"
_ASSIGNMENT_CONFLICT = "assignment_conflict"
_INVALID_LEVEL_TRANSITION = "invalid_level_transition"
_FIRST_RESPONSE_EXISTS = "first_response_exists"
_FIRST_RESPONSE_REQUIRED = "first_response_required"
_RECEIPT_MESSAGE = "Recibimos tu solicitud."
_MAX_BIGINT = 2**63 - 1
_DATE_FILTER_PATTERN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt ][0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9])"
)
_DATE_FILTER_FORMAT = (
    "Use YYYY-MM-DD and HH:MM, with optional seconds and up to six fractional digits. "
    "A time zone is required (Z or a numeric UTC offset)."
)
_SERVER_TICKET_FIELDS = {"id", "created_at", "status", "assignee_id", "level"}


router = APIRouter(
    prefix="/tickets",
    tags=["tickets"],
    responses=ACCESS_ERROR_RESPONSES,
)


def require_ticket_access(identity: ActiveIdentity) -> AuthenticatedIdentity:
    if identity.role not in {"client", "support"}:
        raise HTTPException(status_code=403, detail={"code": FORBIDDEN_CODE})
    return identity


TicketIdentity = Annotated[AuthenticatedIdentity, Depends(require_ticket_access)]


def _request_engine(request: Request, _identity: TicketIdentity) -> Engine:
    # Require access first, regardless of the order of parameters on the route.
    return request.state.database.engine()


RequestEngine = Annotated[Engine, Depends(_request_engine)]


def require_support_level(identity: TicketIdentity) -> int:
    if identity.role != "support" or identity.support_level is None:
        raise HTTPException(status_code=403, detail={"code": FORBIDDEN_CODE})
    return identity.support_level


SupportLevel = Annotated[int, Depends(require_support_level)]


class TicketCreationRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    client_id: int = Field(
        gt=0, description="Positive JSON integer without decimal or exponent notation."
    )
    category: str = Field(min_length=1, json_schema_extra={"enum": list(CATEGORY_NAMES)})
    priority: str = Field(min_length=1, json_schema_extra={"enum": list(TICKET_PRIORITIES)})
    description: str = Field(min_length=1, max_length=5000, description="UTF-8 text without NUL characters.")
    reporter_name: str = Field(min_length=1, description="Name of the person reporting this ticket.")
    reporter_contact: str = Field(min_length=1, description="Free-form contact information for this ticket.")

    @field_validator("category", "priority", "description", "reporter_name", "reporter_contact")
    @classmethod
    def require_nonblank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be blank")
        return value

    @field_validator("description", "reporter_name", "reporter_contact")
    @classmethod
    def reject_nul_character(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Text must not contain NUL characters")
        return value


class TicketFieldError(BaseModel):
    type: str
    loc: list[str | int]
    msg: str


class TicketCreationValidationError(BaseModel):
    detail: list[TicketFieldError]


class TicketResponse(BaseModel):
    id: int
    client_id: int
    category: str
    priority: str
    description: str
    created_at: datetime
    status: str
    assignee_id: int | None
    level: int

    @classmethod
    def from_row(cls, row: Row, *, category: str) -> "TicketResponse":
        return cls(
            id=row.id,
            client_id=row.client_id,
            category=category,
            priority=row.priority,
            description=row.description,
            created_at=row.created_at.astimezone(UTC),
            status=row.status,
            assignee_id=row.assignee_id,
            level=row.level,
        )


class TicketReadResponse(TicketResponse):
    first_response_breach_marked: bool
    resolution_breach_marked: bool

    @classmethod
    def from_row(cls, row: Row, *, category: str) -> "TicketReadResponse":
        ticket = TicketResponse.from_row(row, category=category)
        return cls(
            **ticket.model_dump(),
            first_response_breach_marked=row.first_response_breach_marked,
            resolution_breach_marked=row.resolution_breach_marked,
        )


AssigneeId = Annotated[int, Field(gt=0, le=_MAX_BIGINT)]


class AssignmentRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    expected_assignee_id: AssigneeId | None = Field(description="Observed assignee ID, or null if unassigned.")
    assignee_id: AssigneeId | None = Field(description="New support agent ID, or null to unassign.")


class AssignmentResponse(BaseModel):
    assignee_id: AssigneeId | None


class EscalationRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    target_level: int = Field(ge=2, le=3)


class EscalationResponse(BaseModel):
    level: int
    assignee_id: None


class FirstResponseRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    text: str

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Text must not be blank")
        if "\x00" in value:
            raise ValueError("Text must not contain NUL characters")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("Text must be valid UTF-8") from None
        return value


class FirstResponse(BaseModel):
    text: str
    registered_at: datetime


class RegisteredReply(FirstResponse):
    author_id: int


class SlaMetricResponse(BaseModel):
    due_at: datetime = Field(description="Original deadline in UTC.")
    status: SlaStatus = Field(description="Compliance status when the ticket was read.")


class TicketSlaResponse(BaseModel):
    first_response: SlaMetricResponse = Field(description="SLA for the first support response.")
    resolution: SlaMetricResponse = Field(description="SLA for ticket closure.")


class TicketDetailResponse(TicketReadResponse):
    reporter_name: str | None
    reporter_contact: str | None
    receipt_acknowledgment: str | None
    first_response: FirstResponse | None
    closed_at: datetime | None
    sla: TicketSlaResponse


TicketPage = Annotated[int, Field(ge=1)]
TicketPageSize = Annotated[int, Field(ge=1, le=100)]


class TicketListResponse(BaseModel):
    items: list[TicketReadResponse]
    page: TicketPage
    page_size: TicketPageSize
    total: int


async def read_ticket_creation(request: Request, _identity: TicketIdentity) -> object:
    """Parse JSON only after the ticket access check has succeeded."""
    return await _read_ticket_json(request)


async def _read_ticket_json(request: Request) -> object:
    try:
        return await request.json()
    except ValueError:
        # The JSON decoder also uses ValueError for integers above its digit limit.
        raise RequestValidationError(
            [{"type": "json_invalid", "loc": ("body",), "msg": "Body must be valid JSON"}]
        ) from None


async def _read_support_body[T: BaseModel](request: Request, model: type[T]) -> T:
    body = await _read_ticket_json(request)
    if isinstance(body, dict) and body.keys() - model.model_fields.keys():
        raise RequestValidationError(
            [{"type": "extra_forbidden", "loc": ("body",), "msg": "Unknown fields are not permitted"}]
        )
    try:
        return model.model_validate(body)
    except ValidationError as error:
        errors = error.errors(include_input=False, include_context=False, include_url=False)
        raise RequestValidationError([{**item, "loc": ("body", *item["loc"])} for item in errors]) from None


async def read_response_text(request: Request, _support_level: SupportLevel) -> FirstResponseRequest:
    return await _read_support_body(request, FirstResponseRequest)


async def read_escalation(request: Request, _support_level: SupportLevel) -> EscalationRequest:
    return await _read_support_body(request, EscalationRequest)


async def read_assignment(request: Request, _support_level: SupportLevel) -> AssignmentRequest:
    return await _read_support_body(request, AssignmentRequest)


def _validate_ticket_creation(
    connection: Connection, body: object, identity: AuthenticatedIdentity
) -> tuple[TicketCreationRequest, int]:
    has_unknown_fields = False
    if isinstance(body, dict):
        known_fields = TicketCreationRequest.model_fields.keys() | _SERVER_TICKET_FIELDS
        known_body = {field: value for field, value in body.items() if field in known_fields}
        # Unknown keys may contain private text or characters that cannot be serialized.
        has_unknown_fields = len(known_body) != len(body)
        body = known_body

    basic_errors = []
    try:
        payload = TicketCreationRequest.model_validate(body)
    except ValidationError as error:
        payload = None
        basic_errors = error.errors(include_input=False, include_context=False, include_url=False)

    if payload is not None and not has_unknown_fields:
        if identity.role == "client" and payload.client_id != identity.client_id:
            raise HTTPException(status_code=403, detail={"code": FORBIDDEN_CODE})

        category_id, reference_errors = _validate_ticket_references(
            connection,
            identity,
            client_id=payload.client_id,
            category=payload.category,
            priority=payload.priority,
        )
        if reference_errors:
            raise RequestValidationError(reference_errors)
        assert category_id is not None
        return payload, category_id

    errors = [{**item, "loc": ("body", *item["loc"])} for item in basic_errors]
    if has_unknown_fields:
        errors.append({"type": "extra_forbidden", "loc": ("body",), "msg": "Unknown fields are not permitted"})
    if isinstance(body, dict) and all(item["loc"] for item in basic_errors):
        invalid_fields = {item["loc"][0] for item in basic_errors}
        # The strict schema leaves fields that passed validation unchanged.
        valid_references = {
            field: body[field]
            for field in ("client_id", "category", "priority")
            if field in body and field not in invalid_fields
        }
        _, reference_errors = _validate_ticket_references(connection, identity, **valid_references)
        errors.extend(reference_errors)
    raise RequestValidationError(errors)


def _client_exists(connection: Connection, client_id: int) -> bool:
    if client_id > _MAX_BIGINT:
        return False
    return connection.scalar(select(Client.id).where(Client.id == client_id)) is not None


def _validate_ticket_references(
    connection: Connection,
    identity: AuthenticatedIdentity,
    *,
    client_id: int | None = None,
    category: str | None = None,
    priority: str | None = None,
) -> tuple[int | None, list[dict[str, object]]]:
    # Only support can check arbitrary client IDs.
    support_client_id = client_id if identity.role == "support" else None
    client_is_unknown = support_client_id is not None and not _client_exists(connection, support_client_id)

    category_id = None
    if category in CATEGORY_NAMES:
        stored_category = connection.execute(
            select(Category.id, Category.name).where(Category.name == category)
        ).one_or_none()
        if stored_category is not None and stored_category.name == category:
            category_id = stored_category.id

    invalid_fields: dict[str, str] = {}
    if client_is_unknown:
        invalid_fields["client_id"] = "Client does not exist"
    if category is not None and category_id is None:
        invalid_fields["category"] = "Category is not available in the initial catalog"
    if priority is not None and priority not in TICKET_PRIORITIES:
        invalid_fields["priority"] = "Priority is not in the ticket catalog"
    return category_id, [
        {"type": "value_error", "loc": ("body", field), "msg": message}
        for field, message in invalid_fields.items()
    ]


@router.post(
    "",
    status_code=201,
    responses={
        422: {"model": TicketCreationValidationError, "description": "Invalid ticket body."},
        500: {
            "description": "The creation transaction failed or an unexpected request failure occurred.",
            "content": _coded_error_content(_TICKET_CREATION_FAILED, INTERNAL_ERROR_CODE),
        },
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": TicketCreationRequest.model_json_schema()}},
        },
    },
)
def create_ticket(
    engine: RequestEngine,
    identity: TicketIdentity,
    body: Annotated[object, Depends(read_ticket_creation)],
) -> TicketResponse:
    try:
        with engine.begin() as connection:
            payload, category_id = _validate_ticket_creation(connection, body, identity)
            row = connection.execute(
                Ticket.__table__
                .insert()
                .values(
                    client_id=payload.client_id,
                    category_id=category_id,
                    priority=payload.priority,
                    description=payload.description,
                    reporter_name=payload.reporter_name,
                    reporter_contact=payload.reporter_contact,
                    receipt_acknowledged=True,
                )
                .returning(Ticket.__table__)
            ).one()
            ticket = TicketResponse.from_row(row, category=payload.category)
        return ticket
    except DBAPIError:
        # PostgreSQL errors can contain submitted values, even with hidden bind parameters.
        logger.error("Ticket creation transaction failed")
        raise HTTPException(status_code=500, detail={"code": _TICKET_CREATION_FAILED}) from None


def _decimal_digits(value: str, *, label: str) -> str:
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError(f"{label} must use decimal digits")
    return value.lstrip("0") or "0"


TicketId = Annotated[
    int,
    Path(gt=0, le=_MAX_BIGINT, description="Positive ticket ID written with decimal digits."),
    BeforeValidator(partial(_decimal_digits, label="Ticket ID")),
]


def _lock_open_ticket(connection: Connection, ticket_id: int, support_level: int) -> Row:
    ticket = connection.execute(
        select(Ticket.level, Ticket.status, Ticket.first_response_at, Ticket.assignee_id)
        .where(Ticket.id == ticket_id)
        .with_for_update()
    ).one_or_none()
    if ticket is None:
        raise HTTPException(status_code=404, detail={"code": _TICKET_NOT_FOUND})
    if support_level < ticket.level:
        raise HTTPException(status_code=403, detail={"code": FORBIDDEN_CODE})
    if ticket.status != "abierto":
        raise HTTPException(status_code=409, detail={"code": _TICKET_CLOSED})
    return ticket


@router.post(
    "/{id}/assign",
    responses={
        404: {"description": "Ticket not found.", "content": _coded_error_content(_TICKET_NOT_FOUND)},
        409: {
            "description": "The ticket is closed or its assignment has changed.",
            "content": _coded_error_content(_TICKET_CLOSED, _ASSIGNMENT_CONFLICT),
        },
        422: {"model": TicketCreationValidationError, "description": "Invalid assignment or ticket ID."},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": AssignmentRequest.model_json_schema()}},
        },
    },
)
def assign_ticket(
    engine: RequestEngine,
    support_level: SupportLevel,
    id: TicketId,
    payload: Annotated[AssignmentRequest, Depends(read_assignment)],
) -> AssignmentResponse:
    """Assign, reassign or unassign an open ticket if the observed assignment still matches."""
    with engine.begin() as connection:
        ticket = _lock_open_ticket(connection, id, support_level)
        if ticket.assignee_id != payload.expected_assignee_id:
            raise HTTPException(status_code=409, detail={"code": _ASSIGNMENT_CONFLICT})

        assignee_id = payload.assignee_id
        if assignee_id is not None:
            eligible = connection.scalar(
                select(Identity.id).where(
                    Identity.id == assignee_id,
                    Identity.role == "support",
                    Identity.support_level >= ticket.level,
                ).with_for_update(read=True)
            )
            if eligible is None:
                raise RequestValidationError([
                    {"type": "value_error", "loc": ("body", "assignee_id"), "msg": "Invalid assignee"}
                ])

        if ticket.assignee_id != assignee_id:
            assignee_id = connection.execute(
                Ticket.__table__.update()
                .where(Ticket.id == id)
                .values(assignee_id=assignee_id)
                .returning(Ticket.assignee_id)
            ).scalar_one()

    return AssignmentResponse(assignee_id=assignee_id)


@router.post(
    "/{id}/escalate",
    responses={
        404: {"description": "Ticket not found.", "content": _coded_error_content(_TICKET_NOT_FOUND)},
        409: {
            "description": "The ticket is closed or the target is not the next level.",
            "content": _coded_error_content(_TICKET_CLOSED, _INVALID_LEVEL_TRANSITION),
        },
        422: {"model": TicketCreationValidationError, "description": "Invalid escalation or ticket ID."},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": EscalationRequest.model_json_schema()}},
        },
    },
)
def escalate_ticket(
    engine: RequestEngine,
    support_level: SupportLevel,
    id: TicketId,
    payload: Annotated[EscalationRequest, Depends(read_escalation)],
) -> EscalationResponse:
    with engine.begin() as connection:
        ticket = _lock_open_ticket(connection, id, support_level)
        if payload.target_level != ticket.level + 1:
            raise HTTPException(status_code=409, detail={"code": _INVALID_LEVEL_TRANSITION})
        escalated = connection.execute(
            Ticket.__table__.update()
            .where(Ticket.id == id)
            .values(level=payload.target_level, assignee_id=None)
            .returning(Ticket.level, Ticket.assignee_id)
        ).one()

    return EscalationResponse(level=escalated.level, assignee_id=escalated.assignee_id)


class TicketClosure(BaseModel):
    status: str
    closed_at: datetime


@router.post(
    "/{id}/close",
    responses={
        404: {"description": "Ticket not found.", "content": _coded_error_content(_TICKET_NOT_FOUND)},
        409: {"description": "The ticket is already closed.", "content": _coded_error_content(_TICKET_CLOSED)},
        422: {"model": TicketCreationValidationError, "description": "Invalid ticket ID."},
    },
)
def close_ticket(engine: RequestEngine, support_level: SupportLevel, id: TicketId) -> TicketClosure:
    with engine.begin() as connection:
        _lock_open_ticket(connection, id, support_level)
        closed = connection.execute(
            Ticket.__table__.update()
            .where(Ticket.id == id)
            .values(
                status="cerrado", closed_at=func.clock_timestamp(),
                reporter_name=None, reporter_contact=None,
            )
            .returning(Ticket.status, Ticket.closed_at)
        ).one()

    return TicketClosure(status=closed.status, closed_at=closed.closed_at.astimezone(UTC))


_RESPONSE_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/json": {"schema": FirstResponseRequest.model_json_schema()}},
    },
}


@router.post(
    "/{id}/first-response",
    status_code=201,
    responses={
        404: {"description": "Ticket not found.", "content": _coded_error_content(_TICKET_NOT_FOUND)},
        409: {
            "description": "The ticket is closed or already has a first response.",
            "content": _coded_error_content(_TICKET_CLOSED, _FIRST_RESPONSE_EXISTS),
        },
        422: {"model": TicketCreationValidationError, "description": "Invalid first response or ticket ID."},
    },
    openapi_extra=_RESPONSE_BODY,
)
def register_first_response(
    identity: TicketIdentity,
    engine: RequestEngine,
    support_level: SupportLevel,
    id: TicketId,
    payload: Annotated[FirstResponseRequest, Depends(read_response_text)],
) -> FirstResponse:
    with engine.begin() as connection:
        ticket = _lock_open_ticket(connection, id, support_level)
        if ticket.first_response_at is not None:
            raise HTTPException(status_code=409, detail={"code": _FIRST_RESPONSE_EXISTS})

        registered_at = connection.execute(
            Ticket.__table__.update()
            .where(Ticket.id == id)
            .values(
                first_response_text=payload.text,
                first_response_at=func.clock_timestamp(),
                first_response_author_id=identity.identity_id,
            )
            .returning(Ticket.first_response_at)
        ).scalar_one()

    return FirstResponse(text=payload.text, registered_at=registered_at.astimezone(UTC))


@router.post(
    "/{id}/responses",
    status_code=201,
    responses={
        404: {"description": "Ticket not found.", "content": _coded_error_content(_TICKET_NOT_FOUND)},
        409: {
            "description": "The ticket is closed or has no first response.",
            "content": _coded_error_content(_TICKET_CLOSED, _FIRST_RESPONSE_REQUIRED),
        },
        422: {"model": TicketCreationValidationError, "description": "Invalid response or ticket ID."},
    },
    openapi_extra=_RESPONSE_BODY,
)
def register_reply(
    identity: TicketIdentity,
    engine: RequestEngine,
    support_level: SupportLevel,
    id: TicketId,
    payload: Annotated[FirstResponseRequest, Depends(read_response_text)],
) -> RegisteredReply:
    with engine.begin() as connection:
        ticket = _lock_open_ticket(connection, id, support_level)
        if ticket.first_response_at is None:
            raise HTTPException(status_code=409, detail={"code": _FIRST_RESPONSE_REQUIRED})

        replies = models.TicketResponse.__table__
        saved = connection.execute(
            replies.insert()
            .values(ticket_id=id, author_id=identity.identity_id, text=payload.text, registered_at=func.clock_timestamp())
            .returning(replies.c.text, replies.c.registered_at, replies.c.author_id)
        ).one()

    return RegisteredReply(text=saved.text, registered_at=saved.registered_at.astimezone(UTC), author_id=saved.author_id)


class TicketListPagination(BaseModel):
    page: Annotated[
        TicketPage, BeforeValidator(partial(_decimal_digits, label="Page"))
    ] = Field(default=1, description="Page number written with decimal digits.")
    page_size: Annotated[
        TicketPageSize, BeforeValidator(partial(_decimal_digits, label="Page size"))
    ] = Field(default=20, description="Page size written with decimal digits.")


def _decimal_client_filter_id(value: str) -> int:
    digits = _decimal_digits(value, label="Client ID")
    # An ID with more digits than bigint cannot match any stored client.
    if len(digits) > len(str(_MAX_BIGINT)):
        return _MAX_BIGINT + 1
    return int(digits)


_TICKET_WITH_CATEGORY = select(
    Ticket.id,
    Ticket.client_id,
    Category.name.label("category"),
    Ticket.priority,
    Ticket.description,
    Ticket.created_at,
    Ticket.status,
    Ticket.assignee_id,
    Ticket.level,
    Ticket.first_response_breach_marked,
    Ticket.resolution_breach_marked,
).join(Category, Category.id == Ticket.category_id)


_TICKET_SORT_COLUMNS = {
    "created_at": Ticket.created_at,
    "priority": case(
        {priority: rank for rank, priority in enumerate(TICKET_PRIORITIES, start=1)},
        value=Ticket.priority,
    ),
}
_TICKET_SORT_DIRECTIONS = ("asc", "desc")
_TICKET_BREACH_COLUMNS = {
    "first_response_breach_marked": Ticket.first_response_breach_marked,
    "resolution_breach_marked": Ticket.resolution_breach_marked,
}
_TICKET_BREACH_VALUES = {"true": True, "false": False}
_CLIENT_FILTER_ID = TypeAdapter(
    Annotated[
        int | None,
        Field(gt=0, title="Client Id", description="Positive client ID written with decimal digits."),
        BeforeValidator(_decimal_client_filter_id),
    ]
)


class TicketListFilters(BaseModel):
    category: str | None = Field(default=None, json_schema_extra={"enum": list(CATEGORY_NAMES)})
    priority: str | None = Field(default=None, json_schema_extra={"enum": list(TICKET_PRIORITIES)})
    created_from: str | None = Field(default=None, description=f"Inclusive start. {_DATE_FILTER_FORMAT}")
    created_to: str | None = Field(default=None, description=f"Inclusive end. {_DATE_FILTER_FORMAT}")
    sort_by: str = Field(
        default="created_at",
        description="Primary sort field. Ties are ordered by ascending ticket ID.",
        json_schema_extra={"enum": list(_TICKET_SORT_COLUMNS)},
    )
    sort_direction: str = Field(
        default="desc", json_schema_extra={"enum": list(_TICKET_SORT_DIRECTIONS)}
    )


_TICKET_LIST_QUERY_SCHEMAS = {
    "client_id": _CLIENT_FILTER_ID.json_schema(),
    **TicketListFilters.model_json_schema()["properties"],
    **TicketListPagination.model_json_schema()["properties"],
    **{
        name: {"type": "string", "enum": list(_TICKET_BREACH_VALUES)}
        for name in _TICKET_BREACH_COLUMNS
    },
}


def _scope_ticket_query(statement: Select, identity: AuthenticatedIdentity) -> Select:
    if identity.role == "client":
        return statement.where(Ticket.client_id == identity.client_id)
    return statement


def _query_field_error(field: str, message: str) -> dict[str, object]:
    return {"type": "value_error", "loc": ("query", field), "msg": message}


def _require_client_filter_access(identity: AuthenticatedIdentity, client_id: int | None) -> None:
    if identity.role == "client" and client_id is not None and client_id != identity.client_id:
        raise HTTPException(status_code=403, detail={"code": FORBIDDEN_CODE})


def _list_client_reference_error(connection: Connection, client_id: int) -> dict[str, object] | None:
    if not _client_exists(connection, client_id):
        return _query_field_error("client_id", "Client does not exist")
    return None


def _check_client_filter_with_invalid_query(
    engine: Engine, identity: AuthenticatedIdentity, value: str
) -> dict[str, object] | None:
    try:
        client_id = _decimal_client_filter_id(value)
    except ValueError:
        return None
    if client_id <= 0:
        return None

    _require_client_filter_access(identity, client_id)
    if identity.role != "support":
        return None

    with engine.connect() as connection:
        return _list_client_reference_error(connection, client_id)


def _read_ticket_list_parameters(
    request: Request, identity: AuthenticatedIdentity, engine: Engine
) -> tuple[dict[str, str], list[dict[str, object]], bool]:
    """Keep only single occurrences for value validation."""
    occurrences = Counter(name for name, _ in request.query_params.multi_items())
    has_mark_filter = any(name in occurrences for name in _TICKET_BREACH_COLUMNS)
    values = {}
    errors = []
    for name, count in occurrences.items():
        if name not in _TICKET_LIST_QUERY_SCHEMAS:
            errors.append(_query_field_error(name, "Unknown query parameter"))
        elif count > 1:
            errors.append(_query_field_error(name, "Query parameter may only occur once"))
        else:
            values[name] = request.query_params[name]

    # Preserve the earlier shape-error handling for requests without mark filters.
    if errors and not has_mark_filter:
        if "client_id" in values:
            client_error = _check_client_filter_with_invalid_query(engine, identity, values["client_id"])
            if client_error is not None:
                errors.append(client_error)
        raise RequestValidationError(errors)

    return values, errors, has_mark_filter


def _parse_ticket_list_client_id(value: str | None) -> tuple[int | None, list[dict[str, object]]]:
    if value is None:
        return None, []
    try:
        return _CLIENT_FILTER_ID.validate_python(value), []
    except ValidationError as error:
        return None, [
            {**item, "loc": ("query", "client_id", *item["loc"])}
            for item in error.errors(include_input=False, include_context=False, include_url=False)
        ]


def _parse_ticket_list_pagination(
    parameters: dict[str, str],
) -> tuple[TicketListPagination | None, list[dict[str, object]]]:
    values = {
        field: parameters[field]
        for field in TicketListPagination.model_fields
        if field in parameters
    }
    try:
        return TicketListPagination.model_validate(values), []
    except ValidationError as error:
        return None, [
            {**item, "loc": ("query", *item["loc"])}
            for item in error.errors(include_input=False, include_context=False, include_url=False)
        ]


def _apply_ticket_breach_filters(
    statement: Select, parameters: dict[str, str]
) -> tuple[Select, list[dict[str, object]]]:
    errors = []
    for name, column in _TICKET_BREACH_COLUMNS.items():
        if name not in parameters:
            continue
        value = parameters[name]
        if value in _TICKET_BREACH_VALUES:
            statement = statement.where(column == _TICKET_BREACH_VALUES[value])
        else:
            errors.append(_query_field_error(name, "Breach mark must be true or false"))
    return statement, errors


def _apply_ticket_filters_and_order(
    statement: Select,
    *,
    category: str | None,
    priority: str | None,
    created_from: str | None,
    created_to: str | None,
    sort_by: str,
    sort_direction: str,
) -> tuple[Select | None, list[dict[str, object]]]:
    errors = []
    for field, value, catalog, column in (
        ("category", category, CATEGORY_NAMES, Category.name),
        ("priority", priority, TICKET_PRIORITIES, Ticket.priority),
    ):
        if value is None:
            continue
        if value in catalog:
            statement = statement.where(column == value)
        else:
            errors.append(_query_field_error(field, "Value is not in the ticket catalog"))

    dates = {}
    for field, value in (("created_from", created_from), ("created_to", created_to)):
        if value is None:
            continue
        try:
            if _DATE_FILTER_PATTERN.fullmatch(value) is None:
                raise ValueError
            dates[field] = datetime.fromisoformat(value.replace("z", "Z")).astimezone(UTC)
        except (ValueError, OverflowError):
            errors.append(_query_field_error(field, _DATE_FILTER_FORMAT))

    lower, upper = dates.get("created_from"), dates.get("created_to")
    if lower is not None and upper is not None and lower > upper:
        message = "The creation date range must be in chronological order"
        errors.extend(_query_field_error(field, message) for field in ("created_from", "created_to"))

    if sort_by not in _TICKET_SORT_COLUMNS:
        errors.append(_query_field_error("sort_by", "Sort field must be created_at or priority"))
    if sort_direction not in _TICKET_SORT_DIRECTIONS:
        errors.append(_query_field_error("sort_direction", "Sort direction must be asc or desc"))
    if errors:
        return None, errors

    if lower is not None:
        statement = statement.where(Ticket.created_at >= lower)
    if upper is not None:
        statement = statement.where(Ticket.created_at <= upper)

    column = _TICKET_SORT_COLUMNS[sort_by]
    primary_order = column.asc() if sort_direction == "asc" else column.desc()
    return statement.order_by(primary_order, Ticket.id.asc()), []


@router.get(
    "",
    responses={422: {"model": TicketCreationValidationError, "description": "Invalid ticket query parameters."}},
    openapi_extra={
        "parameters": [
            {
                "name": name,
                "in": "query",
                "required": False,
                **(
                    {"description": schema["description"]}
                    if "description" in schema and name not in TicketListPagination.model_fields
                    else {}
                ),
                "schema": schema,
            }
            for name, schema in _TICKET_LIST_QUERY_SCHEMAS.items()
        ],
    },
)
def list_tickets(engine: RequestEngine, request: Request, identity: TicketIdentity) -> TicketListResponse:
    parameters, shape_errors, has_mark_filter = _read_ticket_list_parameters(request, identity, engine)
    client_id, client_errors = _parse_ticket_list_client_id(parameters.get("client_id"))
    if client_errors and not has_mark_filter:
        raise RequestValidationError(client_errors)
    _require_client_filter_access(identity, client_id)

    statement = _scope_ticket_query(_TICKET_WITH_CATEGORY, identity)
    reader = engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
    with reader.begin() as connection:
        client_error = None
        if identity.role == "support" and client_id is not None:
            client_error = _list_client_reference_error(connection, client_id)
            statement = statement.where(Ticket.client_id == client_id)
        statement, breach_errors = _apply_ticket_breach_filters(statement, parameters)
        filters = TicketListFilters.model_validate(parameters)
        statement, filter_errors = _apply_ticket_filters_and_order(statement, **filters.model_dump())
        pagination, pagination_errors = _parse_ticket_list_pagination(parameters)
        errors = [*shape_errors, *client_errors, *breach_errors, *filter_errors, *pagination_errors]
        if client_error is not None:
            errors.insert(0, client_error)
        if errors:
            raise RequestValidationError(errors)
        assert statement is not None and pagination is not None
        total = connection.execute(
            select(func.count()).select_from(statement.order_by(None).subquery())
        ).scalar_one()
        offset = (pagination.page - 1) * pagination.page_size
        items = []
        # Out-of-range pages also include offsets larger than PostgreSQL bigint.
        if offset < total:
            items = [
                TicketReadResponse.from_row(row, category=row.category)
                for row in connection.execute(
                    statement.limit(pagination.page_size).offset(offset)
                )
            ]

    return TicketListResponse(
        items=items,
        page=pagination.page,
        page_size=pagination.page_size,
        total=total,
    )


@router.get(
    "/{id}",
    responses={
        404: {
            "description": "No ticket with that ID is visible to the authenticated identity.",
            "content": _coded_error_content(_TICKET_NOT_FOUND),
        },
        422: {"model": TicketCreationValidationError, "description": "Invalid ticket ID."},
    },
)
def get_ticket(
    engine: RequestEngine,
    identity: TicketIdentity,
    id: TicketId,
) -> TicketDetailResponse:
    statement = _TICKET_WITH_CATEGORY.add_columns(
        Ticket.reporter_name,
        Ticket.reporter_contact,
        Ticket.receipt_acknowledged,
        Ticket.first_response_text,
        Ticket.first_response_at,
        Ticket.closed_at,
        Ticket.first_response_due_at,
        Ticket.resolution_due_at,
        func.statement_timestamp().label("evaluated_at"),
    ).where(Ticket.id == id)
    with engine.connect() as connection:
        row = connection.execute(_scope_ticket_query(statement, identity)).one_or_none()

    if row is None:
        raise HTTPException(status_code=404, detail={"code": _TICKET_NOT_FOUND})
    ticket = TicketReadResponse.from_row(row, category=row.category)
    first_response = None
    if row.first_response_at is not None:
        first_response = FirstResponse(
            text=row.first_response_text, registered_at=row.first_response_at.astimezone(UTC),
        )
    sla = evaluate_sla(
        first_response_due_at=row.first_response_due_at,
        resolution_due_at=row.resolution_due_at,
        first_response_at=row.first_response_at,
        closed_at=row.closed_at,
        is_closed=row.status == "cerrado",
        evaluated_at=row.evaluated_at,
    )
    return TicketDetailResponse(
        **ticket.model_dump(),
        reporter_name=row.reporter_name,
        reporter_contact=row.reporter_contact,
        receipt_acknowledgment=_RECEIPT_MESSAGE if row.receipt_acknowledged else None,
        first_response=first_response,
        closed_at=row.closed_at.astimezone(UTC) if row.closed_at is not None else None,
        sla=TicketSlaResponse(
            first_response=SlaMetricResponse(
                due_at=row.first_response_due_at.astimezone(UTC), status=sla.first_response,
            ),
            resolution=SlaMetricResponse(
                due_at=row.resolution_due_at.astimezone(UTC), status=sla.resolution,
            ),
        ),
    )


class SupportHistoryItem(FirstResponse):
    author_id: int | None


class SupportHistory(BaseModel):
    items: list[SupportHistoryItem]


class ClientHistory(BaseModel):
    items: list[FirstResponse]


@router.get(
    "/{id}/responses",
    responses={
        404: {
            "description": "No ticket with that ID is visible to the authenticated identity.",
            "content": _coded_error_content(_TICKET_NOT_FOUND),
        },
        422: {"model": TicketCreationValidationError, "description": "Invalid ticket ID."},
    },
)
def get_response_history(
    engine: RequestEngine,
    identity: TicketIdentity,
    id: TicketId,
) -> SupportHistory | ClientHistory:
    """Return support responses in chronological order. Only support can see author IDs."""
    reply = models.TicketResponse
    statement = (
        select(
            Ticket.first_response_text, Ticket.first_response_at, Ticket.first_response_author_id,
            reply.text, reply.registered_at, reply.author_id,
        )
        .select_from(Ticket)
        .outerjoin(reply, reply.ticket_id == Ticket.id)
        .where(Ticket.id == id)
        .order_by(reply.registered_at, reply.id)
    )
    with engine.connect() as connection:
        rows = connection.execute(_scope_ticket_query(statement, identity)).all()

    if not rows:
        raise HTTPException(status_code=404, detail={"code": _TICKET_NOT_FOUND})

    # MDA-8 stores the first response on the ticket, repeated by the outer join.
    ticket = rows[0]
    messages = []
    if ticket.first_response_at is not None:
        messages.append((ticket.first_response_text, ticket.first_response_at, ticket.first_response_author_id))
        messages.extend((row.text, row.registered_at, row.author_id) for row in rows if row.registered_at is not None)

    if identity.role == "support":
        return SupportHistory(items=[
            SupportHistoryItem(text=text, registered_at=at.astimezone(UTC), author_id=author)
            for text, at, author in messages
        ])
    return ClientHistory(items=[
        FirstResponse(text=text, registered_at=at.astimezone(UTC)) for text, at, _ in messages
    ])
