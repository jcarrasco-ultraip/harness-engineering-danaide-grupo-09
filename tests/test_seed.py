from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier, BrokenBarrierError

import pytest
from sqlalchemy import Select, event, select
from sqlalchemy.engine import Engine

from app.models import Category, Client, Identity
from app.seed import CLIENT_IDS, SEED_IDENTITIES, seed_initial_data


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_PASSWORDS = {
    "MDA_SEED_PASSWORD_CLIENT_10001": "synthetic-client-10001-password",
    "MDA_SEED_PASSWORD_CLIENT_10002": "synthetic-client-10002-password",
    "MDA_SEED_PASSWORD_SUPPORT": "synthetic-support-password",
    "MDA_SEED_PASSWORD_OPERATIONS": "synthetic-operations-password",
}
EXPECTED_CATEGORIES = {
    "Accesos",
    "Conectividad",
    "Aplicaciones",
    "Equipamiento",
}


@pytest.fixture
def seeded_database(isolated_engine: Engine) -> tuple[Engine, dict[str, str]]:
    seed_environment = os.environ.copy()
    seed_environment.update(SYNTHETIC_PASSWORDS)
    _run_seed(seed_environment)
    return isolated_engine, seed_environment


def test_r1_seed_populates_two_isolated_clients_agent_and_operations(
    seeded_database: tuple[Engine, dict[str, str]],
) -> None:
    engine, _ = seeded_database
    with engine.connect() as connection:
        client_ids = set(connection.scalars(select(Client.id)))
        identities = connection.execute(
            select(
                Identity.role,
                Identity.client_id,
                Identity.support_level,
            )
        ).mappings().all()

    assert client_ids == {10001, 10002}
    assert Counter(identity["role"] for identity in identities) == {
        "client": 2,
        "support": 1,
        "operations": 1,
    }
    client_identities = [item for item in identities if item["role"] == "client"]
    assert {item["client_id"] for item in client_identities} == client_ids
    assert all(item["support_level"] is None for item in client_identities)
    support = next(item for item in identities if item["role"] == "support")
    assert support["client_id"] is None
    assert support["support_level"] in {1, 2, 3}
    operations = next(item for item in identities if item["role"] == "operations")
    assert operations["client_id"] is None
    assert operations["support_level"] is None


def test_r9_seed_populates_the_specified_category_catalog(
    seeded_database: tuple[Engine, dict[str, str]],
) -> None:
    engine, _ = seeded_database
    with engine.connect() as connection:
        categories = set(connection.scalars(select(Category.name)))

    assert categories == EXPECTED_CATEGORIES


def test_seed_is_idempotent_and_preserves_ids_and_counts(
    seeded_database: tuple[Engine, dict[str, str]],
) -> None:
    engine, seed_environment = seeded_database
    first_snapshot = _seed_snapshot(engine)

    _run_seed(seed_environment)

    assert _seed_snapshot(engine) == first_snapshot


def test_seed_succeeds_twice_when_run_concurrently(fresh_migrated_engine: Engine) -> None:
    first_client_read = Barrier(2)

    @event.listens_for(fresh_migrated_engine, "after_cursor_execute")
    def synchronize_client_reads(
        connection, cursor, statement, parameters, context, executemany
    ):
        query = getattr(context.compiled, "statement", None)
        if isinstance(query, Select) and Client.__table__ in query.get_final_froms():
            try:
                # If both transactions can read before writing, make them see the same state.
                first_client_read.wait(timeout=3)
            except BrokenBarrierError:
                # A serialized seed allows only one of these reads at a time.
                pass

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            executions = [
                executor.submit(seed_initial_data, fresh_migrated_engine, SYNTHETIC_PASSWORDS)
                for _ in range(2)
            ]
            for execution in executions:
                execution.result(timeout=20)
    finally:
        event.remove(fresh_migrated_engine, "after_cursor_execute", synchronize_client_reads)

    with fresh_migrated_engine.connect() as connection:
        assert sorted(connection.scalars(select(Client.id))) == sorted(CLIENT_IDS)
        assert sorted(connection.scalars(select(Category.name))) == sorted(EXPECTED_CATEGORIES)
        assert sorted(connection.scalars(select(Identity.username))) == sorted(
            identity.username for identity in SEED_IDENTITIES
        )


def test_r1_seeded_password_hashes_are_argon2id_and_verifiable(
    seeded_database: tuple[Engine, dict[str, str]],
) -> None:
    from argon2 import PasswordHasher

    engine, _ = seeded_database
    expected_passwords = {
        ("client", 10001): SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10001"],
        ("client", 10002): SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_CLIENT_10002"],
        ("support", None): SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_SUPPORT"],
        ("operations", None): SYNTHETIC_PASSWORDS["MDA_SEED_PASSWORD_OPERATIONS"],
    }

    with engine.connect() as connection:
        identities = connection.execute(
            select(Identity.role, Identity.client_id, Identity.password_hash)
        ).mappings().all()

    hasher = PasswordHasher()
    for identity in identities:
        password = expected_passwords[(identity["role"], identity["client_id"])]
        assert identity["password_hash"] != password
        assert identity["password_hash"].startswith("$argon2id$")
        assert hasher.verify(identity["password_hash"], password)


def _seed_snapshot(engine: Engine) -> tuple[tuple, tuple, tuple]:
    with engine.connect() as connection:
        clients = tuple(sorted(connection.scalars(select(Client.id)).all()))
        categories = tuple(
            sorted(connection.execute(select(Category.id, Category.name)).all())
        )
        identities = tuple(
            sorted(
                connection.execute(
                    select(
                        Identity.id,
                        Identity.username,
                        Identity.role,
                        Identity.client_id,
                        Identity.support_level,
                    )
                ).all()
            )
        )
    return clients, categories, identities


def _run_seed(environment: dict[str, str]) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.seed"],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, (
        f"Seed command exited {result.returncode}.\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
