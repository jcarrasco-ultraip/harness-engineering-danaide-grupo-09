"""Persist the original first-response and resolution deadlines."""

import sqlalchemy as sa
from alembic import op

revision = "0005_ticket_sla_deadlines"
down_revision = "0004_ticket_closed_at"
branch_labels = None
depends_on = None

DEADLINE_COLUMNS = ("first_response_due_at", "resolution_due_at")


def upgrade() -> None:
    for column in DEADLINE_COLUMNS:
        op.add_column("tickets", sa.Column(column, sa.DateTime(timezone=True), nullable=True))

    op.execute("""
        CREATE FUNCTION ticket_sla_deadlines(created_at timestamptz, ticket_priority text)
        RETURNS TABLE (first_response_due_at timestamptz, resolution_due_at timestamptz)
        LANGUAGE sql
        STABLE
        AS $$
            SELECT created_at + duration.first_response, created_at + duration.resolution
            FROM (VALUES
                ('Urgente', interval '15 minutes', interval '4 hours'),
                ('Alta', interval '1 hour', interval '8 hours'),
                ('Media', interval '4 hours', interval '24 hours'),
                ('Baja', interval '8 hours', interval '72 hours')
            ) AS duration(priority, first_response, resolution)
            WHERE duration.priority = ticket_priority
        $$
    """)
    op.execute("""
        UPDATE tickets
        SET (first_response_due_at, resolution_due_at) = (
            SELECT first_response_due_at, resolution_due_at
            FROM ticket_sla_deadlines(tickets.created_at, tickets.priority)
        )
    """)
    for column in DEADLINE_COLUMNS:
        op.alter_column("tickets", column, nullable=False)

    op.execute("""
        CREATE FUNCTION set_ticket_sla_deadlines() RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            SELECT first_response_due_at, resolution_due_at
            INTO NEW.first_response_due_at, NEW.resolution_due_at
            FROM ticket_sla_deadlines(NEW.created_at, NEW.priority);
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER set_ticket_sla_deadlines
        BEFORE INSERT ON tickets
        FOR EACH ROW EXECUTE FUNCTION set_ticket_sla_deadlines()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER set_ticket_sla_deadlines ON tickets")
    op.execute("DROP FUNCTION set_ticket_sla_deadlines()")
    op.execute("DROP FUNCTION ticket_sla_deadlines(timestamptz, text)")
    for column in reversed(DEADLINE_COLUMNS):
        op.drop_column("tickets", column)
