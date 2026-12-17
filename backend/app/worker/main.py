import asyncio
import logging
import random
import time
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import AsyncSessionLocal
from app.models.lead import DismissedProspect, Lead, Message
from app.services.ai_sdr_service import AiSdrService
from app.services.defaults import (
    get_or_create_brain_settings,
    get_or_create_connection_settings,
    is_within_business_hours,
)
from app.services.evolution_service import EvolutionService
from app.services.followup_service import (
    classify_lead_silence,
    is_followup_due,
    send_followup_to_lead,
)
from app.services.prospecting_service import brazil_phone_variants
from app.services.rag_service import retrieve_relevant_chunks
from app.services.redis_service import RedisService
from app.worker.reconciler import reconcile_queued_leads
from app.worker.templates import (
    MASCULINE_PREFIXES,
    ORG_KEYWORDS,
    PERSONAL_PREFIXES,
    SOLO_ROLE_SUFFIX_RE,
    article_for_company,
    choose_first_message,
    clean_city_name,
    clean_company_name,
    is_personal_professional_name,
    render_first_message,
)

__all__ = [
    'MASCULINE_PREFIXES',
    'ORG_KEYWORDS',
    'PERSONAL_PREFIXES',
    'SOLO_ROLE_SUFFIX_RE',
    'article_for_company',
    'choose_first_message',
    'clean_city_name',
    'clean_company_name',
    'is_personal_professional_name',
    'render_first_message',
    'reconcile_queued_leads',
    'process_one_dispatch',
    'process_one_followup',
    'process_ready_debounces',
    'dispatch_loop',
    'followup_loop',
    'debounce_loop',
    'run_worker',
]

logger = logging.getLogger('garimpo.worker')

GLOBAL_MIN_SEND_GAP_SECONDS = 45
BATCH_COOLDOWN_EVERY_N_SENDS = 7
BATCH_COOLDOWN_MIN_SECONDS = 720
BATCH_COOLDOWN_MAX_SECONDS = 1080
CIRCUIT_BREAKER_MAX_CONSECUTIVE_FAILURES = 5


async def _trip_circuit_breaker(
    redis_service: RedisService, *, reason: str, message: str
) -> None:
    """Immediately pause BOTH workers and alert the frontend so leads are never dumped into DLQ."""
    await redis_service.set_worker_running(False)
    await redis_service.set_followup_worker_running(False)
    await redis_service.invalidate_wa_status_cache()
    await redis_service.reset_circuit_failures()
    await redis_service.publish_event(
        'circuit_breaker_tripped',
        {'reason': reason, 'message': message},
    )
    logger.error(
        'Circuit Breaker acionado (%s): %s',
        reason,
        message,
        extra={'event': 'circuit_breaker_tripped', 'reason': reason},
    )


async def _ensure_wa_connected_or_trip_breaker(
    redis_service: RedisService, evolution_service: EvolutionService
) -> bool:
    cached = await redis_service.get_cached_wa_status()
    if cached is not None and 'connected' in cached:
        connected = bool(cached['connected'])
    else:
        wa_status = await evolution_service.get_connection_state()
        connected = bool(wa_status.connected)
        await redis_service.set_cached_wa_status(
            wa_status.model_dump(), ttl_seconds=15
        )
    if not connected:
        await _trip_circuit_breaker(
            redis_service,
            reason='whatsapp_disconnected',
            message=(
                'Disparos pausados automaticamente: WhatsApp desconectado na Evolution API. '
                'Reconecte antes de retomar para evitar erros em cascata.'
            ),
        )
        return False
    return True


