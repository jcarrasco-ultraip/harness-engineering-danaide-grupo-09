import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool


@pytest.fixture
def migrated_legacy_ticket(fresh_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", fresh_database_url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    command.upgrade(config, "0002_require_support_level")
    engine = create_engine(fresh_database_url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO clients (id) VALUES (10001)"))
            category_id = connection.scalar(
                text("INSERT INTO categories (name) VALUES ('Accesos') RETURNING id")
            )
            previous_ticket = connection.execute(
                text(
                    "INSERT INTO tickets (client_id, category_id, priority, description) "
                    "VALUES (10001, :category_id, 'Media', :description) RETURNING *"
                ),
                {
                    "category_id": category_id,
                    "description": "Ticket sintético anterior a los acuses automáticos.",
                },
            ).mappings().one()

        command.upgrade(config, "0003_ticket_first_response")
        yield engine, previous_ticket
    finally:
        engine.dispose()


@pytest.fixture
def legacy_ticket_at_head(migrated_legacy_ticket):
    command.upgrade(Config("alembic.ini"), "head")
    return migrated_legacy_ticket
