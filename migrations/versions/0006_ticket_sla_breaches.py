"""Keep independent, permanent marks for the two SLA breaches."""

import sqlalchemy as sa
from alembic import op

revision = "0006_ticket_sla_breaches"
down_revision = "0005_ticket_sla_deadlines"
branch_labels = None
depends_on = None

MARKS = ("first_response_breach_marked", "resolution_breach_marked")


def upgrade() -> None:
    for name in MARKS:
        op.add_column("tickets", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for name in reversed(MARKS):
        op.drop_column("tickets", name)
