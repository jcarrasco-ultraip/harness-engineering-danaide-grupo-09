from datetime import UTC, datetime
from io import StringIO
import os
import subprocess
import sys

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg.errors import CheckViolation
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.pool import NullPool

from app.models import Category, Client, Identity, Session, Ticket


def test_initial_migration_creates_expected_tables(migrated_engine) -> None:
    inspector = inspect(migrated_engine)

    assert set(inspector.get_table_names(schema="public")) == {
        "alembic_version",
        "categories",
        "clients",
        "identities",
        "sessions",
        "tickets",
    }


def test_models_match_the_migrated_schema(migrated_engine) -> None:
    command.check(Config("alembic.ini"))


def test_initial_migration_creates_foreign_keys_and_unique_constraints(
    migrated_engine,
) -> None:
    inspector = inspect(migrated_engine)

    identity_foreign_keys = {
        (tuple(key["constrained_columns"]), key["referred_table"])
        for key in inspector.get_foreign_keys("identities")
    }
    session_foreign_keys = {
        (tuple(key["constrained_columns"]), key["referred_table"])
        for key in inspector.get_foreign_keys("sessions")
    }
    ticket_foreign_keys = {
        (tuple(key["constrained_columns"]), key["referred_table"])
        for key in inspector.get_foreign_keys("tickets")
    }

    assert identity_foreign_keys == {(('client_id',), "clients")}
    assert session_foreign_keys == {(('identity_id',), "identities")}
    assert ticket_foreign_keys == {
        (('client_id',), "clients"),
        (('category_id',), "categories"),
        (('assignee_id',), "identities"),
    }

    assert {tuple(key["column_names"]) for key in inspector.get_unique_constraints("identities")} == {
        ("username",)
    }
    assert {tuple(key["column_names"]) for key in inspector.get_unique_constraints("categories")} == {
        ("name",)
    }
    assert {tuple(key["column_names"]) for key in inspector.get_unique_constraints("sessions")} == {
        ("token_hash",)
    }


def test_r10_r11_ticket_defaults_are_generated_by_postgres(isolated_engine) -> None:
    with isolated_engine.begin() as connection:
        connection.execute(Client.__table__.insert().values(id=10001))
        category_id = connection.execute(
            Category.__table__
            .insert()
            .values(name="Accesos")
            .returning(Category.id)
        ).scalar_one()
        ticket = connection.execute(
            Ticket.__table__
            .insert()
            .values(
                client_id=10001,
                category_id=category_id,
                priority="Media",
                description="Solicitud sintética para el test de esquema.",
            )
            .returning(
                Ticket.id,
                Ticket.created_at,
                Ticket.status,
                Ticket.assignee_id,
                Ticket.level,
            )
        ).mappings().one()

    assert ticket["id"] > 0
    assert isinstance(ticket["created_at"], datetime)
    assert ticket["created_at"].tzinfo is not None
    assert ticket["status"] == "abierto"
    assert ticket["assignee_id"] is None
    assert ticket["level"] == 1


def test_r9_missing_ticket_references_are_rejected_and_level_range_is_enforced(
    isolated_engine,
) -> None:
    with isolated_engine.begin() as connection:
        connection.execute(Client.__table__.insert().values(id=10002))
        category_id = connection.execute(
            Category.__table__
            .insert()
            .values(name="Conectividad")
            .returning(Category.id)
        ).scalar_one()

    invalid_tickets = [
        {
            "client_id": 999999,
            "category_id": category_id,
            "priority": "Media",
            "description": "Referencia de cliente inexistente.",
        },
        {
            "client_id": 10002,
            "category_id": 999999,
            "priority": "Media",
            "description": "Referencia de categoría inexistente.",
        },
        {
            "client_id": 10002,
            "category_id": category_id,
            "priority": "Media",
            "description": "Nivel fuera de rango.",
            "level": 0,
        },
        {
            "client_id": 10002,
            "category_id": category_id,
            "priority": "Media",
            "description": "Nivel fuera de rango.",
            "level": 4,
        },
    ]

    for values in invalid_tickets:
        with pytest.raises(IntegrityError):
            with isolated_engine.begin() as connection:
                connection.execute(Ticket.__table__.insert().values(**values))


