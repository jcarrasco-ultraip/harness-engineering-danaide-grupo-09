"""Require a support level for support identities."""

from alembic import op
import sqlalchemy as sa


revision = "0002_require_support_level"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


_OLD_ROLE_ASSOCIATION = (
    "(role = 'client' AND client_id IS NOT NULL AND support_level IS NULL) "
    "OR (role = 'support' AND client_id IS NULL "
    "AND support_level BETWEEN 1 AND 3) "
    "OR (role = 'operations' AND client_id IS NULL "
    "AND support_level IS NULL)"
)
_NEW_ROLE_ASSOCIATION = (
    "(role = 'client' AND client_id IS NOT NULL AND support_level IS NULL) "
    "OR (role = 'support' AND client_id IS NULL "
    "AND support_level IS NOT NULL AND support_level BETWEEN 1 AND 3) "
    "OR (role = 'operations' AND client_id IS NULL "
    "AND support_level IS NULL)"
)


def upgrade() -> None:
    connection = op.get_bind()
    invalid_ids = connection.execute(
        sa.text(
            "SELECT id FROM identities "
            "WHERE role = 'support' AND support_level IS NULL ORDER BY id"
        )
    ).scalars().all()
    if invalid_ids:
        ids = ", ".join(str(identity_id) for identity_id in invalid_ids)
        raise RuntimeError(
            "Cannot require support_level: support identities have NULL values "
            f"(ids: {ids}). Assign valid support levels before upgrading."
        )

    op.drop_constraint(
        "ck_identities_role_association",
        "identities",
        type_="check",
    )
    op.create_check_constraint(
        "ck_identities_role_association",
        "identities",
        _NEW_ROLE_ASSOCIATION,
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_identities_role_association",
        "identities",
        type_="check",
    )
    op.create_check_constraint(
        "ck_identities_role_association",
        "identities",
        _OLD_ROLE_ASSOCIATION,
    )
