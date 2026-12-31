import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


def test_r10_migration_preserves_unknown_authors(fresh_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", fresh_database_url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    command.upgrade(config, "0006_ticket_sla_breaches")
    engine = create_engine(fresh_database_url)
    try:
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO clients (id) VALUES (10001)"))
            category = conn.scalar(text("INSERT INTO categories (name) VALUES ('Accesos') RETURNING id"))
            agent = conn.scalar(text(
                "INSERT INTO identities (username, password_hash, role, support_level) "
                "VALUES ('agente', 'unused', 'support', 2) RETURNING id"
            ))
            conn.execute(text(
                "INSERT INTO tickets (client_id, category_id, priority, description, assignee_id, "
                "first_response_text, first_response_at) VALUES "
                "(10001, :category, 'Alta', 'Anterior', :agent, 'Recibido', now()), "
                "(10001, :category, 'Alta', 'Pendiente', NULL, NULL, NULL)"
            ), {"category": category, "agent": agent})
            tickets = text("SELECT * FROM tickets ORDER BY id")
            before = conn.execute(tickets).mappings().all()

        command.upgrade(config, "0007_ticket_responses")
        with engine.begin() as conn:
            assert conn.execute(tickets).mappings().all() == [
                {**ticket, "first_response_author_id": None} for ticket in before
            ]
            assert conn.scalar(text("SELECT count(*) FROM ticket_responses")) == 0
            with pytest.raises(IntegrityError) as error, conn.begin_nested():
                conn.execute(text("UPDATE tickets SET first_response_author_id = :agent "
                                  "WHERE first_response_at IS NULL"), {"agent": agent})
            assert error.value.orig.diag.constraint_name == "ck_tickets_first_response_author"
    finally:
        engine.dispose()
