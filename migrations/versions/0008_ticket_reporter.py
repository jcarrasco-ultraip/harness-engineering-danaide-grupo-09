"""Store reporter details together and clear them when the ticket closes."""

import sqlalchemy as sa
from alembic import op

revision = "0008_ticket_reporter"
down_revision = "0006_ticket_sla_breaches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("reporter_name", sa.Text(), nullable=True))
    op.add_column("tickets", sa.Column("reporter_contact", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_tickets_reporter", "tickets",
        "(reporter_name IS NULL AND reporter_contact IS NULL) OR "
        "(status = 'abierto' AND reporter_name IS NOT NULL AND reporter_contact IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_tickets_reporter", "tickets", type_="check")
    op.drop_column("tickets", "reporter_contact")
    op.drop_column("tickets", "reporter_name")
