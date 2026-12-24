"""Store the automatic receipt and first support response on tickets."""

import sqlalchemy as sa
from alembic import op

revision = "0003_ticket_first_response"
down_revision = "0002_require_support_level"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tickets",
        sa.Column("receipt_acknowledged", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("tickets", sa.Column("first_response_text", sa.Text(), nullable=True))
    op.add_column("tickets", sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_tickets_first_response_pair",
        "tickets",
        "(first_response_text IS NULL) = (first_response_at IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_tickets_first_response_pair", "tickets", type_="check")
    op.drop_column("tickets", "first_response_at")
    op.drop_column("tickets", "first_response_text")
    op.drop_column("tickets", "receipt_acknowledged")
