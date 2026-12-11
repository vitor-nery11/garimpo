from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

KnowledgeCategory = Literal[
    'objecao',
    'case',
    'faq',
    'servico',
    'conversa_vencedora',
]


class KnowledgeDocumentCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    category: KnowledgeCategory = 'objecao'
    niche_tag: str = Field(default='', max_length=120)
    content: str = Field(..., min_length=10, max_length=20000)
    enabled: bool = True


class KnowledgeDocumentUpdate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    category: KnowledgeCategory = 'objecao'
    niche_tag: str = Field(default='', max_length=120)
    content: str = Field(..., min_length=10, max_length=20000)
    enabled: bool = True


class KnowledgeDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    category: str
    niche_tag: str
    content: str
    source_lead_id: str | None = None
    enabled: bool
    chunk_count: int
    embedding_model: str
    created_at: datetime
    updated_at: datetime


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1000)
    niche: str = Field(default='', max_length=120)
    top_k: int = Field(default=3, ge=1, le=10)


class KnowledgeSearchResultOut(BaseModel):
    document_id: str
    title: str
    category: str
    niche_tag: str
    content: str
    score: float
    match_mode: str


class KnowledgeSeedResponse(BaseModel):
    created_count: int
    skipped_count: int
    documents: list[KnowledgeDocumentOut] = Field(default_factory=list)
