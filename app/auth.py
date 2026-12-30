"""Authentication and opaque session creation for seeded identities."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import os
import re
import secrets
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import create_engine, select

from app.database import get_database_url
from app.http import coded_error_content
from app.models import Identity, Session


SESSION_TTL_ENV = "MDA_SESSION_TTL_SECONDS"
DEFAULT_SESSION_TTL_SECONDS = 3600
FORBIDDEN_CODE = "forbidden"
_AUTHENTICATION_REQUIRED = "authentication_required"
_BEARER_CHALLENGE = "Bearer"
ACCESS_ERROR_RESPONSES = {
    401: {
        "description": "An active Bearer session is required.",
        "headers": {
            "WWW-Authenticate": {"schema": {"type": "string", "const": _BEARER_CHALLENGE}},
        },
        "content": coded_error_content(_AUTHENTICATION_REQUIRED),
    },
    403: {
        "description": "The authenticated identity is forbidden from this operation.",
        "content": coded_error_content(FORBIDDEN_CODE),
    },
}
_bearer = HTTPBearer(scheme_name="TicketBearer", auto_error=False)
_password_hasher = PasswordHasher()
_dummy_password_hash = _password_hasher.hash(secrets.token_urlsafe(32))


class InvalidCredentials(Exception):
    """Raised when a username/password pair cannot be authenticated."""


@dataclass(frozen=True)
class LoginSession:
    access_token: str
    expires_in: int


@dataclass(frozen=True)
class AuthenticatedIdentity:
    identity_id: int
    role: str
    client_id: int | None
    support_level: int | None = None


def _hash_session_token(access_token: str) -> str:
    return hashlib.sha256(access_token.encode("utf-8")).hexdigest()


def authenticate_and_create_session(
    username: str, password: str, *, expires_in: int
) -> LoginSession:
    """Authenticate a seeded identity and persist a hashed opaque token."""
    engine = create_engine(get_database_url(), hide_parameters=True)
    try:
        with engine.connect() as connection:
            identity = connection.execute(
                select(Identity.__table__).where(
                    Identity.username == username
                )
            ).mappings().one_or_none()

        stored_password_hash = (
            identity["password_hash"] if identity is not None else _dummy_password_hash
        )
        try:
            password_matches = _password_hasher.verify(stored_password_hash, password)
        except VerificationError:
            password_matches = False

        if identity is None or not password_matches:
            raise InvalidCredentials

        access_token = secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
        with engine.begin() as connection:
            connection.execute(
                Session.__table__.insert().values(
                    identity_id=identity["id"],
                    token_hash=_hash_session_token(access_token),
                    expires_at=expires_at,
                )
            )

        return LoginSession(access_token=access_token, expires_in=expires_in)
    finally:
        engine.dispose()


def find_active_session_identity(access_token: str) -> AuthenticatedIdentity | None:
    """Resolve identity from an unexpired session without modifying it."""
    engine = create_engine(get_database_url(), hide_parameters=True)
    try:
        with engine.connect() as connection:
            identity = connection.execute(
                select(Identity.id, Identity.role, Identity.client_id, Identity.support_level, Session.expires_at)
                .join(Session, Session.identity_id == Identity.id)
                .where(Session.token_hash == _hash_session_token(access_token))
            ).one_or_none()
    finally:
        engine.dispose()

    if identity is None or identity.expires_at <= datetime.now(UTC):
        return None
    return AuthenticatedIdentity(
        identity_id=identity.id,
        role=identity.role,
        client_id=identity.client_id,
        support_level=identity.support_level,
    )


def require_active_session(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthenticatedIdentity:
    identity = None
    if credentials is not None:
        token = credentials.credentials.lstrip(" ")
        if re.fullmatch(r"[A-Za-z0-9_-]+", token):
            identity = find_active_session_identity(token)

    if identity is None:
        raise HTTPException(
            status_code=401,
            detail={"code": _AUTHENTICATION_REQUIRED},
            headers={"WWW-Authenticate": _BEARER_CHALLENGE},
        )
    return identity


ActiveIdentity = Annotated[AuthenticatedIdentity, Depends(require_active_session)]


def session_ttl_seconds() -> int:
    """Read and validate the session lifetime before serving requests."""
    configured_ttl = os.environ.get(
        SESSION_TTL_ENV,
        str(DEFAULT_SESSION_TTL_SECONDS),
    )
    try:
        expires_in = int(configured_ttl)
    except ValueError:
        raise RuntimeError(f"{SESSION_TTL_ENV} must be a positive integer") from None

    if expires_in <= 0:
        raise RuntimeError(f"{SESSION_TTL_ENV} must be a positive integer")

    try:
        datetime.now(UTC) + timedelta(seconds=expires_in)
    except OverflowError:
        raise RuntimeError(f"{SESSION_TTL_ENV} exceeds the supported expiration range") from None

    return expires_in
