from collections.abc import Iterator
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from auth_helpers import SYNTHETIC_PASSWORDS
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine, URL
from sqlalchemy.pool import NullPool

from app.database import get_database_url
from app.main import app


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    database_url = get_database_url()
    _require_test_database(database_url.database)
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            connected_database = connection.exec_driver_sql("SELECT current_database()").scalar_one()
            _require_test_database(connected_database)
            existing_tables = inspect(connection).get_table_names(schema="public")
        assert not existing_tables, (
            "The PostgreSQL test database must be empty before the migration test; "
            "run `docker compose --project-name mesa-ayuda-test --profile test down` and retry."
        )

        command.upgrade(Config("alembic.ini"), "head")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def isolated_engine(migrated_engine: Engine) -> Iterator[Engine]:
    """Give each persistence test an empty database and remove its rows afterward."""
    _clear_test_data(migrated_engine)
    try:
        yield migrated_engine
    finally:
        _clear_test_data(migrated_engine)


@pytest.fixture
def seeded_auth_engine(isolated_engine: Engine) -> Engine:
    result = subprocess.run(
        [sys.executable, "-m", "app.seed"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, **SYNTHETIC_PASSWORDS},
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, (
        f"Seed command exited {result.returncode}.\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    return isolated_engine


@pytest.fixture
def auth_context(
    seeded_auth_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, Engine]]:
    monkeypatch.delenv("MDA_SESSION_TTL_SECONDS", raising=False)
    with TestClient(app) as client:
        yield client, seeded_auth_engine


@pytest.fixture
def valid_ticket_payload() -> dict[str, int | str]:
    return {
        "client_id": 10001,
        "category": "Accesos",
        "priority": "Alta",
        "description": "synthetic-request-description",
    }


def _require_test_database(database_name: str | None) -> None:
    if not database_name or not database_name.endswith("_test"):
        raise RuntimeError("Tests require a database whose name ends in '_test'")


def _clear_test_data(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "TRUNCATE TABLE sessions, tickets, identities, categories, clients "
            "RESTART IDENTITY CASCADE"
        )


@pytest.fixture
def fresh_database_url() -> Iterator[URL]:
    source_url = get_database_url()
    database_name = f"mda_{uuid4().hex}_test"
    engine = create_engine(source_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)

    with engine.connect() as connection:
        connection.exec_driver_sql(f"CREATE DATABASE {database_name}")
        try:
            yield source_url.set(database=database_name)
        finally:
            connection.exec_driver_sql(f"DROP DATABASE {database_name}")


@pytest.fixture
def fresh_migrated_engine(
    fresh_database_url: URL, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Engine]:
    with monkeypatch.context() as environment:
        environment.setenv(
            "DATABASE_URL", fresh_database_url.render_as_string(hide_password=False)
        )
        command.upgrade(Config("alembic.ini"), "head")

    engine = create_engine(fresh_database_url)
    try:
        yield engine
    finally:
        engine.dispose()
