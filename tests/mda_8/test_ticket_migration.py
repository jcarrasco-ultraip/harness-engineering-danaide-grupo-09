from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.config import Config
from auth_helpers import login_as
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

from app.models import Category, Client, Ticket


def test_r11_migration_preserves_ticket_created_before_automatic_receipts(
    fresh_database_url, monkeypatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", fresh_database_url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    command.upgrade(config, "0002_require_support_level")
    engine = create_engine(fresh_database_url, poolclass=NullPool)
    ticket_by_id = text("SELECT * FROM tickets WHERE id = :ticket_id")

    with engine.begin() as connection:
        connection.execute(Client.__table__.insert().values(id=10001))
        category_id = connection.scalar(
            Category.__table__.insert().values(name="Accesos").returning(Category.id)
        )
        ticket_id = connection.scalar(
            Ticket.__table__.insert().values(
                client_id=10001,
                category_id=category_id,
                priority="Media",
                description="Ticket sintético anterior a los acuses automáticos.",
            ).returning(Ticket.id)
        )
        previous_ticket = connection.execute(ticket_by_id, {"ticket_id": ticket_id}).mappings().one()

    command.upgrade(config, "head")

    with engine.connect() as connection:
        migrated_ticket = connection.execute(ticket_by_id, {"ticket_id": ticket_id}).mappings().one()

    assert {column: migrated_ticket[column] for column in previous_ticket} == dict(previous_ticket)
    assert migrated_ticket["receipt_acknowledged"] is False
    assert migrated_ticket["first_response_text"] is None
    assert migrated_ticket["first_response_at"] is None


def test_r11_ticket_creation_records_receipt_without_first_response(auth_context, valid_ticket_payload) -> None:
    client, engine = auth_context
    token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")

    response = client.post(
        "/tickets", headers={"Authorization": f"Bearer {token}"}, json=valid_ticket_payload,
    )

    assert response.status_code == 201
    with engine.connect() as connection:
        ticket = connection.execute(
            select(Ticket.__table__).where(Ticket.id == response.json()["id"])
        ).mappings().one()

    assert ticket["receipt_acknowledged"] is True
    assert ticket["first_response_text"] is None
    assert ticket["first_response_at"] is None


@pytest.mark.parametrize(
    "incomplete_response",
    [
        {"first_response_text": "Estamos revisando el acceso."},
        {"first_response_at": datetime(2026, 12, 24, 13, 30, tzinfo=UTC)},
    ],
    ids=["text-without-date", "date-without-text"],
)
def test_migration_rejects_incomplete_first_response(isolated_engine, incomplete_response) -> None:
    with isolated_engine.begin() as connection:
        connection.execute(Client.__table__.insert().values(id=10001))
        category_id = connection.scalar(
            Category.__table__.insert().values(name="Accesos").returning(Category.id)
        )

    with pytest.raises(IntegrityError) as error, isolated_engine.begin() as connection:
        connection.execute(
            Ticket.__table__.insert().values(
                client_id=10001,
                category_id=category_id,
                priority="Media",
                description="Ticket sintético para verificar la primera respuesta.",
                **incomplete_response,
            )
        )

    assert error.value.orig.diag.constraint_name == "ck_tickets_first_response_pair"
