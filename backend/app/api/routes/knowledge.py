import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_redis_service
from app.db.session import get_db
from app.models.knowledge import KnowledgeDocument
from app.models.lead import Lead
from app.schemas.knowledge import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentOut,
    KnowledgeDocumentUpdate,
    KnowledgeSearchRequest,
    KnowledgeSearchResultOut,
    KnowledgeSeedResponse,
)
from app.services.defaults import get_or_create_connection_settings
from app.services.rag_service import (
    DEFAULT_KNOWLEDGE_SEEDS,
    format_lead_conversation_for_rag,
    index_document_chunks,
    retrieve_relevant_chunks,
)
from app.services.redis_service import RedisService

logger = logging.getLogger('garimpo.knowledge')
router = APIRouter(prefix='/knowledge', tags=['Base de Conhecimento (RAG)'])


async def _get_doc_or_404(db: AsyncSession, doc_id: str) -> KnowledgeDocument:
    res = await db.execute(
        select(KnowledgeDocument).where(KnowledgeDocument.id == doc_id)
    )
    doc = res.scalar_one_or_none()
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Documento não encontrado na base de conhecimento.',
        )
    return doc


@router.get('', response_model=list[KnowledgeDocumentOut])
async def list_knowledge_documents(
    category: str | None = Query(default=None),
    niche: str | None = Query(default=None),
    q: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[KnowledgeDocumentOut]:
    stmt = select(KnowledgeDocument).order_by(KnowledgeDocument.updated_at.desc())
    if category:
        stmt = stmt.where(KnowledgeDocument.category == category)
    res = await db.execute(stmt)
    docs = list(res.scalars().all())

    if niche:
        niche_l = niche.strip().lower()
        docs = [d for d in docs if niche_l in (d.niche_tag or '').lower()]
    if q:
        q_l = q.strip().lower()
        docs = [
            d
            for d in docs
            if q_l in d.title.lower()
            or q_l in d.content.lower()
            or q_l in (d.niche_tag or '').lower()
        ]
    return [KnowledgeDocumentOut.model_validate(d) for d in docs]


@router.post(
    '',
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_knowledge_document(
    payload: KnowledgeDocumentCreate,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> KnowledgeDocumentOut:
    conn = await get_or_create_connection_settings(db)
    doc = KnowledgeDocument(
        title=payload.title.strip(),
        category=payload.category,
        niche_tag=payload.niche_tag.strip(),
        content=payload.content.strip(),
        enabled=payload.enabled,
    )
    db.add(doc)
    await db.flush()
    await index_document_chunks(
        db, doc, provider=conn.ai_provider, api_key=conn.ai_api_key
    )
    await db.commit()
    await db.refresh(doc)
    await redis_service.publish_event('knowledge_updated', {'document_id': doc.id})
    return KnowledgeDocumentOut.model_validate(doc)


@router.post('/search', response_model=list[KnowledgeSearchResultOut])
async def search_knowledge_base(
    payload: KnowledgeSearchRequest,
    db: AsyncSession = Depends(get_db),
) -> list[KnowledgeSearchResultOut]:
    """Live RAG retrieval tester so users can see exact chunks & relevance scores."""
    conn = await get_or_create_connection_settings(db)
    hits = await retrieve_relevant_chunks(
        db,
        query=payload.query,
        niche=payload.niche,
        provider=conn.ai_provider,
        api_key=conn.ai_api_key,
        top_k=payload.top_k,
        min_score=0.10,
    )
    return [
        KnowledgeSearchResultOut(
            document_id=h.document_id,
            title=h.title,
            category=h.category,
            niche_tag=h.niche_tag,
            content=h.content,
            score=round(h.score, 3),
            match_mode=h.match_mode,
        )
        for h in hits
    ]


@router.post('/seed-defaults', response_model=KnowledgeSeedResponse)
async def seed_default_knowledge(
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> KnowledgeSeedResponse:
    """Populate starter B2B SDR knowledge cards (skips any title that already exists)."""
    conn = await get_or_create_connection_settings(db)
    existing_res = await db.execute(select(KnowledgeDocument.title))
    existing_titles = {row[0].strip().lower() for row in existing_res.all()}

    created_docs: list[KnowledgeDocument] = []
    skipped = 0
    for seed in DEFAULT_KNOWLEDGE_SEEDS:
        if seed['title'].strip().lower() in existing_titles:
            skipped += 1
            continue
        doc = KnowledgeDocument(
            title=seed['title'],
            category=seed['category'],
            niche_tag=seed['niche_tag'],
            content=seed['content'],
            enabled=True,
        )
        db.add(doc)
        await db.flush()
        await index_document_chunks(
            db, doc, provider=conn.ai_provider, api_key=conn.ai_api_key
        )
        created_docs.append(doc)

    if created_docs:
        await db.commit()
        for d in created_docs:
            await db.refresh(d)
        await redis_service.publish_event(
            'knowledge_updated', {'seeded': len(created_docs)}
        )

    return KnowledgeSeedResponse(
        created_count=len(created_docs),
        skipped_count=skipped,
        documents=[KnowledgeDocumentOut.model_validate(d) for d in created_docs],
    )


@router.post('/from-lead/{lead_id}', response_model=KnowledgeDocumentOut)
async def save_lead_conversation_to_knowledge(
    lead_id: str,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> KnowledgeDocumentOut:
    """Index a real winning conversation from a lead into the RAG knowledge base."""
    lead_res = await db.execute(
        select(Lead).options(selectinload(Lead.messages)).where(Lead.id == lead_id)
    )
    lead = lead_res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail='Lead não encontrado.'
        )
    if not lead.messages:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Este contato ainda não possui mensagens para salvar na base de conhecimento.',
        )

    conn = await get_or_create_connection_settings(db)
    title, content = format_lead_conversation_for_rag(lead)

    # Update existing entry if this lead was already saved once
    existing_res = await db.execute(
        select(KnowledgeDocument).where(KnowledgeDocument.source_lead_id == lead.id)
    )
    doc = existing_res.scalar_one_or_none()
    if doc is not None:
        doc.title = title
        doc.niche_tag = lead.niche
        doc.content = content
        doc.enabled = True
    else:
        doc = KnowledgeDocument(
            title=title,
            category='conversa_vencedora',
            niche_tag=lead.niche,
            content=content,
            source_lead_id=lead.id,
            enabled=True,
        )
        db.add(doc)
        await db.flush()

    await index_document_chunks(
        db, doc, provider=conn.ai_provider, api_key=conn.ai_api_key
    )
    await db.commit()
    await db.refresh(doc)
    await redis_service.publish_event('knowledge_updated', {'document_id': doc.id})
    return KnowledgeDocumentOut.model_validate(doc)


@router.put('/{doc_id}', response_model=KnowledgeDocumentOut)
async def update_knowledge_document(
    doc_id: str,
    payload: KnowledgeDocumentUpdate,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> KnowledgeDocumentOut:
    doc = await _get_doc_or_404(db, doc_id)
    conn = await get_or_create_connection_settings(db)

    doc.title = payload.title.strip()
    doc.category = payload.category
    doc.niche_tag = payload.niche_tag.strip()
    doc.content = payload.content.strip()
    doc.enabled = payload.enabled

    await index_document_chunks(
        db, doc, provider=conn.ai_provider, api_key=conn.ai_api_key
    )
    await db.commit()
    await db.refresh(doc)
    await redis_service.publish_event('knowledge_updated', {'document_id': doc.id})
    return KnowledgeDocumentOut.model_validate(doc)


@router.patch('/{doc_id}/toggle', response_model=KnowledgeDocumentOut)
async def toggle_knowledge_document(
    doc_id: str,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> KnowledgeDocumentOut:
    doc = await _get_doc_or_404(db, doc_id)
    doc.enabled = not bool(doc.enabled)
    await db.commit()
    await db.refresh(doc)
    await redis_service.publish_event('knowledge_updated', {'document_id': doc.id})
    return KnowledgeDocumentOut.model_validate(doc)


@router.delete('/{doc_id}', response_model=dict[str, bool])
async def delete_knowledge_document(
    doc_id: str,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, bool]:
    doc = await _get_doc_or_404(db, doc_id)
    await db.delete(doc)
    await db.commit()
    await redis_service.publish_event('knowledge_updated', {'deleted_id': doc_id})
    return {'deleted': True}
