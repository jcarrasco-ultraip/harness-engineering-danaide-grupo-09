"""Minimal FastAPI application and database readiness check for MDA-1."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import ArgumentError

from app.auth import InvalidCredentials, authenticate_and_create_session, session_ttl_seconds
from app.database import Database, get_database_url
from app.http import ConfidentialityMiddleware, INTERNAL_ERROR_RESPONSE, configure_http_logging
from app.reports import router as reports_router
from app.tickets import router as tickets_router
from app.sla_compliance_report import register_sla_compliance_report


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[dict[str, int | Database]]:
    configure_http_logging()
    database = Database()
    try:
        yield {"session_ttl_seconds": session_ttl_seconds(), "database": database}
    finally:
        database.close()


register_sla_compliance_report()
app = FastAPI(title="Mesa de Ayuda", lifespan=lifespan, responses={500: INTERNAL_ERROR_RESPONSE})
app.add_middleware(ConfidentialityMiddleware)
app.include_router(tickets_router)
app.include_router(reports_router)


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
def login(credentials: LoginRequest, request: Request) -> dict[str, str | int]:
    try:
        session = authenticate_and_create_session(
            request.state.database.engine(),
            credentials.username,
            credentials.password,
            expires_in=request.state.session_ttl_seconds,
        )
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


@app.get("/health/live")
def liveness() -> dict[str, str]:
    """Report that the API process can handle requests."""
    return {"status": "ok"}


@app.get("/health/ready")
def readiness() -> dict[str, str]:
    """Report readiness only when the configured PostgreSQL database responds."""
    try:
        database_url = get_database_url().set(drivername="postgresql")
        dsn = database_url.render_as_string(hide_password=False)
        with psycopg.connect(dsn, connect_timeout=2) as connection:
            connection.execute("SELECT 1")
    except (ArgumentError, RuntimeError, ValueError, psycopg.Error):
        raise HTTPException(
            status_code=503,
            detail={"code": "database_unavailable"},
        ) from None

    return {"status": "ready"}
