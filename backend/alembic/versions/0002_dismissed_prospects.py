"""add dismissed_prospects blacklist table

Revision ID: 0002_dismissed_prospects
Revises: 0001_initial_schema
Create Date: 2026-12-09 09:10:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0002_dismissed_prospects'
down_revision: Union[str, None] = '0001_initial_schema'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'dismissed_prospects',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('phone', sa.String(length=32), nullable=False),
        sa.Column('company_name', sa.String(length=255), nullable=False),
        sa.Column('reason', sa.String(length=120), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        'ix_dismissed_prospects_phone',
        'dismissed_prospects',
        ['phone'],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index('ix_dismissed_prospects_phone', table_name='dismissed_prospects')
    op.drop_table('dismissed_prospects')
