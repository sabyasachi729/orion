"""v17: email_verifications table + users.email_verified.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-06

- users.email_verified (Boolean, default false): False for a fresh
  sign-up until they enter the verification code. Existing accounts
  are set to True here — they registered before verification existed,
  so they are grandfathered in and can keep signing in.
- email_verifications: id, user_id (FK users, cascade), token_hash
  (unique), code_hash, attempts, expires_at, used_at, created_at.
  Only hashes are stored: the long link token and the 6-digit code are
  never saved in the clear. (init_db also creates this table from the
  models, so an install that never ran Alembic still gets it.)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('email_verified', sa.Boolean(), server_default='false', nullable=False),
    )
    # Grandfather existing accounts: they signed up before verification
    # existed, so they count as verified and keep signing in.
    op.execute("UPDATE users SET email_verified = true")
    op.create_table(
        'email_verifications',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('emailed', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index('ix_email_verifications_user_id', 'email_verifications', ['user_id'])
    op.create_index('ix_email_verifications_token_hash', 'email_verifications', ['token_hash'])
    op.create_index('ix_email_verifications_code_hash', 'email_verifications', ['code_hash'])


def downgrade() -> None:
    op.drop_index('ix_email_verifications_code_hash', table_name='email_verifications')
    op.drop_index('ix_email_verifications_token_hash', table_name='email_verifications')
    op.drop_index('ix_email_verifications_user_id', table_name='email_verifications')
    op.drop_table('email_verifications')
    op.drop_column('users', 'email_verified')
