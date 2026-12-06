"""v10: quantity columns — how many of the thing ("3 shirts", "5kg
apples", "10 shares of Infosys").

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-05

- transactions.quantity (NUMERIC 19,4, nullable) + quantity_unit.
- assets.quantity (NUMERIC 19,4, nullable) + quantity_unit.

A quantity is a count, never the amount. NULL means the entry has no
quantity. (init_db also adds these columns to an existing database, so
an install that never ran Alembic still gets them.)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('transactions', sa.Column('quantity', sa.Numeric(precision=19, scale=4), nullable=True))
    op.add_column('transactions', sa.Column('quantity_unit', sa.String(length=20), nullable=True))
    op.add_column('assets', sa.Column('quantity', sa.Numeric(precision=19, scale=4), nullable=True))
    op.add_column('assets', sa.Column('quantity_unit', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('assets', 'quantity_unit')
    op.drop_column('assets', 'quantity')
    op.drop_column('transactions', 'quantity_unit')
    op.drop_column('transactions', 'quantity')
