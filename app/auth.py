"""Authentication and opaque session creation for seeded identities."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import os
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import create_engine, select

from app.database import get_database_url
from app.models import Identity, Session


SESSION_TTL_ENV = "MDA_SESSION_TTL_SECONDS"
DEFAULT_SESSION_TTL_SECONDS = 3600
_password_hasher = PasswordHasher()
_dummy_password_hash = _password_hasher.hash(secrets.token_urlsafe(32))
_bearer_scheme = HTTPBearer(auto_error=False)


class InvalidCredentials(Exception):
    """Raised when a username/password pair cannot be authenticated."""


@dataclass(frozen=True)
class LoginSession:
    access_token: str
    expires_in: int


@dataclass(frozen=True)
class AuthenticatedIdentity:
    id: int
    role: str
    client_id: int | None


def get_authenticated_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedIdentity:
    """Resolve a current Bearer token to its persisted identity."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise _authentication_required()

    token_hash = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
    engine = create_engine(get_database_url())
    try:
        with engine.connect() as connection:
            identity = connection.execute(
                select(Identity.id, Identity.role, Identity.client_id)
                .join(Session, Session.identity_id == Identity.id)
                .where(
                    Session.token_hash == token_hash,
                    Session.expires_at > datetime.now(UTC),
                )
            ).mappings().one_or_none()
    finally:
        engine.dispose()

    if identity is None:
        raise _authentication_required()

    return AuthenticatedIdentity(
        id=identity["id"],
        role=identity["role"],
        client_id=identity["client_id"],
    )


def require_ticket_access(
    identity: AuthenticatedIdentity = Depends(get_authenticated_identity),
) -> AuthenticatedIdentity:
    """Allow only client and support identities to reach ticket operations."""
    if identity.role not in {"client", "support"}:
        raise HTTPException(status_code=403, detail={"code": "forbidden"})
    return identity


def _authentication_required() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={"code": "authentication_required"},
        headers={"WWW-Authenticate": "Bearer"},
    )


def authenticate_and_create_session(username: str, password: str) -> LoginSession:
    """Authenticate a seeded identity and persist a hashed opaque token."""
    expires_in = _session_ttl_seconds()
    engine = create_engine(get_database_url())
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
        token_hash = hashlib.sha256(access_token.encode("utf-8")).hexdigest()
        expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
        with engine.begin() as connection:
            connection.execute(
                Session.__table__.insert().values(
                    identity_id=identity["id"],
                    token_hash=token_hash,
                    expires_at=expires_at,
                )
            )

        return LoginSession(access_token=access_token, expires_in=expires_in)
    finally:
        engine.dispose()


def _session_ttl_seconds() -> int:
    configured_ttl = os.environ.get(
        SESSION_TTL_ENV,
        str(DEFAULT_SESSION_TTL_SECONDS),
    )
    try:
        expires_in = int(configured_ttl)
    except ValueError as error:
        raise RuntimeError(f"{SESSION_TTL_ENV} must be a positive integer") from error

    if expires_in <= 0:
        raise RuntimeError(f"{SESSION_TTL_ENV} must be a positive integer")
    return expires_in
