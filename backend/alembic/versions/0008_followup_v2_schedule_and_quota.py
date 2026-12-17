"""add follow-up v2 scheduling, spaced cadence, quota reservation, and AI draft fields

Revision ID: 0008_followup_v2_schedule
Revises: 0007_commercial_outcomes
Create Date: 2026-12-17 12:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0008_followup_v2_schedule'
down_revision: Union[str, None] = '0007_commercial_outcomes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'leads',
        sa.Column('next_followup_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_leads_next_followup_at', 'leads', ['next_followup_at'])

    op.add_column(
        'brain_settings',
        sa.Column(
            'followup_cadence_days',
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column(
        'brain_settings',
        sa.Column(
            'followup_daily_quota',
            sa.Integer(),
            nullable=False,
            server_default='0',
        ),
    )
    op.add_column(
        'brain_settings',
        sa.Column(
            'followup_window_start',
            sa.String(length=10),
            nullable=False,
            server_default='',
        ),
    )
    op.add_column(
        'brain_settings',
        sa.Column(
            'followup_window_end',
            sa.String(length=10),
            nullable=False,
            server_default='',
        ),
    )
    op.add_column(
        'brain_settings',
        sa.Column(
            'followup_ai_enabled',
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column('brain_settings', 'followup_ai_enabled')
    op.drop_column('brain_settings', 'followup_window_end')
    op.drop_column('brain_settings', 'followup_window_start')
    op.drop_column('brain_settings', 'followup_daily_quota')
    op.drop_column('brain_settings', 'followup_cadence_days')
    op.drop_index('ix_leads_next_followup_at', table_name='leads')
    op.drop_column('leads', 'next_followup_at')
