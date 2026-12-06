"""Cash in hand: liabilities.cash_received.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-06

- liabilities.cash_received (Boolean, default false): True only when
  taking on the liability put cash in the user's hands — money borrowed
  from a person, or a personal loan. A home or car loan pays the seller,
  not the user, so it stays False. Every liability recorded before this
  existed defaults to False, so old loans never retroactively inflate
  cash in hand. (init_db also creates this column from the models, so
  an install that never ran Alembic still gets it.)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('liabilities', sa.Column(
        'cash_received', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('liabilities', 'cash_received')
