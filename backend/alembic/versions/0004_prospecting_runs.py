"""add prospecting_runs territory history table

Revision ID: 0004_prospecting_runs
Revises: 0003_dlq_and_indexes
Create Date: 2026-12-09 16:25:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0004_prospecting_runs'
down_revision: Union[str, None] = '0003_dlq_and_indexes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'prospecting_runs',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('city', sa.String(length=120), nullable=False),
        sa.Column('niche', sa.String(length=120), nullable=False),
        sa.Column('city_norm', sa.String(length=120), nullable=False),
        sa.Column('niche_norm', sa.String(length=120), nullable=False),
        sa.Column('requested_limit', sa.Integer(), nullable=False, server_default='15'),
        sa.Column('only_hot', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('total_found', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('new_found', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('skipped_contacted', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('exhausted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_prospecting_runs_city_norm', 'prospecting_runs', ['city_norm'])
    op.create_index('ix_prospecting_runs_niche_norm', 'prospecting_runs', ['niche_norm'])
    op.create_index(
        'ix_prospecting_runs_city_niche',
        'prospecting_runs',
        ['city_norm', 'niche_norm'],
    )
    op.create_index('ix_prospecting_runs_created_at', 'prospecting_runs', ['created_at'])


def downgrade() -> None:
    op.drop_index('ix_prospecting_runs_created_at', table_name='prospecting_runs')
    op.drop_index('ix_prospecting_runs_city_niche', table_name='prospecting_runs')
    op.drop_index('ix_prospecting_runs_niche_norm', table_name='prospecting_runs')
    op.drop_index('ix_prospecting_runs_city_norm', table_name='prospecting_runs')
    op.drop_table('prospecting_runs')
