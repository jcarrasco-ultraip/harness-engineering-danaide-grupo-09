"""Load the synthetic identities, clients and categories for local use."""

from collections.abc import Mapping
from dataclasses import dataclass
import os

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import Engine, create_engine, func, select, update

from app.catalogs import CATEGORY_NAMES
from app.database import get_database_url
from app.models import Category, Client, Identity


CLIENT_IDS = (10001, 10002)
SEED_LOCK_ID = 0x4D444153454544  # MDASEED


@dataclass(frozen=True)
class SeedIdentity:
    username: str
    role: str
    client_id: int | None
    support_level: int | None
    password_environment_name: str


SEED_IDENTITIES = (
    SeedIdentity(
        username="cliente-10001",
        role="client",
        client_id=10001,
        support_level=None,
        password_environment_name="MDA_SEED_PASSWORD_CLIENT_10001",
    ),
    SeedIdentity(
        username="cliente-10002",
        role="client",
        client_id=10002,
        support_level=None,
        password_environment_name="MDA_SEED_PASSWORD_CLIENT_10002",
    ),
    SeedIdentity(
        username="soporte-demo",
        role="support",
        client_id=None,
        support_level=1,
        password_environment_name="MDA_SEED_PASSWORD_SUPPORT",
    ),
    SeedIdentity(
        username="operaciones-demo",
        role="operations",
        client_id=None,
        support_level=None,
        password_environment_name="MDA_SEED_PASSWORD_OPERATIONS",
    ),
)


def seed_initial_data(engine: Engine, passwords: Mapping[str, str]) -> None:
    """Insert the synthetic seed data once, preserving existing row IDs."""
    hasher = PasswordHasher()
    client_table = Client.__table__
    category_table = Category.__table__
    identity_table = Identity.__table__

    # Read the previous seed's committed rows after acquiring the transaction lock.
    with engine.execution_options(isolation_level="READ COMMITTED").begin() as connection:
        connection.execute(select(func.pg_advisory_xact_lock(SEED_LOCK_ID)))
        existing_client_ids = set(connection.scalars(select(client_table.c.id)))
        for client_id in CLIENT_IDS:
            if client_id not in existing_client_ids:
                connection.execute(client_table.insert().values(id=client_id))

        existing_category_names = set(
            connection.scalars(select(category_table.c.name))
        )
        for category_name in CATEGORY_NAMES:
            if category_name not in existing_category_names:
                connection.execute(category_table.insert().values(name=category_name))

        for seed_identity in SEED_IDENTITIES:
            password = passwords[seed_identity.password_environment_name]
            existing_identity = connection.execute(
                select(identity_table).where(
                    identity_table.c.username == seed_identity.username
                )
            ).mappings().one_or_none()

            if existing_identity is None:
                connection.execute(
                    identity_table.insert().values(
                        username=seed_identity.username,
                        password_hash=hasher.hash(password),
                        role=seed_identity.role,
                        client_id=seed_identity.client_id,
                        support_level=seed_identity.support_level,
                    )
                )
                continue

            expected_association = (
                seed_identity.role,
                seed_identity.client_id,
                seed_identity.support_level,
            )
            existing_association = (
                existing_identity["role"],
                existing_identity["client_id"],
                existing_identity["support_level"],
            )
            if existing_association != expected_association:
                raise ValueError(
                    f"Seed identity {seed_identity.username!r} has a conflicting association"
                )

            try:
                password_matches = hasher.verify(
                    existing_identity["password_hash"], password
                )
            except VerificationError:
                password_matches = False

            if not password_matches:
                connection.execute(
                    update(identity_table)
                    .where(identity_table.c.id == existing_identity["id"])
                    .values(password_hash=hasher.hash(password))
                )


def _passwords_from_environment() -> dict[str, str]:
    password_names = {
        identity.password_environment_name for identity in SEED_IDENTITIES
    }
    passwords = {name: os.environ.get(name, "") for name in password_names}
    missing = sorted(name for name, password in passwords.items() if not password)
    if missing:
        raise ValueError(
            "Set non-empty synthetic seed passwords in environment variables: "
            + ", ".join(missing)
        )
    return passwords


def main() -> None:
    passwords = _passwords_from_environment()
    engine = create_engine(get_database_url())
    try:
        seed_initial_data(engine, passwords)
    finally:
        engine.dispose()
    print("Synthetic seed data is ready.")


if __name__ == "__main__":
    main()
