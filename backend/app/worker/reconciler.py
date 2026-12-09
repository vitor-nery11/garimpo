import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.lead import Lead
from app.services.redis_service import RedisService

logger = logging.getLogger('garimpo.worker')


async def reconcile_queued_leads(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_service: RedisService,
) -> int:
    """Re-enqueue DB leads stuck in na_fila (excluding DLQ leads with dispatch_error)."""
    queued_in_redis = await redis_service.queued_lead_ids()
    async with session_factory() as db:
        result = await db.execute(
            select(Lead.id)
            .where(
                Lead.stage == 'na_fila',
                Lead.ai_active.is_(True),
                Lead.dispatch_error.is_(None),
            )
            .order_by(Lead.created_at.asc())
        )
        db_ids = [row[0] for row in result.all()]

    added = 0
    for lead_id in db_ids:
        if lead_id not in queued_in_redis:
            await redis_service.enqueue_lead(lead_id)
            added += 1
    if added:
        logger.info(
            'Reconciliados %s lead(s) órfão(s) em na_fila de volta para o Redis.',
            added,
            extra={'event': 'queue_reconciled', 'reconciled_count': added},
        )
    return added
