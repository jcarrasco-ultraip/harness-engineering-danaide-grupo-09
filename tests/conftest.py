from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine, URL
from sqlalchemy.pool import NullPool

from app.database import get_database_url


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    engine = create_engine(get_database_url())
    existing_tables = inspect(engine).get_table_names(schema="public")
    assert not existing_tables, (
        "The PostgreSQL test database must be empty before the migration test; "
        "run `docker compose --profile test down` and retry."
    )

    command.upgrade(Config("alembic.ini"), "head")
    yield engine
    engine.dispose()


@pytest.fixture
def isolated_engine(request: pytest.FixtureRequest) -> Iterator[Engine]:
    """Give each persistence test an empty database and remove its rows afterward."""
    database_name = get_database_url().database
    _require_test_database(database_name)

    engine: Engine = request.getfixturevalue("migrated_engine")
    _clear_test_data(engine)
    try:
        yield engine
    finally:
        _clear_test_data(engine)


def _require_test_database(database_name: str | None) -> None:
    if not database_name or not database_name.endswith("_test"):
        raise RuntimeError(
            "isolated_engine may only clean a database whose name ends in '_test'"
        )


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
