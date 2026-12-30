"""Database URL helpers shared by SQLAlchemy and Alembic."""

import os
from threading import Lock

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL, make_url


def get_database_url() -> URL:
    """Return the configured PostgreSQL URL with the psycopg 3 driver."""
    raw_url = os.environ.get("DATABASE_URL")
    if not raw_url:
        raise RuntimeError("DATABASE_URL must be configured")

    url = make_url(raw_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    elif url.drivername != "postgresql+psycopg":
        raise ValueError("DATABASE_URL must use PostgreSQL with psycopg")

    return url


class Database:
    """Own one pool per API lifespan, without connecting during liveness checks."""

    def __init__(self) -> None:
        self._engine: Engine | None = None
        self._lock = Lock()

    def engine(self) -> Engine:
        with self._lock:
            if self._engine is None:
                self._engine = create_engine(get_database_url(), hide_parameters=True, pool_pre_ping=True)
            return self._engine

    def close(self) -> None:
        with self._lock:
            if self._engine is not None:
                self._engine.dispose()
                self._engine = None
