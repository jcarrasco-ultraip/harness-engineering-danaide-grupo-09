"""Record the resolution time when support closes a ticket."""

import sqlalchemy as sa
from alembic import op

revision = "0004_ticket_closed_at"
down_revision = "0003_ticket_first_response"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("tickets", "closed_at")
