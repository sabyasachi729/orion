"""v2: typed workspace onboarding, named members, one account per workspace.

Revision ID: a1b2c3d4e5f6
Revises: 97cf1c95144b
Create Date: 2026-12-04

- workspaces.business_kind ("single"/"group" for business workspaces).
- workspace_members gains name / relation / equity_share; user_id becomes
  nullable so named members (joint family, business partners) can be stored
  without an app account. Existing rows get their name backfilled from users.
- transactions.member_id: which member an entry belongs to (joint/business).
- accounts: exactly one per workspace. Any v1 workspace that somehow has
  more than one account keeps its earliest account; the rest are removed
  (their transactions keep working — account_id is SET NULL on delete).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = '97cf1c95144b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('workspaces', sa.Column('business_kind', sa.String(length=10), nullable=True))

    op.alter_column('workspace_members', 'user_id', existing_type=sa.String(length=36), nullable=True)
    op.add_column('workspace_members', sa.Column('name', sa.String(length=120), nullable=True))
    op.add_column('workspace_members', sa.Column('relation', sa.String(length=60), nullable=True))
    op.add_column('workspace_members', sa.Column('equity_share', sa.Numeric(precision=5, scale=2), nullable=True))
    # Backfill names for members that are app users.
    op.execute(
        "UPDATE workspace_members wm SET name = u.name FROM users u WHERE wm.user_id = u.id"
    )

    op.add_column('transactions', sa.Column('member_id', sa.String(length=36), nullable=True))
    op.create_index(op.f('ix_transactions_member_id'), 'transactions', ['member_id'], unique=False)
    op.create_foreign_key('fk_transactions_member_id', 'transactions', 'workspace_members',
                          ['member_id'], ['id'], ondelete='SET NULL')

    # One account per workspace: keep the earliest account, drop the rest.
    op.execute(
        "DELETE FROM accounts WHERE id IN ("
        "  SELECT id FROM ("
        "    SELECT id, ROW_NUMBER() OVER (PARTITION BY workspace_id ORDER BY created_at, id) AS rn"
        "    FROM accounts"
        "  ) ranked WHERE rn > 1"
        ")"
    )
    op.create_unique_constraint('uq_account_workspace', 'accounts', ['workspace_id'])


def downgrade() -> None:
    op.drop_constraint('uq_account_workspace', 'accounts', type_='unique')
    op.drop_constraint('fk_transactions_member_id', 'transactions', type_='foreignkey')
    op.drop_index(op.f('ix_transactions_member_id'), table_name='transactions')
    op.drop_column('transactions', 'member_id')
    op.drop_column('workspace_members', 'equity_share')
    op.drop_column('workspace_members', 'relation')
    op.drop_column('workspace_members', 'name')
    op.alter_column('workspace_members', 'user_id', existing_type=sa.String(length=36), nullable=False)
    op.drop_column('workspaces', 'business_kind')
