"""add appsettings (single-row JSON)

Revision ID: b3e21d9a0001
Revises: 970ea904f8c1
Create Date: 2026-04-29 15:00:00.000000

"""
from __future__ import annotations
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'b3e21d9a0001'
down_revision: Union[str, Sequence[str], None] = '970ea904f8c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'appsettings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('data_json', sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default='{}'),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    op.drop_table('appsettings')
