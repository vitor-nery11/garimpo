"""add commercial outcome fields (meeting and closed deal revenue) on leads

Revision ID: 0007_commercial_outcomes
Revises: 0006_knowledge_base_rag
Create Date: 2026-12-16 23:45:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0007_commercial_outcomes'
down_revision: Union[str, None] = '0006_knowledge_base_rag'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'leads',
        sa.Column(
            'meeting_scheduled',
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        'leads',
        sa.Column('meeting_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'leads',
        sa.Column(
            'deal_closed',
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        'leads',
        sa.Column('deal_value', sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('leads', 'deal_value')
    op.drop_column('leads', 'deal_closed')
    op.drop_column('leads', 'meeting_at')
    op.drop_column('leads', 'meeting_scheduled')
