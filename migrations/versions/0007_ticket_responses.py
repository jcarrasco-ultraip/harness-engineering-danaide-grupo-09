"""Record first response authors and subsequent support replies."""

import sqlalchemy as sa
from alembic import op

revision = "0007_ticket_responses"
down_revision = "0006_ticket_sla_breaches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("first_response_author_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        "fk_tickets_first_response_author", "tickets", "identities",
        ["first_response_author_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_tickets_first_response_author", "tickets",
        "first_response_author_id IS NULL OR first_response_at IS NOT NULL",
    )
    op.create_table(
        "ticket_responses",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("author_id", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], name="fk_responses_ticket", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["author_id"], ["identities.id"], name="fk_responses_author", ondelete="RESTRICT"),
    )
    op.create_index("ix_ticket_responses_history", "ticket_responses", ["ticket_id", "registered_at", "id"])


def downgrade() -> None:
    op.drop_table("ticket_responses")
    op.drop_constraint("ck_tickets_first_response_author", "tickets", type_="check")
    op.drop_constraint("fk_tickets_first_response_author", "tickets", type_="foreignkey")
    op.drop_column("tickets", "first_response_author_id")