def test_identity_category_and_session_keys_are_unique(isolated_engine) -> None:
    with isolated_engine.begin() as connection:
        connection.execute(
            Identity.__table__
            .insert()
            .values(username="ops-t02", password_hash="synthetic-hash", role="operations")
        )
        connection.execute(
            Category.__table__.insert().values(name="Aplicaciones")
        )

    with pytest.raises(IntegrityError):
        with isolated_engine.begin() as connection:
            connection.execute(
                Identity.__table__
                .insert()
                .values(username="ops-t02", password_hash="another-hash", role="operations")
            )

    with pytest.raises(IntegrityError):
        with isolated_engine.begin() as connection:
            connection.execute(Category.__table__.insert().values(name="Aplicaciones"))

    with isolated_engine.begin() as connection:
        identity_id = connection.execute(
            Identity.__table__
            .select()
            .with_only_columns(Identity.id)
            .where(Identity.username == "ops-t02")
        ).scalar_one()
        session_values = {
            "identity_id": identity_id,
            "token_hash": "a" * 64,
            "expires_at": datetime.now(UTC),
        }
        connection.execute(Session.__table__.insert().values(**session_values))

    with pytest.raises(IntegrityError):
        with isolated_engine.begin() as connection:
            connection.execute(Session.__table__.insert().values(**session_values))


def test_support_identity_requires_support_level(isolated_engine) -> None:
    with pytest.raises(IntegrityError):
        with isolated_engine.begin() as connection:
            connection.execute(
                Identity.__table__
                .insert()
                .values(
                    username="support-without-level",
                    password_hash="synthetic-hash",
                    role="support",
                    client_id=None,
                    support_level=None,
                )
            )


def test_support_identity_requires_a_level(fresh_migrated_engine: Engine) -> None:
    support_identity = Identity.__table__.insert().values(
        role="support", password_hash="synthetic-test-hash"
    )

    with fresh_migrated_engine.begin() as connection:
        level = connection.scalar(
            support_identity.values(username="support-with-level", support_level=1).returning(
                Identity.support_level
            )
        )
        assert level == 1

    with pytest.raises(IntegrityError) as error:
        with fresh_migrated_engine.begin() as connection:
            connection.execute(
                support_identity.values(username="support-without-level", support_level=None)
            )

    assert isinstance(error.value.orig, CheckViolation)
    assert error.value.orig.diag.constraint_name == "ck_identities_role_association"


def test_offline_migrations_generate_sql_that_postgres_can_apply(fresh_database_url: URL) -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    command.upgrade(config, "head", sql=True)

    engine = create_engine(fresh_database_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with engine.connect() as connection:
        connection.exec_driver_sql(output.getvalue())
        applied_revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
    assert applied_revision == ScriptDirectory.from_config(config).get_current_head()


@pytest.mark.parametrize("support_level", [2, None], ids=["valid-level", "missing-level"])
def test_support_level_upgrade_checks_existing_identities(
    fresh_database_url: URL, monkeypatch: pytest.MonkeyPatch, support_level: int | None
) -> None:
    monkeypatch.setenv("DATABASE_URL", fresh_database_url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    command.upgrade(config, "0001_initial_schema")
    engine = create_engine(fresh_database_url, poolclass=NullPool)
    with engine.begin() as connection:
        identity_id = connection.scalar(
            Identity.__table__
            .insert()
            .values(
                username="legacy-support",
                password_hash="synthetic-hash",
                role="support",
                support_level=support_level,
            )
            .returning(Identity.id)
        )

    if support_level is None:
        with pytest.raises(
            (DBAPIError, RuntimeError), match=rf"support identities have NULL values \(ids: {identity_id}\)"
        ):
            command.upgrade(config, "0002_require_support_level")
        expected_revision = "0001_initial_schema"
    else:
        command.upgrade(config, "0002_require_support_level")
        expected_revision = "0002_require_support_level"

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == expected_revision
        assert connection.execute(
            Identity.__table__
            .select()
            .with_only_columns(Identity.support_level)
            .where(Identity.id == identity_id)
        ).scalar_one() == support_level


def test_migration_can_run_after_seed(
    fresh_database_url: URL,
    pytestconfig: pytest.Config,
) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--tb=line",
            "tests/test_seed.py::test_r1_seed_populates_two_isolated_clients_agent_and_operations",
            "tests/test_initial_migration.py::test_r10_r11_ticket_defaults_are_generated_by_postgres",
        ],
        cwd=pytestconfig.rootpath,
        env={
            **os.environ,
            "DATABASE_URL": fresh_database_url.render_as_string(hide_password=False),
        },
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
