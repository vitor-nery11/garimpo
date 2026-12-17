from datetime import datetime, timedelta, timezone
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_evolution_service, get_redis_service
from app.api.routes.webhooks import extract_message_text, extract_phone_from_key
from app.db.session import get_db
from app.models.lead import Lead, Message
from app.schemas.lead import (
    LeadAiToggle,
    LeadCommercialUpdate,
    LeadOut,
    LeadStageUpdate,
    ManualMessageCreate,
    MessageOut,
)
from app.services.evolution_service import EvolutionService
from app.services.prospecting_service import brazil_phone_variants
from app.services.redis_service import RedisService

logger = logging.getLogger('garimpo.leads')

router = APIRouter(prefix='/leads', tags=['Funil & Central de Chat'])

DEDUP_WINDOW_SECONDS = 120


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def _get_lead_or_404(db: AsyncSession, lead_id: str) -> Lead:
    result = await db.execute(
        select(Lead).options(selectinload(Lead.messages)).where(Lead.id == lead_id)
    )
    lead = result.scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Lead não encontrado.',
        )
    return lead


@router.post('/sync-whatsapp', response_model=dict[str, int])
async def sync_whatsapp_messages(
    db: AsyncSession = Depends(get_db),
    evolution_service: EvolutionService = Depends(get_evolution_service),
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, int]:
    """Pull recent WhatsApp messages from Evolution API and backfill missing replies for known leads."""
    await evolution_service.ensure_webhook()
    records = await evolution_service.fetch_recent_messages(limit=300)
    if not records:
        return {'synced_messages': 0, 'updated_leads': 0}

    leads_res = await db.execute(select(Lead).options(selectinload(Lead.messages)))
    all_leads = list(leads_res.scalars().all())
    if not all_leads:
        return {'synced_messages': 0, 'updated_leads': 0}

    phone_to_lead: dict[str, Lead] = {}
    existing_ext_ids: set[str] = set()
    # Store (text, created_at_utc) tuples per lead for temporal deduplication
    existing_lead_messages: dict[str, list[tuple[str, datetime]]] = {}

    for lead in all_leads:
        for variant in brazil_phone_variants(lead.phone):
            phone_to_lead[variant] = lead
        existing_lead_messages[lead.id] = [
            (m.text.strip(), _as_utc(m.created_at)) for m in lead.messages
        ]
        for m in lead.messages:
            if m.external_id:
                existing_ext_ids.add(m.external_id)

    records_sorted = sorted(
        records,
        key=lambda r: int(r.get('messageTimestamp') or 0),
    )

    synced_messages = 0
    updated_lead_ids: set[str] = set()

    for rec in records_sorted:
        key = rec.get('key', {}) or {}
        phone = extract_phone_from_key(key, rec)
        if not phone:
            continue

        lead: Lead | None = None
        for variant in brazil_phone_variants(phone):
            if variant in phone_to_lead:
                lead = phone_to_lead[variant]
                break
        if lead is None:
            continue

        text = extract_message_text(rec).strip()
        if not text:
            continue

        from_me = bool(key.get('fromMe'))
        if from_me and (
            text.startswith('🔥 *LEAD QUENTE NO GARIMPO*')
            or text.startswith('⚠️ *CANAL RESTRITO')
            or text.startswith('✅ *Teste de Alerta — Garimpo*')
        ):
            continue

        ext_id = str(key.get('id') or '') or None
        if ext_id and ext_id in existing_ext_ids:
            continue

        ts_raw = rec.get('messageTimestamp')
        try:
            msg_dt = datetime.fromtimestamp(int(ts_raw), tz=timezone.utc)
        except Exception:
            msg_dt = datetime.now(timezone.utc)

        # Temporal deduplication: only skip identical text within ±DEDUP_WINDOW_SECONDS
        is_recent_dup = any(
            existing_text == text
            and abs((msg_dt - existing_dt).total_seconds()) <= DEDUP_WINDOW_SECONDS
            for existing_text, existing_dt in existing_lead_messages[lead.id]
        )
        if is_recent_dup:
            continue

        sender = 'user' if from_me else 'lead'
        db.add(
            Message(
                lead_id=lead.id,
                sender=sender,
                text=text,
                external_id=ext_id,
                created_at=msg_dt,
            )
        )
        if ext_id:
            existing_ext_ids.add(ext_id)
        existing_lead_messages[lead.id].append((text, msg_dt))

        lead_last = _as_utc(lead.last_message_at) if lead.last_message_at else None
        if lead_last is None or msg_dt > lead_last:
            lead.last_message_at = msg_dt
            if sender == 'user':
                lead.ai_active = False
        if sender == 'lead' and lead.stage in ('na_fila', 'abordado') and lead.ai_active:
            lead.stage = 'em_conversa_ia'

        synced_messages += 1
        updated_lead_ids.add(lead.id)

    if synced_messages > 0:
        await db.commit()
        await redis_service.publish_event(
            'whatsapp_synced',
            {'synced_messages': synced_messages, 'updated_leads': len(updated_lead_ids)},
        )

    return {
        'synced_messages': synced_messages,
        'updated_leads': len(updated_lead_ids),
    }