async def _compute_next_send_delay(redis_service: RedisService, brain) -> int:
    batch_count = await redis_service.increment_batch_send_count()
    if batch_count >= BATCH_COOLDOWN_EVERY_N_SENDS:
        await redis_service.reset_batch_send_count()
        cooldown = random.randint(
            BATCH_COOLDOWN_MIN_SECONDS, BATCH_COOLDOWN_MAX_SECONDS
        )
        logger.info(
            'Pausa humanizada de lote atingida (%s envios). Descansando %ss.',
            batch_count,
            cooldown,
            extra={'event': 'batch_cooldown', 'batch_count': batch_count, 'delay': cooldown},
        )
        return cooldown

    min_s = max(10, int(brain.min_interval_sec or 60))
    max_s = max(min_s, int(brain.max_interval_sec or 240))
    return random.randint(min_s, max_s)


async def process_one_dispatch(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_service: RedisService,
    evolution_service: EvolutionService,
    tz_name: str = 'America/Sao_Paulo',
    min_global_gap_sec: int = GLOBAL_MIN_SEND_GAP_SECONDS,
) -> int:
    """Process at most 1 queued lead and return the anti-ban delay in seconds."""
    if not await redis_service.is_worker_running():
        return 5

    gap = await redis_service.seconds_until_global_send_allowed(min_global_gap_sec)
    if gap > 0:
        return gap

    async with session_factory() as db:
        brain = await get_or_create_brain_settings(db)
        if not is_within_business_hours(
            brain.allowed_start_time, brain.allowed_end_time, tz_name
        ):
            return 30

        sent_today = await redis_service.get_daily_stat('sent')
        if sent_today >= brain.max_daily_messages:
            logger.info(
                'Limite diário de disparos atingido (%s).',
                brain.max_daily_messages,
                extra={'event': 'daily_limit_reached', 'limit': brain.max_daily_messages},
            )
            return 60

        reserved_fu_quota = max(0, int(getattr(brain, 'followup_daily_quota', 0) or 0))
        if reserved_fu_quota > 0 and reserved_fu_quota < brain.max_daily_messages:
            initial_cap = brain.max_daily_messages - reserved_fu_quota
            initial_sent_today = await redis_service.get_daily_stat('initial_sent')
            if initial_sent_today >= initial_cap:
                logger.info(
                    'Cota de prospecção inicial atingida (%s/%s) — reservando %s envios para follow-up.',
                    initial_sent_today,
                    initial_cap,
                    reserved_fu_quota,
                    extra={
                        'event': 'initial_quota_reached_reserved_followup',
                        'initial_cap': initial_cap,
                        'reserved_followup': reserved_fu_quota,
                    },
                )
                return 60

        if not await _ensure_wa_connected_or_trip_breaker(redis_service, evolution_service):
            return 30

        lead_id = await redis_service.dequeue_lead()
        if not lead_id:
            return 3

        lock_token = await redis_service.acquire_lead_lock(lead_id, ttl_seconds=45)
        if not lock_token:
            await redis_service.enqueue_lead(lead_id)
            return 2

        try:
            result = await db.execute(select(Lead).where(Lead.id == lead_id))
            lead = result.scalar_one_or_none()
            if (
                lead is None
                or lead.stage != 'na_fila'
                or not lead.ai_active
                or lead.dispatch_error is not None
            ):
                return 1

            templates = brain.templates or []
            if not templates:
                return 10

            # Anti-ban: validate 1 phone just-in-time right before sending instead of bulk bursts
            wa_map = await evolution_service.check_whatsapp_numbers([lead.phone])
            variants = brazil_phone_variants(lead.phone)
            matched = [wa_map[v] for v in variants if v in wa_map]
            if matched and not any(matched):
                lead.stage = 'sem_interesse'
                lead.ai_active = False
                lead.dispatch_error = 'Número sem WhatsApp ativo (validado antes do envio).'
                await db.commit()
                await redis_service.publish_event(
                    'lead_updated',
                    {'lead_id': lead.id, 'stage': 'sem_interesse', 'reason': 'no_whatsapp'},
                )
                logger.info(
                    'Lead %s (%s) sem WhatsApp ativo — pulado antes do envio.',
                    lead.company_name,
                    lead.phone,
                    extra={'event': 'dispatch_skipped_no_wa', 'lead_id': lead.id},
                )
                return 2

            text = choose_first_message(lead, templates, sent_today)

            await redis_service.mark_outgoing_message(lead.id, text)
            sent_ok = await evolution_service.send_text_message(lead.phone, text)
            if not sent_ok:
                await redis_service.increment_daily_stat('evolution_errors', 1)
                consecutive = await redis_service.record_circuit_failure()
                await redis_service.invalidate_wa_status_cache()
                live_status = await evolution_service.get_connection_state()

                if (
                    not live_status.connected
                    or consecutive >= CIRCUIT_BREAKER_MAX_CONSECUTIVE_FAILURES
                ):
                    await redis_service.enqueue_lead(lead.id)
                    reason = (
                        'whatsapp_disconnected'
                        if not live_status.connected
                        else 'consecutive_evolution_failures'
                    )
                    msg = (
                        'WhatsApp desconectou durante o disparo — Worker pausado automaticamente '
                        'para proteger os leads da fila.'
                        if not live_status.connected
                        else f'Worker pausado automaticamente após {consecutive} falhas seguidas na Evolution API.'
                    )
                    await _trip_circuit_breaker(redis_service, reason=reason, message=msg)
                    return 30

                retry_key = f'garimpo:dispatch:retries:{lead.id}'
                retries = int(await redis_service.client.incr(retry_key))
                await redis_service.client.expire(retry_key, 600)
                lead.dispatch_attempts = retries

                if retries <= 3:
                    await db.commit()
                    logger.warning(
                        'Falha ao enviar 1ª mensagem via Evolution API para %s (%s) (tentativa %s/3). Re-enfileirando.',
                        lead.company_name,
                        lead.phone,
                        retries,
                        extra={
                            'event': 'dispatch_retry',
                            'lead_id': lead.id,
                            'attempt': retries,
                        },
                    )
                    await redis_service.enqueue_lead(lead.id)
                    return 15

                lead.dispatch_error = (
                    'Falha após 3 tentativas na Evolution API (número inválido ou WhatsApp desconectado).'
                )
                await db.commit()
                await redis_service.publish_event(
                    'dispatch_failed',
                    {
                        'lead_id': lead.id,
                        'company_name': lead.company_name,
                        'error': lead.dispatch_error,
                    },
                )
                logger.error(
                    'Falha ao enviar 1ª mensagem 3x para %s (%s). Movido para erro de disparo (DLQ).',
                    lead.company_name,
                    lead.phone,
                    extra={'event': 'dispatch_dlq', 'lead_id': lead.id},
                )
                return 10

            await redis_service.client.delete(f'garimpo:dispatch:retries:{lead.id}')
            await redis_service.reset_circuit_failures()
            await redis_service.record_global_send()

            now = datetime.now(timezone.utc)
            db.add(Message(lead_id=lead.id, sender='ai', text=text, created_at=now))
            lead.stage = 'abordado'
            lead.dispatch_error = None
            lead.dispatch_attempts = 0
            lead.last_message_at = now
            await db.commit()

            await redis_service.increment_daily_stat('sent', 1)
            await redis_service.increment_daily_stat('initial_sent', 1)

            delay = await _compute_next_send_delay(redis_service, brain)
            await redis_service.set_next_dispatch_at(time.time() + delay)
            await redis_service.publish_event(
                'lead_dispatched',
                {'lead_id': lead.id, 'next_dispatch_seconds': delay},
            )
            logger.info(
                '1ª mensagem disparada para %s (%s). Próximo disparo em %ss.',
                lead.company_name,
                lead.phone,
                delay,
                extra={'event': 'lead_dispatched', 'lead_id': lead.id, 'delay': delay},
            )
            return delay
        finally:
            await redis_service.release_lead_lock(lead_id, lock_token)


