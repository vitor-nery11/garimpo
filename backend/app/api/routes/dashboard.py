from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_evolution_service, get_redis_service
from app.core.config import get_settings
from app.db.session import get_db
from app.models.lead import Lead
from app.schemas.lead import (
    DailyMetricsOut,
    DashboardOut,
    IntegrationErrorsOut,
    WorkerStatusOut,
)
from app.services.defaults import get_or_create_brain_settings, is_within_business_hours
from app.services.evolution_service import EvolutionService
from app.services.redis_service import RedisService

router = APIRouter(tags=['Dashboard & Worker'])

DEFAULT_STAGE_COUNTS: dict[str, int] = {
    'na_fila': 0,
    'abordado': 0,
    'em_conversa_ia': 0,
    'assumir_conversa': 0,
    'proposta_fechado': 0,
    'sem_interesse': 0,
}


@router.get('/dashboard', response_model=DashboardOut)
async def get_dashboard(
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
    evolution_service: EvolutionService = Depends(get_evolution_service),
) -> DashboardOut:
    settings = get_settings()
    brain = await get_or_create_brain_settings(db)

    # Aggregate stage counts directly in SQL (avoids loading all leads + messages)
    stage_rows = await db.execute(select(Lead.stage, func.count(Lead.id)).group_by(Lead.stage))
    stage_counts = dict(DEFAULT_STAGE_COUNTS)
    for stage, count in stage_rows.all():
        stage_counts[str(stage)] = int(count)

    failed_count_res = await db.execute(
        select(func.count(Lead.id)).where(Lead.dispatch_error.is_not(None))
    )
    failed_dispatches_count = int(failed_count_res.scalar() or 0)

    # Load only the top 5 hot leads with messages
    hot_res = await db.execute(
        select(Lead)
        .options(selectinload(Lead.messages))
        .where(Lead.stage == 'assumir_conversa')
        .order_by(Lead.last_message_at.desc().nullslast(), Lead.updated_at.desc())
        .limit(5)
    )
    hot_leads = list(hot_res.scalars().all())

    extracted_today = await redis_service.get_daily_stat('extracted')
    sent_today = await redis_service.get_daily_stat('sent')
    replies_today = await redis_service.get_daily_stat('replies')
    ai_errors_today = await redis_service.get_daily_stat('ai_errors')
    evolution_errors_today = await redis_service.get_daily_stat('evolution_errors')
    response_rate = round((replies_today / sent_today) * 100) if sent_today > 0 else 0

    # Cache WhatsApp status in Redis for 15s to avoid hitting Evolution API on every poll
    cached_wa = await redis_service.get_cached_wa_status()
    if cached_wa is not None and 'connected' in cached_wa:
        wa_connected = bool(cached_wa['connected'])
    else:
        wa_status = await evolution_service.get_connection_state()
        wa_connected = bool(wa_status.connected)
        await redis_service.set_cached_wa_status(
            wa_status.model_dump(), ttl_seconds=15
        )

    within_hours = is_within_business_hours(
        brain.allowed_start_time, brain.allowed_end_time, settings.timezone
    )

    worker = WorkerStatusOut(
        running=await redis_service.is_worker_running(),
        within_business_hours=within_hours,
        whatsapp_connected=wa_connected,
        next_dispatch_seconds=await redis_service.get_next_dispatch_seconds(),
        queue_size=await redis_service.queue_size(),
        followup_running=await redis_service.is_followup_worker_running(),
        next_followup_seconds=await redis_service.get_next_followup_seconds(),
        followup_queue_size=await redis_service.followup_queue_size(),
    )

    metrics = DailyMetricsOut(
        leads_extracted_today=extracted_today,
        messages_sent_today=sent_today,
        replies_received_today=replies_today,
        response_rate=response_rate,
        hot_leads_count=stage_counts.get('assumir_conversa', 0),
    )

    errors = IntegrationErrorsOut(
        ai_errors_today=ai_errors_today,
        evolution_errors_today=evolution_errors_today,
        failed_dispatches_count=failed_dispatches_count,
    )

    return DashboardOut(
        worker=worker,
        metrics=metrics,
        hot_leads=hot_leads,  # type: ignore[arg-type]
        stage_counts=stage_counts,
        errors=errors,
    )


@router.post('/worker/toggle', response_model=dict[str, bool])
async def toggle_worker(
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, bool]:
    current = await redis_service.is_worker_running()
    next_state = not current
    await redis_service.set_worker_running(next_state)
    await redis_service.publish_event(
        'worker_toggled', {'worker': 'dispatch', 'running': next_state}
    )
    return {'running': next_state}


@router.post('/worker/followup/toggle', response_model=dict[str, bool])
async def toggle_followup_worker(
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, bool]:
    current = await redis_service.is_followup_worker_running()
    next_state = not current
    await redis_service.set_followup_worker_running(next_state)
    await redis_service.publish_event(
        'worker_toggled', {'worker': 'followup', 'followup_running': next_state}
    )
    return {'followup_running': next_state}
