from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_evolution_service, get_redis_service
from app.core.config import get_settings
from app.db.session import get_db
from app.models.lead import Lead
from app.schemas.followup import (
    FollowupBatchRequest,
    FollowupBatchResponse,
    FollowupOverviewOut,
    FollowupSendNowRequest,
    FollowupSendNowResponse,
    FollowupSettingsSchema,
)
from app.services.defaults import DEFAULT_FOLLOWUP_TEMPLATES, get_or_create_brain_settings
from app.services.evolution_service import EvolutionService
from app.services.followup_service import (
    brain_to_followup_settings,
    build_followup_overview,
    classify_lead_silence,
    send_followup_to_lead,
)
from app.services.redis_service import RedisService

router = APIRouter(prefix='/followups', tags=['Follow-up & Reenvio'])


@router.get('', response_model=FollowupOverviewOut)
async def get_followups_overview(
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> FollowupOverviewOut:
    settings = get_settings()
    return await build_followup_overview(
        db, redis_service, tz_name=settings.timezone
    )


@router.put('/settings', response_model=FollowupSettingsSchema)
async def update_followup_settings(
    payload: FollowupSettingsSchema,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> FollowupSettingsSchema:
    brain = await get_or_create_brain_settings(db)
    brain.followup_enabled = payload.followup_enabled
    brain.followup_next_day = payload.followup_next_day
    brain.followup_delay_hours = payload.followup_delay_hours
    brain.max_followups = payload.max_followups
    brain.followup_auto_no_interest = payload.followup_auto_no_interest
    brain.followup_templates = (
        [t.model_dump() for t in payload.followup_templates]
        if payload.followup_templates
        else DEFAULT_FOLLOWUP_TEMPLATES
    )
    await db.commit()
    await db.refresh(brain)
    await redis_service.publish_event(
        'followup_settings_updated', {'followup_enabled': brain.followup_enabled}
    )
    return brain_to_followup_settings(brain)


@router.post('/queue', response_model=FollowupBatchResponse)
async def enqueue_followups_batch(
    payload: FollowupBatchRequest,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> FollowupBatchResponse:
    """Enqueue selected unanswered leads into the Redis follow-up anti-ban queue."""
    brain = await get_or_create_brain_settings(db)
    res = await db.execute(
        select(Lead)
        .options(selectinload(Lead.messages))
        .where(Lead.id.in_(payload.lead_ids))
    )
    leads = list(res.scalars().all())
    enqueued_ids: list[str] = []
    skipped = 0

    for lead in leads:
        if classify_lead_silence(lead, handoff_triggers=brain.handoff_triggers) is None:
            skipped += 1
            continue
        await redis_service.enqueue_followup(lead.id)
        enqueued_ids.append(lead.id)

    skipped += max(0, len(payload.lead_ids) - len(leads))
    if enqueued_ids:
        await redis_service.publish_event(
            'followups_enqueued', {'count': len(enqueued_ids)}
        )

    return FollowupBatchResponse(
        enqueued_count=len(enqueued_ids),
        skipped_count=skipped,
        lead_ids=enqueued_ids,
    )


@router.post('/{lead_id}/send-now', response_model=FollowupSendNowResponse)
async def send_followup_now(
    lead_id: str,
    payload: FollowupSendNowRequest | None = None,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
    evolution_service: EvolutionService = Depends(get_evolution_service),
) -> FollowupSendNowResponse:
    """Immediately send a follow-up reminder to a specific unanswered lead."""
    res = await db.execute(
        select(Lead).options(selectinload(Lead.messages)).where(Lead.id == lead_id)
    )
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail='Lead não encontrado.'
        )

    brain = await get_or_create_brain_settings(db)
    custom_text = payload.custom_text if payload else None
    sent_ok, text = await send_followup_to_lead(
        db=db,
        lead=lead,
        brain=brain,
        redis_service=redis_service,
        evolution_service=evolution_service,
        custom_text=custom_text,
    )
    if not sent_ok:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail='Falha ao enviar lembrete pelo WhatsApp (Evolution API). Verifique a conexão.',
        )

    return FollowupSendNowResponse(
        sent=True,
        lead_id=lead.id,
        followup_count=lead.followup_count,
        message_text=text,
    )


@router.post('/{lead_id}/dismiss', response_model=dict[str, bool])
async def dismiss_followup_lead(
    lead_id: str,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, bool]:
    """Classify an unanswered lead as 'sem_interesse' and stop follow-ups permanently."""
    res = await db.execute(select(Lead).where(Lead.id == lead_id))
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail='Lead não encontrado.'
        )
    lead.stage = 'sem_interesse'
    lead.ai_active = False
    await db.commit()
    await redis_service.publish_event(
        'lead_updated', {'lead_id': lead.id, 'stage': 'sem_interesse'}
    )
    return {'dismissed': True}
