"""add dispatch DLQ columns and performance indexes

Revision ID: 0003_dlq_and_indexes
Revises: 0002_dismissed_prospects
Create Date: 2026-12-09 12:25:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003_dlq_and_indexes'
down_revision: Union[str, None] = '0002_dismissed_prospects'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('leads', sa.Column('dispatch_error', sa.String(length=255), nullable=True))
    op.add_column(
        'leads',
        sa.Column('dispatch_attempts', sa.Integer(), nullable=False, server_default='0'),
    )
    op.create_index('ix_leads_last_message_at', 'leads', ['last_message_at'], unique=False)
    op.create_index(
        'ix_messages_lead_id_created_at',
        'messages',
        ['lead_id', 'created_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_messages_lead_id_created_at', table_name='messages')
    op.drop_index('ix_leads_last_message_at', table_name='leads')
    op.drop_column('leads', 'dispatch_attempts')
    op.drop_column('leads', 'dispatch_error')
