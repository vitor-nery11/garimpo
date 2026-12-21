"""add target_service column to leads

Revision ID: 0009_lead_target_service
Revises: 0008_followup_v2_schedule
Create Date: 2026-12-21 08:15:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0009_lead_target_service'
down_revision: Union[str, None] = '0008_followup_v2_schedule'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'leads',
        sa.Column(
            'target_service',
            sa.String(length=40),
            nullable=False,
            server_default='geral',
        ),
    )


def downgrade() -> None:
    op.drop_column('leads', 'target_service')