async def process_ready_debounces(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_service: RedisService,
    evolution_service: EvolutionService,
    ai_service: AiSdrService,
    min_reply_gap_sec: int = 18,
) -> int:
    """Process all leads whose inbound message debounce window has expired."""
    ready_ids = await redis_service.get_ready_debounce_lead_ids()
    if not ready_ids:
        return 0

    processed = 0
    for lead_id in ready_ids:
        lock_token = await redis_service.acquire_lead_lock(lead_id, ttl_seconds=45)
        if not lock_token:
            continue

        try:
            buffered = await redis_service.pop_debounce_messages(lead_id)
            if not buffered:
                continue

            async with session_factory() as db:
                result = await db.execute(
                    select(Lead)
                    .options(selectinload(Lead.messages))
                    .where(Lead.id == lead_id)
                )
                lead = result.scalar_one_or_none()
                if lead is None or not lead.ai_active:
                    continue

                brain = await get_or_create_brain_settings(db)
                conn = await get_or_create_connection_settings(db)

                rag_query = '\n'.join(buffered).strip()
                if not rag_query:
                    rag_query = next(
                        (
                            m.text
                            for m in reversed(list(lead.messages))
                            if m.sender == 'lead'
                        ),
                        '',
                    )
                try:
                    retrieved_chunks = await retrieve_relevant_chunks(
                        db,
                        query=rag_query,
                        niche=lead.niche,
                        provider=conn.ai_provider,
                        api_key=conn.ai_api_key,
                        top_k=3,
                    )
                except Exception as rag_exc:
                    logger.warning(
                        'Falha ao consultar RAG para %s (%s) — seguindo sem contexto extra.',
                        lead.company_name,
                        rag_exc,
                    )
                    retrieved_chunks = []

                try:
                    decision = await ai_service.evaluate_conversation(
                        lead=lead,
                        history=list(lead.messages),
                        brain=brain,
                        provider=conn.ai_provider,
                        api_key=conn.ai_api_key,
                        retrieved_chunks=retrieved_chunks,
                    )
                except Exception as exc:
                    await redis_service.increment_daily_stat('ai_errors', 1)
                    retry_key = f'garimpo:debounce:retries:{lead_id}'
                    retries = int(await redis_service.client.incr(retry_key))
                    await redis_service.client.expire(retry_key, 300)
                    if retries <= 3:
                        logger.warning(
                            'Erro ao avaliar IA para %s (tentativa %s/3): %s. Reagendando em 15s.',
                            lead.company_name,
                            retries,
                            exc,
                            extra={
                                'event': 'ai_eval_retry',
                                'lead_id': lead.id,
                                'attempt': retries,
                            },
                        )
                        await redis_service.push_debounce_message(
                            lead_id, '\n'.join(buffered), debounce_seconds=15
                        )
                    else:
                        logger.error(
                            'IA falhou 3x para %s (%s). Desistindo deste turno.',
                            lead.company_name,
                            exc,
                            extra={'event': 'ai_eval_failed', 'lead_id': lead.id},
                        )
                    continue

                await redis_service.client.delete(f'garimpo:debounce:retries:{lead_id}')

                if decision.action == 'reply' and await redis_service.has_pending_debounce(
                    lead_id
                ):
                    logger.info(
                        'Novas mensagens chegaram para %s enquanto a IA gerava resposta; aguardando fim do bloco.',
                        lead.company_name,
                        extra={'event': 'stale_reply_aborted', 'lead_id': lead.id},
                    )
                    continue

                now = datetime.now(timezone.utc)
                if decision.action == 'handoff':
                    if decision.reply_text:
                        await redis_service.mark_outgoing_message(
                            lead.id, decision.reply_text
                        )
                        sent_ok = await evolution_service.send_text_message(
                            lead.phone, decision.reply_text
                        )
                        if sent_ok:
                            db.add(
                                Message(
                                    lead_id=lead.id,
                                    sender='ai',
                                    text=decision.reply_text,
                                    created_at=now,
                                )
                            )
                            await redis_service.increment_daily_stat('sent', 1)
                            await redis_service.record_global_send()
                            await redis_service.reset_circuit_failures()
                            await redis_service.publish_event(
                                'message_sent', {'lead_id': lead.id, 'sender': 'ai'}
                            )
                    lead.ai_active = False
                    lead.stage = 'assumir_conversa'
                    lead.handoff_summary = decision.handoff_summary
                    lead.last_message_at = now
                    await db.commit()

                    await evolution_service.send_hot_lead_alert(
                        alert_phone=conn.alert_phone,
                        company_name=lead.company_name,
                        lead_phone=lead.phone,
                        summary=decision.handoff_summary or 'Lead pediu atendimento humano.',
                    )
                    await redis_service.publish_event(
                        'lead_handoff',
                        {'lead_id': lead.id, 'company_name': lead.company_name},
                    )
                    logger.info(
                        'Transbordo acionado pela IA para %s (%s).',
                        lead.company_name,
                        decision.reason,
                        extra={'event': 'lead_handoff', 'lead_id': lead.id},
                    )
                elif decision.action == 'wrong_channel':
                    alt_suffix = (
                        f' | Canal alternativo: {decision.alternative_channel}'
                        if decision.alternative_channel
                        and decision.alternative_channel.lower() != 'não informado'
                        else ''
                    )
                    summary_text = (
                        decision.handoff_summary
                        or 'Contato informou que este número não atende demandas comerciais.'
                    )
                    lead.ai_active = False
                    lead.stage = 'assumir_conversa'
                    lead.handoff_summary = f'⚠️ [Canal Restrito] {summary_text}{alt_suffix}'
                    lead.last_message_at = now
                    await db.commit()

                    await evolution_service.send_wrong_channel_alert(
                        alert_phone=conn.alert_phone,
                        company_name=lead.company_name,
                        lead_phone=lead.phone,
                        summary=summary_text,
                        alternative_channel=decision.alternative_channel,
                    )
                    await redis_service.publish_event(
                        'lead_wrong_channel',
                        {'lead_id': lead.id, 'company_name': lead.company_name},
                    )
                    logger.info(
                        'Alerta de canal restrito acionado pela IA para %s.',
                        lead.company_name,
                        extra={'event': 'lead_wrong_channel', 'lead_id': lead.id},
                    )
                elif decision.action == 'close_polite':
                    if decision.reply_text:
                        await redis_service.mark_outgoing_message(
                            lead.id, decision.reply_text
                        )
                        sent_ok = await evolution_service.send_text_message(
                            lead.phone, decision.reply_text
                        )
                        if sent_ok:
                            db.add(
                                Message(
                                    lead_id=lead.id,
                                    sender='ai',
                                    text=decision.reply_text,
                                    created_at=now,
                                )
                            )
                            await redis_service.increment_daily_stat('sent', 1)
                            await redis_service.record_global_send()
                            await redis_service.reset_circuit_failures()
                            await redis_service.publish_event(
                                'message_sent', {'lead_id': lead.id, 'sender': 'ai'}
                            )
                    lead.stage = 'sem_interesse'
                    lead.ai_active = False
                    lead.last_message_at = now
                    if decision.reason in ('hard_optout', 'phone_source_optout'):
                        existing_dismissed = await db.execute(
                            select(DismissedProspect.id).where(
                                DismissedProspect.phone == lead.phone
                            )
                        )
                        if existing_dismissed.scalar_one_or_none() is None:
                            db.add(
                                DismissedProspect(
                                    phone=lead.phone,
                                    company_name=lead.company_name,
                                    reason='opt_out_whatsapp',
                                )
                            )
                    await db.commit()
                    await redis_service.publish_event(
                        'lead_updated',
                        {
                            'lead_id': lead.id,
                            'stage': 'sem_interesse',
                            'reason': decision.reason,
                        },
                    )
                    logger.info(
                        'Encerramento educado / opt-out acionado pela IA para %s (%s).',
                        lead.company_name,
                        decision.reason,
                        extra={'event': 'ai_close_polite', 'lead_id': lead.id},
                    )
                elif decision.action == 'ignore':
                    if decision.reason == 'bot_loop_or_deadend_ivr':
                        lead.ai_active = False
                        await db.commit()
                        await redis_service.publish_event(
                            'lead_updated',
                            {
                                'lead_id': lead.id,
                                'ai_active': False,
                                'reason': decision.reason,
                            },
                        )
                        logger.warning(
                            'Loop de bot/URA sem saída detectado para %s — IA pausada automaticamente.',
                            lead.company_name,
                            extra={'event': 'bot_loop_paused', 'lead_id': lead.id},
                        )
                    else:
                        logger.info(
                            'Auto-resposta de ausência/fila detectada para %s (%s) — mantendo IA ativa.',
                            lead.company_name,
                            decision.reason,
                            extra={'event': 'auto_reply_ignored', 'lead_id': lead.id},
                        )
                elif decision.reply_text:
                    if min_reply_gap_sec > 0:
                        reply_gap = await redis_service.seconds_until_global_send_allowed(
                            min_reply_gap_sec
                        )
                        if reply_gap > 0:
                            await asyncio.sleep(min(reply_gap, min_reply_gap_sec))
                    await redis_service.mark_outgoing_message(lead.id, decision.reply_text)
                    sent_ok = await evolution_service.send_text_message(
                        lead.phone, decision.reply_text
                    )
                    if not sent_ok:
                        await redis_service.increment_daily_stat('evolution_errors', 1)
                        retry_key = f'garimpo:debounce:retries:{lead_id}'
                        retries = int(await redis_service.client.incr(retry_key))
                        await redis_service.client.expire(retry_key, 300)
                        if retries <= 3:
                            logger.warning(
                                'Falha ao enviar resposta da IA via Evolution API para %s (tentativa %s/3). Reagendando em 15s.',
                                lead.company_name,
                                retries,
                                extra={
                                    'event': 'ai_send_retry',
                                    'lead_id': lead.id,
                                    'attempt': retries,
                                },
                            )
                            await redis_service.push_debounce_message(
                                lead_id, '\n'.join(buffered), debounce_seconds=15
                            )
                        else:
                            logger.error(
                                'Falha ao enviar resposta da IA 3x para %s. Desistindo deste turno.',
                                lead.company_name,
                                extra={'event': 'ai_send_failed', 'lead_id': lead.id},
                            )
                        continue

                    await redis_service.reset_circuit_failures()
                    await redis_service.record_global_send()
                    db.add(
                        Message(
                            lead_id=lead.id,
                            sender='ai',
                            text=decision.reply_text,
                            created_at=now,
                        )
                    )
                    lead.stage = 'em_conversa_ia'
                    lead.last_message_at = now
                    await db.commit()
                    await redis_service.increment_daily_stat('sent', 1)
                    await redis_service.publish_event(
                        'message_sent', {'lead_id': lead.id, 'sender': 'ai'}
                    )
                    logger.info(
                        'IA respondeu para %s.',
                        lead.company_name,
                        extra={'event': 'ai_replied', 'lead_id': lead.id},
                    )

                processed += 1
        finally:
            await redis_service.release_lead_lock(lead_id, lock_token)

    return processed


