from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from auth_helpers import login_as
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool


@pytest.mark.parametrize(
    ("priority", "first_response_minutes", "resolution_hours"),
    [("Urgente", 15, 4), ("Alta", 60, 8), ("Media", 240, 24), ("Baja", 480, 72)],
)
def test_r1_ticket_creation_persists_both_deadlines(
    auth_context, valid_ticket_payload, priority, first_response_minutes, resolution_hours,
):
    client, engine = auth_context
    token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    response = client.post(
        "/tickets",
        headers={"Authorization": f"Bearer {token}"},
        json={**valid_ticket_payload, "priority": priority},
    )
    assert response.status_code == 201
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT * FROM tickets WHERE id = :id"), {"id": response.json()["id"]}
        ).mappings().one()

    created_at = datetime.fromisoformat(response.json()["created_at"])
    assert row["created_at"] == created_at
    assert row["first_response_due_at"] == created_at + timedelta(minutes=first_response_minutes)
    assert row["resolution_due_at"] == created_at + timedelta(hours=resolution_hours)


@pytest.mark.parametrize(
    ("priority", "created_utc", "first_response_utc", "resolution_utc"),
    [
        ("Alta", "2026-12-25T22:00:00.123456", "2026-12-25T23:00:00.123456",
         "2026-12-26T06:00:00.123456"),
        ("Media", "2026-03-07T22:00:00.123456", "2026-03-08T02:00:00.123456",
         "2026-03-08T22:00:00.123456"),
        ("Baja", "2026-10-30T22:00:00.123456", "2026-10-31T06:00:00.123456",
         "2026-11-02T22:00:00.123456"),
    ],
    ids=["weekend", "spring-forward", "fall-back"],
)
def test_r1_insert_uses_elapsed_time(
    isolated_engine, priority, created_utc, first_response_utc, resolution_utc,
):
    with isolated_engine.begin() as connection:
        connection.exec_driver_sql("SET LOCAL TIME ZONE 'America/New_York'")
        category_id = _insert_catalog(connection)
        row = connection.execute(
            text("""
                INSERT INTO tickets (client_id, category_id, priority, description, created_at)
                VALUES (10001, :category_id, :priority, 'Solicitud sintética', :created_at)
                RETURNING *
            """),
            {
                "category_id": category_id,
                "priority": priority,
                "created_at": datetime.fromisoformat(created_utc).replace(tzinfo=UTC),
            },
        ).mappings().one()

    assert row["first_response_due_at"] == datetime.fromisoformat(first_response_utc).replace(tzinfo=UTC)
    assert row["resolution_due_at"] == datetime.fromisoformat(resolution_utc).replace(tzinfo=UTC)


def test_r2_migration_backfills_existing_deadlines_and_preserves_rows(fresh_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", fresh_database_url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    previous_revision = "0004_ticket_closed_at"
    command.upgrade(config, previous_revision)
    engine = create_engine(fresh_database_url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            category_id = _insert_catalog(connection)
            original = connection.execute(
                text("""
                    INSERT INTO tickets (
                        client_id, category_id, priority, description, created_at, status,
                        receipt_acknowledged, first_response_text, first_response_at, closed_at
                    )
                    SELECT 10001, :category_id, sample.priority, 'Solicitud sintética',
                           :created_at, sample.status, sample.answered, sample.message,
                           CASE WHEN sample.answered THEN :answered_at END,
                           CASE WHEN sample.status = 'cerrado' THEN :closed_at END
                    FROM (VALUES
                        ('Urgente', 'abierto', false, NULL),
                        ('Alta', 'abierto', true, 'En revisión'),
                        ('Media', 'cerrado', false, NULL),
                        ('Baja', 'cerrado', true, 'Acceso restablecido')
                    ) AS sample(priority, status, answered, message)
                    RETURNING *
                """),
                {
                    "category_id": category_id,
                    "created_at": datetime(2026, 12, 25, 22, 0, 0, 123456, tzinfo=UTC),
                    "answered_at": datetime(2026, 12, 25, 22, 5, tzinfo=UTC),
                    "closed_at": datetime(2026, 12, 25, 22, 10, tzinfo=UTC),
                },
            ).mappings().all()
        expected_deadlines = {
            "Urgente": (timedelta(minutes=15), timedelta(hours=4)),
            "Alta": (timedelta(hours=1), timedelta(hours=8)),
            "Media": (timedelta(hours=4), timedelta(hours=24)),
            "Baja": (timedelta(hours=8), timedelta(hours=72)),
        }
        expected = []
        for row in original:
            first_response, resolution = expected_deadlines[row["priority"]]
            expected.append({
                **row,
                "first_response_due_at": row["created_at"] + first_response,
                "resolution_due_at": row["created_at"] + resolution,
            })

        command.upgrade(config, "0005_ticket_sla_deadlines")
        assert _all_tickets(engine) == expected

        command.downgrade(config, previous_revision)
        assert _all_tickets(engine) == original

        command.upgrade(config, "0005_ticket_sla_deadlines")
        assert _all_tickets(engine) == expected
    finally:
        engine.dispose()


def test_r2_migration_upgrades_empty_database(fresh_migrated_engine):
    with fresh_migrated_engine.connect() as connection:
        assert connection.execute(
            text("SELECT first_response_due_at, resolution_due_at FROM tickets")
        ).all() == []


def test_r3_ticket_updates_preserve_both_deadlines(auth_context, valid_ticket_payload):
    client, engine = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post("/tickets", headers=headers, json=valid_ticket_payload)
    assert response.status_code == 201
    ticket_id = response.json()["id"]

    original = _all_tickets(engine)[0]
    with engine.begin() as connection:
        updated = connection.execute(
            text("UPDATE tickets SET priority = 'Urgente', level = 2 WHERE id = :id RETURNING *"),
            {"id": ticket_id},
        ).mappings().one()
    assert updated["priority"] == "Urgente"
    assert updated["level"] == 2
    assert original["first_response_due_at"] == updated["first_response_due_at"]
    assert original["resolution_due_at"] == updated["resolution_due_at"]


def _all_tickets(engine):
    with engine.connect() as connection:
        return connection.execute(text("SELECT * FROM tickets ORDER BY id")).mappings().all()


def _insert_catalog(connection):
    connection.exec_driver_sql("INSERT INTO clients (id) VALUES (10001)")
    return connection.scalar(text("INSERT INTO categories (name) VALUES ('Accesos') RETURNING id"))
