"""Database URL helpers shared by SQLAlchemy and Alembic."""

import os

from sqlalchemy.engine import URL, make_url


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