async def process_one_followup(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_service: RedisService,
    evolution_service: EvolutionService,
    tz_name: str = 'America/Sao_Paulo',
    now: datetime | None = None,
    min_global_gap_sec: int = GLOBAL_MIN_SEND_GAP_SECONDS,
) -> int:
    """Process at most 1 follow-up (queued manually or automatic next-day track). Returns anti-ban delay or 0 if idle."""
    if not await redis_service.is_followup_worker_running():
        return 0

    gap = await redis_service.seconds_until_global_send_allowed(min_global_gap_sec)
    if gap > 0:
        return gap

    now_utc = now or datetime.now(timezone.utc)
    async with session_factory() as db:
        brain = await get_or_create_brain_settings(db)
        fu_start = (getattr(brain, 'followup_window_start', '') or '').strip()
        fu_end = (getattr(brain, 'followup_window_end', '') or '').strip()
        win_start = fu_start if (fu_start and fu_end) else brain.allowed_start_time
        win_end = fu_end if (fu_start and fu_end) else brain.allowed_end_time
        if not is_within_business_hours(win_start, win_end, tz_name):
            return 0

        sent_today = await redis_service.get_daily_stat('sent')
        if sent_today >= brain.max_daily_messages:
            return 0

        fu_quota = max(0, int(getattr(brain, 'followup_daily_quota', 0) or 0))
        if fu_quota > 0:
            fu_sent_today = await redis_service.get_daily_stat('followups_sent')
            if fu_sent_today >= fu_quota:
                return 0

        if not await _ensure_wa_connected_or_trip_breaker(redis_service, evolution_service):
            return 0

        # 1. Check manually enqueued follow-up batch first
        target_lead_id = await redis_service.dequeue_followup()
        is_manual_queue = target_lead_id is not None

        # 2. If manual queue empty and auto follow-up enabled, pick oldest eligible next-day lead
        if target_lead_id is None and bool(brain.followup_enabled):
            max_fu = max(1, int(brain.max_followups or 2))
            res = await db.execute(
                select(Lead)
                .options(selectinload(Lead.messages))
                .where(
                    Lead.stage.in_(('abordado', 'em_conversa_ia')),
                    Lead.ai_active.is_(True),
                    Lead.dispatch_error.is_(None),
                )
                .order_by(Lead.last_message_at.asc().nullsfirst())
            )
            candidates = list(res.scalars().all())
            scheduled_target_id: str | None = None
            warm_target_id: str | None = None
            fallback_target_id: str | None = None
            for cand in candidates:
                classified = classify_lead_silence(
                    cand, handoff_triggers=brain.handoff_triggers
                )
                if classified is None:
                    continue
                silence_reason, last_out_dt, _ = classified
                is_scheduled = getattr(cand, 'next_followup_at', None) is not None

                # Optional auto-classify as sem_interesse after final follow-up goes unanswered past delay
                if cand.followup_count >= max_fu and not is_scheduled:
                    if bool(brain.followup_auto_no_interest) and is_followup_due(
                        lead=cand,
                        last_outbound_dt=last_out_dt,
                        brain=brain,
                        tz_name=tz_name,
                        now=now_utc,
                    ):
                        cand.stage = 'sem_interesse'
                        cand.ai_active = False
                        await db.commit()
                        await redis_service.publish_event(
                            'lead_updated',
                            {'lead_id': cand.id, 'stage': 'sem_interesse'},
                        )
                        logger.info(
                            'Lead %s classificado automaticamente como sem_interesse após %s lembretes sem retorno.',
                            cand.company_name,
                            cand.followup_count,
                            extra={'event': 'followup_auto_closed', 'lead_id': cand.id},
                        )
                    continue

                if is_followup_due(
                    lead=cand,
                    last_outbound_dt=last_out_dt,
                    brain=brain,
                    tz_name=tz_name,
                    now=now_utc,
                ):
                    if is_scheduled:
                        scheduled_target_id = cand.id
                        break
                    if silence_reason == 'sumiu_conversa' and warm_target_id is None:
                        warm_target_id = cand.id
                    elif fallback_target_id is None:
                        fallback_target_id = cand.id
            target_lead_id = scheduled_target_id or warm_target_id or fallback_target_id

        if not target_lead_id:
            return 0

        lock_token = await redis_service.acquire_lead_lock(target_lead_id, ttl_seconds=45)
        if not lock_token:
            if is_manual_queue:
                await redis_service.enqueue_followup(target_lead_id)
            return 0

        try:
            res = await db.execute(
                select(Lead)
                .options(selectinload(Lead.messages))
                .where(Lead.id == target_lead_id)
            )
            lead = res.scalar_one_or_none()
            if lead is None:
                return 0

            # Re-check silence under lock (in case human replied while queued!)
            if classify_lead_silence(lead, handoff_triggers=brain.handoff_triggers) is None:
                return 0

            sent_ok, _ = await send_followup_to_lead(
                db=db,
                lead=lead,
                brain=brain,
                redis_service=redis_service,
                evolution_service=evolution_service,
            )
            if not sent_ok:
                consecutive = await redis_service.record_circuit_failure()
                await redis_service.invalidate_wa_status_cache()
                live_status = await evolution_service.get_connection_state()
                if (
                    not live_status.connected
                    or consecutive >= CIRCUIT_BREAKER_MAX_CONSECUTIVE_FAILURES
                ):
                    if is_manual_queue:
                        await redis_service.enqueue_followup(target_lead_id)
                    await _trip_circuit_breaker(
                        redis_service,
                        reason=(
                            'whatsapp_disconnected'
                            if not live_status.connected
                            else 'consecutive_evolution_failures'
                        ),
                        message=(
                            'Worker pausado automaticamente durante o follow-up porque o WhatsApp desconectou.'
                            if not live_status.connected
                            else f'Worker pausado automaticamente após {consecutive} falhas seguidas no follow-up.'
                        ),
                    )
                    return 30
                return 15

            delay = await _compute_next_send_delay(redis_service, brain)
            await redis_service.set_next_followup_at(time.time() + delay)
            return delay
        finally:
            await redis_service.release_lead_lock(target_lead_id, lock_token)