@router.post('/retry-all-dlq', response_model=dict[str, object])
async def retry_all_dlq_leads(
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, object]:
    """Recover all leads currently stuck in DLQ (dispatch_error != None) back into the dispatch queue."""
    res = await db.execute(
        select(Lead).where(Lead.dispatch_error.is_not(None))
    )
    failed_leads = list(res.scalars().all())
    if not failed_leads:
        return {'recovered_count': 0, 'lead_ids': []}

    queued = set(await redis_service.queued_lead_ids())
    recovered_ids: list[str] = []
    for lead in failed_leads:
        lead.dispatch_error = None
        lead.dispatch_attempts = 0
        lead.stage = 'na_fila'
        lead.ai_active = True
        recovered_ids.append(lead.id)

    await db.commit()

    for lead_id in recovered_ids:
        await redis_service.client.delete(f'garimpo:dispatch:retries:{lead_id}')
        if lead_id not in queued:
            await redis_service.enqueue_lead(lead_id)

    await redis_service.reset_circuit_failures()
    await redis_service.publish_event(
        'dlq_recovered',
        {'recovered_count': len(recovered_ids), 'lead_ids': recovered_ids},
    )
    logger.info(
        'Recuperação em lote da DLQ concluída: %s leads devolvidos para na_fila.',
        len(recovered_ids),
        extra={'event': 'dlq_recovered', 'count': len(recovered_ids)},
    )
    return {'recovered_count': len(recovered_ids), 'lead_ids': recovered_ids}


@router.get('', response_model=list[LeadOut])
async def list_leads(
    stage: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    include_messages: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
) -> list[LeadOut]:
    query = select(Lead).order_by(Lead.updated_at.desc())
    if include_messages:
        query = query.options(selectinload(Lead.messages))
    if stage:
        query = query.where(Lead.stage == stage)
    if offset:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    result = await db.execute(query)
    leads = list(result.scalars().all())
    if not include_messages:
        return [
            LeadOut(
                id=lead.id,
                company_name=lead.company_name,
                niche=lead.niche,
                city=lead.city,
                neighborhood=lead.neighborhood,
                phone=lead.phone,
                website_url=lead.website_url,
                instagram_handle=lead.instagram_handle,
                diagnostic=lead.diagnostic,  # type: ignore[arg-type]
                stage=lead.stage,  # type: ignore[arg-type]
                ai_active=lead.ai_active,
                handoff_summary=lead.handoff_summary,
                dispatch_error=lead.dispatch_error,
                dispatch_attempts=lead.dispatch_attempts,
                followup_count=lead.followup_count,
                last_followup_at=lead.last_followup_at,
                next_followup_at=lead.next_followup_at,
                meeting_scheduled=lead.meeting_scheduled,
                meeting_at=lead.meeting_at,
                deal_closed=lead.deal_closed,
                deal_value=lead.deal_value,
                rating=lead.rating,
                reviews_count=lead.reviews_count,
                last_message_at=lead.last_message_at,
                created_at=lead.created_at,
                messages=[],
            )
            for lead in leads
        ]
    return leads  # type: ignore[return-value]


@router.get('/{lead_id}', response_model=LeadOut)
async def get_lead(lead_id: str, db: AsyncSession = Depends(get_db)) -> LeadOut:
    return await _get_lead_or_404(db, lead_id)  # type: ignore[return-value]


@router.get('/{lead_id}/messages', response_model=list[MessageOut])
async def list_lead_messages(
    lead_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> list[MessageOut]:
    exists_res = await db.execute(select(Lead.id).where(Lead.id == lead_id))
    if exists_res.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Lead não encontrado.',
        )
    msg_res = await db.execute(
        select(Message)
        .where(Message.lead_id == lead_id)
        .order_by(Message.created_at.asc())
        .limit(limit)
    )
    return list(msg_res.scalars().all())  # type: ignore[return-value]


@router.delete('/{lead_id}', response_model=dict[str, bool])
async def delete_lead(
    lead_id: str,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, bool]:
    lead = await _get_lead_or_404(db, lead_id)
    await db.delete(lead)
    await db.commit()
    await redis_service.publish_event('lead_deleted', {'lead_id': lead_id})
    return {'deleted': True}


