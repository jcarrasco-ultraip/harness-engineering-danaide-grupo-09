from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from auth_helpers import (
    SYNTHETIC_PASSWORDS,
    SYNTHETIC_REPORTER,
    session_for,
    session_headers,
)
from fastapi.testclient import TestClient
from sqlalchemy import Table, create_engine, event, inspect, select
from sqlalchemy.engine import URL, Connection, Engine
from sqlalchemy.pool import NullPool

from app.database import get_database_url
from app.main import app
from app.models import Category, Client, Identity
from app.seed import seed_initial_data


@contextmanager
def _temporary_database() -> Iterator[URL]:
    source_url = get_database_url()
    _require_test_database(source_url.database)
    database_name = f"mda_{uuid4().hex}_test"
    engine = create_engine(source_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        with engine.connect() as connection:
            _require_test_database(connection.exec_driver_sql("SELECT current_database()").scalar_one())
            connection.exec_driver_sql(f"CREATE DATABASE {database_name}")
            try:
                yield source_url.set(database=database_name)
            finally:
                connection.exec_driver_sql(f"DROP DATABASE {database_name}")
    finally:
        engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def worker_database(request: pytest.FixtureRequest) -> Iterator[None]:
    # Nested, serial pytest invocations must keep their explicitly supplied URL.
    if not hasattr(request.config, "workerinput"):
        yield
        return
    with _temporary_database() as url, pytest.MonkeyPatch.context() as environment:
        environment.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        yield


@pytest.fixture(scope="session")
def migrated_engine(worker_database) -> Iterator[Engine]:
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
    try:
        yield migrated_engine
    finally:
        _clear_test_data(migrated_engine)


@pytest.fixture
def db_connection(migrated_engine: Engine) -> Iterator[Connection]:
    """Rollback is enough for SQL-only cases that never need another connection."""
    with migrated_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture(scope="session")
def seed_rows(migrated_engine: Engine) -> dict[Table, list[dict]]:
    """Run the real seed once. Keep only data, never a shared mutable database."""
    seed_initial_data(migrated_engine, SYNTHETIC_PASSWORDS)
    try:
        rows = {}
        with migrated_engine.connect() as connection:
            for table in (Client.__table__, Category.__table__, Identity.__table__):
                # Let PostgreSQL allocate generated IDs after each RESTART IDENTITY.
                columns = [column for column in table.c if column.identity is None]
                result = connection.execute(select(*columns).order_by(table.c.id))
                rows[table] = [dict(row) for row in result.mappings()]
        return rows
    finally:
        _clear_test_data(migrated_engine)


@pytest.fixture
def seeded_auth_engine(seed_rows: dict[Table, list[dict]], isolated_engine: Engine) -> Engine:
    with isolated_engine.begin() as connection:
        for table, rows in seed_rows.items():
            connection.execute(table.insert(), rows)
    return isolated_engine


@pytest.fixture
def agents(seeded_auth_engine: Engine) -> dict[str, int]:
    with seeded_auth_engine.begin() as connection:
        connection.execute(Identity.__table__.insert(), [
            {"username": name, "role": "support", "support_level": level, "password_hash": "unused"}
            for name, level in (("nivel-dos", 2), ("nivel-tres", 3))
        ])
        return dict(connection.execute(select(Identity.username, Identity.id)).all())


@pytest.fixture
def client_headers(seeded_auth_engine: Engine) -> dict[str, str]:
    return session_for(seeded_auth_engine, "cliente-10001")


@pytest.fixture
def support_id(seeded_auth_engine: Engine) -> int:
    with seeded_auth_engine.connect() as connection:
        return connection.execute(select(Identity.id).where(Identity.username == "soporte-demo")).scalar_one()


@pytest.fixture
def support_headers(seeded_auth_engine: Engine) -> dict[str, str]:
    return session_for(seeded_auth_engine, "soporte-demo")


@pytest.fixture
def ticket_sessions(auth_context):
    client, engine = auth_context
    return client, engine, session_headers(engine, ("cliente-10001", "cliente-10002", "soporte-demo"))


@pytest.fixture
def auth_context(
    seeded_auth_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, Engine]]:
    monkeypatch.delenv("MDA_SESSION_TTL_SECONDS", raising=False)
    with TestClient(app) as client:
        yield client, seeded_auth_engine


@pytest.fixture
def list_sql_queries():
    queries = []

    def record_list_queries(_connection, _cursor, statement, *_args):
        if "FROM tickets" in statement or "FROM clients" in statement:
            queries.append(statement)

    event.listen(Engine, "before_cursor_execute", record_list_queries)
    try:
        yield queries
    finally:
        event.remove(Engine, "before_cursor_execute", record_list_queries)


@pytest.fixture
def valid_ticket_payload() -> dict[str, int | str]:
    return {
        "client_id": 10001,
        "category": "Accesos",
        "priority": "Alta",
        "description": "synthetic-request-description",
        **SYNTHETIC_REPORTER,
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
    with _temporary_database() as url:
        yield url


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
