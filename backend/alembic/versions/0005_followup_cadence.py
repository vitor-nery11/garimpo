"""add follow-up cadence columns on leads and brain_settings

Revision ID: 0005_followup_cadence
Revises: 0004_prospecting_runs
Create Date: 2026-12-10 00:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0005_followup_cadence'
down_revision: Union[str, None] = '0004_prospecting_runs'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'leads',
        sa.Column('followup_count', sa.Integer(), nullable=False, server_default='0'),
    )
    op.add_column(
        'leads',
        sa.Column('last_followup_at', sa.DateTime(timezone=True), nullable=True),
    )

    op.add_column(
        'brain_settings',
        sa.Column('followup_enabled', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        'brain_settings',
        sa.Column('followup_next_day', sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        'brain_settings',
        sa.Column('followup_delay_hours', sa.Integer(), nullable=False, server_default='24'),
    )
    op.add_column(
        'brain_settings',
        sa.Column('max_followups', sa.Integer(), nullable=False, server_default='2'),
    )
    op.add_column(
        'brain_settings',
        sa.Column(
            'followup_auto_no_interest', sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        'brain_settings',
        sa.Column('followup_templates', sa.JSON(), nullable=False, server_default='[]'),
    )


def downgrade() -> None:
    op.drop_column('brain_settings', 'followup_templates')
    op.drop_column('brain_settings', 'followup_auto_no_interest')
    op.drop_column('brain_settings', 'max_followups')
    op.drop_column('brain_settings', 'followup_delay_hours')
    op.drop_column('brain_settings', 'followup_next_day')
    op.drop_column('brain_settings', 'followup_enabled')
    op.drop_column('leads', 'last_followup_at')
    op.drop_column('leads', 'followup_count')