@router.patch('/{lead_id}/stage', response_model=LeadOut)
async def update_lead_stage(
    lead_id: str,
    payload: LeadStageUpdate,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> LeadOut:
    lead = await _get_lead_or_404(db, lead_id)
    lead.stage = payload.stage
    if payload.stage in ('assumir_conversa', 'proposta_fechado', 'sem_interesse'):
        lead.ai_active = False
    await db.commit()
    await redis_service.publish_event(
        'lead_updated', {'lead_id': lead.id, 'stage': lead.stage}
    )
    return await _get_lead_or_404(db, lead_id)  # type: ignore[return-value]


@router.patch('/{lead_id}/ai', response_model=LeadOut)
async def toggle_lead_ai(
    lead_id: str,
    payload: LeadAiToggle,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> LeadOut:
    lead = await _get_lead_or_404(db, lead_id)
    lead.ai_active = payload.ai_active
    await db.commit()
    await redis_service.publish_event(
        'lead_updated', {'lead_id': lead.id, 'ai_active': lead.ai_active}
    )
    return await _get_lead_or_404(db, lead_id)  # type: ignore[return-value]


@router.patch('/{lead_id}/commercial', response_model=LeadOut)
async def update_lead_commercial(
    lead_id: str,
    payload: LeadCommercialUpdate,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> LeadOut:
    lead = await _get_lead_or_404(db, lead_id)
    fields_set = payload.model_fields_set

    if 'meeting_scheduled' in fields_set and payload.meeting_scheduled is not None:
        lead.meeting_scheduled = payload.meeting_scheduled
        if not payload.meeting_scheduled:
            lead.meeting_at = None
    if 'meeting_at' in fields_set:
        lead.meeting_at = payload.meeting_at
        if payload.meeting_at is not None:
            lead.meeting_scheduled = True

    if 'deal_closed' in fields_set and payload.deal_closed is not None:
        lead.deal_closed = payload.deal_closed
        if payload.deal_closed and lead.stage not in ('proposta_fechado',):
            lead.stage = 'proposta_fechado'
            lead.ai_active = False
    if 'deal_value' in fields_set:
        lead.deal_value = payload.deal_value
    if 'next_followup_at' in fields_set:
        lead.next_followup_at = payload.next_followup_at

    await db.commit()
    await redis_service.publish_event(
        'lead_updated',
        {
            'lead_id': lead.id,
            'meeting_scheduled': lead.meeting_scheduled,
            'deal_closed': lead.deal_closed,
            'deal_value': lead.deal_value,
        },
    )
    return await _get_lead_or_404(db, lead_id)  # type: ignore[return-value]


@router.post('/{lead_id}/retry-dispatch', response_model=LeadOut)
async def retry_lead_dispatch(
    lead_id: str,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> LeadOut:
    """Clear DLQ error and re-enqueue a failed lead for first-message dispatch."""
    lead = await _get_lead_or_404(db, lead_id)
    lead.dispatch_error = None
    lead.dispatch_attempts = 0
    lead.stage = 'na_fila'
    lead.ai_active = True
    await db.commit()

    await redis_service.client.delete(f'garimpo:dispatch:retries:{lead.id}')
    queued = await redis_service.queued_lead_ids()
    if lead.id not in queued:
        await redis_service.enqueue_lead(lead.id)

    await redis_service.publish_event('lead_requeued', {'lead_id': lead.id})
    return await _get_lead_or_404(db, lead_id)  # type: ignore[return-value]


@router.post('/{lead_id}/messages', response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def send_manual_message(
    lead_id: str,
    payload: ManualMessageCreate,
    db: AsyncSession = Depends(get_db),
    evolution_service: EvolutionService = Depends(get_evolution_service),
    redis_service: RedisService = Depends(get_redis_service),
) -> MessageOut:
    lead = await _get_lead_or_404(db, lead_id)

    # Mark outgoing before calling Evolution API to avoid fromMe echo races
    await redis_service.mark_outgoing_message(lead.id, payload.text)
    sent_ok = await evolution_service.send_text_message(lead.phone, payload.text)
    if not sent_ok:
        await redis_service.increment_daily_stat('evolution_errors', 1)
        logger.warning(
            'Envio manual recusado pela Evolution API',
            extra={'event': 'manual_send_failed', 'lead_id': lead.id, 'phone': lead.phone},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail='Falha ao enviar mensagem pelo WhatsApp (Evolution API). Verifique a conexão.',
        )

    now = datetime.now(timezone.utc)
    msg = Message(lead_id=lead.id, sender='user', text=payload.text, created_at=now)
    db.add(msg)

    # Regra de negócio: mensagem manual desliga a IA automaticamente para este contato
    lead.ai_active = False
    lead.last_message_at = now
    if lead.stage in ('na_fila', 'abordado'):
        lead.stage = 'assumir_conversa'

    await db.commit()
    await db.refresh(msg)
    await redis_service.increment_daily_stat('sent', 1)
    await redis_service.publish_event(
        'message_sent', {'lead_id': lead.id, 'sender': 'user', 'message_id': msg.id}
    )

    return msg  # type: ignore[return-value]
