"""Minimal FastAPI application and database readiness check for MDA-1."""

import os
from typing import NoReturn

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.auth import (
    AuthenticatedIdentity,
    InvalidCredentials,
    authenticate_and_create_session,
    require_ticket_access,
)

app = FastAPI(title="Mesa de Ayuda")


@app.exception_handler(RequestValidationError)
def request_validation_error(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Return validation details without echoing submitted values."""
    safe_errors = [
        {key: error[key] for key in ("type", "loc", "msg") if key in error}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": safe_errors})


class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/auth/login")
def login(request: LoginRequest) -> dict[str, str | int]:
    try:
        session = authenticate_and_create_session(request.username, request.password)
    except InvalidCredentials:
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_credentials"},
        ) from None

    return {
        "access_token": session.access_token,
        "token_type": "Bearer",
        "expires_in": session.expires_in,
    }


@app.post("/tickets")
def create_ticket(
    _identity: AuthenticatedIdentity = Depends(require_ticket_access),
) -> None:
    _ticket_operation_not_implemented()


@app.get("/tickets/{ticket_id}")
def get_ticket(
    ticket_id: str,
    _identity: AuthenticatedIdentity = Depends(require_ticket_access),
) -> None:
    _ticket_operation_not_implemented()


@app.get("/tickets")
def list_tickets(
    _identity: AuthenticatedIdentity = Depends(require_ticket_access),
) -> None:
    _ticket_operation_not_implemented()


def _ticket_operation_not_implemented() -> NoReturn:
    raise HTTPException(
        status_code=501,
        detail={"code": "ticket_operation_not_implemented"},
    )


@app.get("/health/live")
def liveness() -> dict[str, str]:
    """Report that the API process can handle requests."""
    return {"status": "ok"}


@app.get("/health/ready")
def readiness() -> dict[str, str]:
    """Report readiness only when the configured PostgreSQL database responds."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise HTTPException(
            status_code=503,
            detail={"code": "database_unavailable"},
        )

    try:
        with psycopg.connect(database_url, connect_timeout=2) as connection:
            connection.execute("SELECT 1")
    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail={"code": "database_unavailable"},
        ) from None

    return {"status": "ready"}
