"""Require a support level for support identities."""

from alembic import op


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
    op.drop_constraint(
        "ck_identities_role_association",
        "identities",
        type_="check",
    )
    op.execute(
        """
        DO $support_level_check$
        DECLARE
            invalid_ids text;
        BEGIN
            SELECT string_agg(CAST(id AS text), ', ' ORDER BY id)
            INTO invalid_ids
            FROM identities
            WHERE role = 'support' AND support_level IS NULL;

            IF invalid_ids IS NOT NULL THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = 'Cannot require support_level: support identities have NULL values '
                        || '(ids: ' || invalid_ids || '). Assign valid support levels before upgrading.';
            END IF;
        END;
        $support_level_check$
        """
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
