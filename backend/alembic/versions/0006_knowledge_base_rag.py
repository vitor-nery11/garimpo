"""add knowledge_documents and knowledge_chunks tables for RAG

Revision ID: 0006_knowledge_base_rag
Revises: 0005_followup_cadence
Create Date: 2026-12-11 11:35:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0006_knowledge_base_rag'
down_revision: Union[str, None] = '0005_followup_cadence'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'knowledge_documents',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('category', sa.String(length=40), nullable=False, server_default='objecao'),
        sa.Column('niche_tag', sa.Text(), nullable=False, server_default=''),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('source_lead_id', sa.String(length=36), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('chunk_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column(
            'embedding_model', sa.String(length=80), nullable=False, server_default='lexical'
        ),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
    )
    op.create_index(
        'ix_knowledge_documents_category', 'knowledge_documents', ['category']
    )
    op.create_index(
        'ix_knowledge_documents_enabled', 'knowledge_documents', ['enabled']
    )
    op.create_index(
        'ix_knowledge_documents_source_lead_id', 'knowledge_documents', ['source_lead_id']
    )
    op.create_index(
        'ix_knowledge_documents_enabled_category',
        'knowledge_documents',
        ['enabled', 'category'],
    )

    op.create_table(
        'knowledge_chunks',
        sa.Column('id', sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            'document_id',
            sa.String(length=36),
            sa.ForeignKey('knowledge_documents.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('chunk_index', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('embedding', sa.JSON(), nullable=True),
        sa.Column('token_set', sa.JSON(), nullable=False, server_default='[]'),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('CURRENT_TIMESTAMP'),
        ),
    )
    op.create_index(
        'ix_knowledge_chunks_document_id', 'knowledge_chunks', ['document_id']
    )


def downgrade() -> None:
    op.drop_index('ix_knowledge_chunks_document_id', table_name='knowledge_chunks')
    op.drop_table('knowledge_chunks')
    op.drop_index(
        'ix_knowledge_documents_enabled_category', table_name='knowledge_documents'
    )
    op.drop_index(
        'ix_knowledge_documents_source_lead_id', table_name='knowledge_documents'
    )
    op.drop_index('ix_knowledge_documents_enabled', table_name='knowledge_documents')
    op.drop_index('ix_knowledge_documents_category', table_name='knowledge_documents')
    op.drop_table('knowledge_documents')