async def dispatch_loop(
    redis_service: RedisService, evolution_service: EvolutionService
) -> None:
    settings = get_settings()
    while True:
        try:
            wait_seconds = await process_one_dispatch(
                session_factory=AsyncSessionLocal,
                redis_service=redis_service,
                evolution_service=evolution_service,
                tz_name=settings.timezone,
            )
            await asyncio.sleep(max(1, wait_seconds))
        except Exception as exc:
            logger.exception('Erro no loop de disparos iniciais: %s', exc)
            await asyncio.sleep(5)


async def followup_loop(
    redis_service: RedisService, evolution_service: EvolutionService
) -> None:
    settings = get_settings()
    while True:
        try:
            fu_delay = await process_one_followup(
                session_factory=AsyncSessionLocal,
                redis_service=redis_service,
                evolution_service=evolution_service,
                tz_name=settings.timezone,
            )
            await asyncio.sleep(max(5, fu_delay) if fu_delay > 0 else 5)
        except Exception as exc:
            logger.exception('Erro no loop de follow-up: %s', exc)
            await asyncio.sleep(5)


async def debounce_loop(
    redis_service: RedisService,
    evolution_service: EvolutionService,
    ai_service: AiSdrService,
) -> None:
    while True:
        try:
            await process_ready_debounces(
                session_factory=AsyncSessionLocal,
                redis_service=redis_service,
                evolution_service=evolution_service,
                ai_service=ai_service,
            )
        except Exception as exc:
            logger.exception('Erro no loop de debounce IA: %s', exc)
        await asyncio.sleep(1.5)


async def run_worker() -> None:
    settings = get_settings()
    configure_logging(settings.log_format)

    redis_service = RedisService.from_settings()
    http_client = httpx.AsyncClient(
        timeout=15.0,
        limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
    )
    evolution_service = EvolutionService(http_client=http_client)
    ai_service = AiSdrService()
    await evolution_service.ensure_webhook()
    await reconcile_queued_leads(
        session_factory=AsyncSessionLocal, redis_service=redis_service
    )
    logger.info(
        'Garimpo Worker iniciado (Disparos Iniciais + Follow-up + Debounce IA).',
        extra={'event': 'worker_started'},
    )
    try:
        await asyncio.gather(
            dispatch_loop(redis_service, evolution_service),
            followup_loop(redis_service, evolution_service),
            debounce_loop(redis_service, evolution_service, ai_service),
        )
    finally:
        await http_client.aclose()
        await redis_service.close()


if __name__ == '__main__':
    asyncio.run(run_worker())
