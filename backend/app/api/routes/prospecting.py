import asyncio
from collections.abc import Awaitable, Callable
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_evolution_service,
    get_prospecting_service,
    get_redis_service,
)
from app.db.session import AsyncSessionLocal, get_db
from app.models.lead import DismissedProspect, Lead, ProspectingRun
from app.schemas.prospecting import (
    BatchQueueRequest,
    BatchQueueResponse,
    DismissedProspectCreate,
    DismissedProspectOut,
    ProspectingCandidateOut,
    ProspectingJobOut,
    ProspectingRunOut,
    ProspectingSearchRequest,
    TerritoryCoverageResponse,
)
from app.services.defaults import get_or_create_connection_settings
from app.services.evolution_service import EvolutionService
from app.services.prospecting_service import (
    ProspectingService,
    audit_candidates_websites,
    brazil_phone_variants,
    compute_territory_coverage,
    normalize_brazil_phone,
    normalize_city_key,
    normalize_company_key,
    normalize_niche_key,
    score_and_rank_candidates,
)
from app.services.redis_service import RedisService

logger = logging.getLogger('garimpo.prospecting')
router = APIRouter(prefix='/prospecting', tags=['Prospecção'])

# Keep strong references to background tasks by job_id so GC does not drop them and users can cancel them
_ACTIVE_JOBS: dict[str, asyncio.Task[None]] = {}

ProgressCallback = Callable[[int, str, str], Awaitable[None]]


async def _execute_prospecting_pipeline(
    *,
    payload: ProspectingSearchRequest,
    provider: str,
    api_key: str,
    existing_phones: set[str],
    dismissed_phones: set[str],
    existing_company_keys: set[str],
    prospecting_service: ProspectingService,
    evolution_service: EvolutionService,
    redis_service: RedisService,
    on_progress: ProgressCallback | None = None,
) -> tuple[list[ProspectingCandidateOut], int, bool]:
    if on_progress:
        mode_hint = ' (pulando locais já abordados)' if payload.skip_already_contacted else ''
        await on_progress(
            12,
            'search',
            f'Extraindo empresas de "{payload.niche}" em {payload.city}{mode_hint}...',
        )

    candidates = await prospecting_service.search(
        city=payload.city,
        niche=payload.niche,
        limit=payload.limit,
        provider=provider,
        api_key=api_key,
        existing_phones=existing_phones,
        dismissed_phones=dismissed_phones,
        existing_company_keys=existing_company_keys,
        only_hot=payload.only_hot,
        skip_already_contacted=payload.skip_already_contacted,
    )
    skipped_contacted = int(getattr(prospecting_service, 'last_skipped_contacted', 0) or 0)
    exhausted = bool(getattr(prospecting_service, 'last_feed_exhausted', False))

    if candidates:
        if payload.verify_whatsapp:
            if on_progress:
                await on_progress(
                    48,
                    'whatsapp',
                    f'Verificando WhatsApp ativo para {len(candidates)} empresas inéditas (em micro-lotes)...',
                )
            wa_map: dict[str, bool] = {}
            chunk_size = 15
            phones = [c.phone for c in candidates]
            for idx in range(0, len(phones), chunk_size):
                chunk = phones[idx : idx + chunk_size]
                wa_map.update(await evolution_service.check_whatsapp_numbers(chunk))
                if idx + chunk_size < len(phones):
                    await asyncio.sleep(0.4)
            for c in candidates:
                variants = brazil_phone_variants(c.phone)
                matched = [wa_map[v] for v in variants if v in wa_map]
                c.has_whatsapp = any(matched) if matched else True
        else:
            if on_progress:
                await on_progress(
                    48,
                    'whatsapp',
                    'Modo anti-ban ativo: validação de WhatsApp ocorrerá 1 a 1 antes do envio...',
                )
            for c in candidates:
                c.has_whatsapp = True

        if payload.audit_websites:
            if on_progress:
                await on_progress(
                    68,
                    'audit',
                    'Auditando sites (velocidade, HTTPS e disponibilidade)...',
                )
            await audit_candidates_websites(candidates)

        if on_progress:
            await on_progress(86, 'scoring', 'Calculando score de conversão e ranqueando...')

        candidates = score_and_rank_candidates(
            candidates,
            prioritize_owner_direct=payload.prioritize_owner_direct,
        )

        if payload.only_hot:
            hot_only = [
                c
                for c in candidates
                if not c.already_queued
                and c.has_whatsapp
                and c.business_status != 'closed'
                and (c.diagnostic != 'possui_site' or c.weak_site)
                and c.temperature == 'quente'
            ]
            if len(hot_only) >= payload.limit:
                candidates = hot_only[: payload.limit]
            else:
                warm_fill = [
                    c
                    for c in candidates
                    if not c.already_queued
                    and c.has_whatsapp
                    and c.business_status != 'closed'
                    and (c.diagnostic != 'possui_site' or c.weak_site)
                    and c.temperature == 'morno'
                ]
                candidates = (hot_only + warm_fill)[: payload.limit]
        else:
            candidates = candidates[: payload.limit]

        await redis_service.increment_daily_stat('extracted', len(candidates))

    if payload.skip_already_contacted and len(candidates) == 0 and skipped_contacted > 0:
        exhausted = True

    return candidates, skipped_contacted, exhausted


async def _load_known_prospecting_sets(
    db: AsyncSession, city: str
) -> tuple[set[str], set[str], set[str]]:
    target_city_norm = normalize_city_key(city)

    existing_result = await db.execute(select(Lead.phone, Lead.company_name, Lead.city))
    existing_phones: set[str] = set()
    existing_company_keys: set[str] = set()
    for phone, company_name, lead_city in existing_result.all():
        existing_phones.update(brazil_phone_variants(phone))
        if normalize_city_key(lead_city) == target_city_norm:
            key = normalize_company_key(company_name)
            if key:
                existing_company_keys.add(key)

    dismissed_result = await db.execute(
        select(DismissedProspect.phone, DismissedProspect.company_name)
    )
    dismissed_phones: set[str] = set()
    for phone, company_name in dismissed_result.all():
        dismissed_phones.update(brazil_phone_variants(phone))
        key = normalize_company_key(company_name)
        if key:
            existing_company_keys.add(key)

    return existing_phones, dismissed_phones, existing_company_keys


async def _record_prospecting_run(
    db: AsyncSession,
    *,
    payload: ProspectingSearchRequest,
    candidates: list[ProspectingCandidateOut],
    skipped_contacted: int,
    exhausted: bool,
) -> None:
    new_found = sum(1 for c in candidates if not c.already_queued)
    run = ProspectingRun(
        city=payload.city.strip(),
        niche=payload.niche.strip(),
        city_norm=normalize_city_key(payload.city) or 'desconhecida',
        niche_norm=normalize_niche_key(payload.niche) or 'geral',
        requested_limit=payload.limit,
        only_hot=payload.only_hot,
        total_found=len(candidates),
        new_found=new_found,
        skipped_contacted=skipped_contacted,
        exhausted=exhausted,
    )
    db.add(run)
    await db.commit()


@router.get('/coverage', response_model=TerritoryCoverageResponse)
async def get_territory_coverage(
    db: AsyncSession = Depends(get_db),
) -> TerritoryCoverageResponse:
    """Return full territory control map of cities & niches already prospected and dispatched."""
    return await compute_territory_coverage(db)


@router.get('/runs', response_model=list[ProspectingRunOut])
async def list_prospecting_runs(
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
) -> list[ProspectingRunOut]:
    """Return recent persisted prospecting search runs for daily history tracking."""
    safe_limit = max(1, min(limit, 300))
    res = await db.execute(
        select(ProspectingRun)
        .order_by(ProspectingRun.created_at.desc())
        .limit(safe_limit)
    )
    return [ProspectingRunOut.model_validate(item) for item in res.scalars().all()]


@router.post('/search', response_model=list[ProspectingCandidateOut])
async def search_prospects(
    payload: ProspectingSearchRequest,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
    prospecting_service: ProspectingService = Depends(get_prospecting_service),
    evolution_service: EvolutionService = Depends(get_evolution_service),
) -> list[ProspectingCandidateOut]:
    conn = await get_or_create_connection_settings(db)
    existing_phones, dismissed_phones, existing_company_keys = (
        await _load_known_prospecting_sets(db, payload.city)
    )
    candidates, skipped_contacted, exhausted = await _execute_prospecting_pipeline(
        payload=payload,
        provider=conn.search_provider,
        api_key=conn.search_api_key,
        existing_phones=existing_phones,
        dismissed_phones=dismissed_phones,
        existing_company_keys=existing_company_keys,
        prospecting_service=prospecting_service,
        evolution_service=evolution_service,
        redis_service=redis_service,
    )
    await _record_prospecting_run(
        db,
        payload=payload,
        candidates=candidates,
        skipped_contacted=skipped_contacted,
        exhausted=exhausted,
    )
    return candidates


@router.post(
    '/jobs',
    response_model=ProspectingJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_prospecting_job(
    payload: ProspectingSearchRequest,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
    prospecting_service: ProspectingService = Depends(get_prospecting_service),
    evolution_service: EvolutionService = Depends(get_evolution_service),
) -> ProspectingJobOut:
    """Start an asynchronous prospecting job with real-time progress tracked in Redis."""
    conn = await get_or_create_connection_settings(db)
    existing_phones, dismissed_phones, existing_company_keys = (
        await _load_known_prospecting_sets(db, payload.city)
    )

    job_id = str(uuid.uuid4())
    initial = ProspectingJobOut(
        job_id=job_id,
        status='running',
        progress=5,
        step='queued',
        message=f'Iniciando garimpo de "{payload.niche}" em {payload.city}...',
    )
    await redis_service.set_prospecting_job(job_id, initial.model_dump())

    provider = conn.search_provider
    api_key = conn.search_api_key

    async def _runner() -> None:
        async def _update(progress: int, step: str, message: str) -> None:
            state = ProspectingJobOut(
                job_id=job_id,
                status='running',
                progress=progress,
                step=step,
                message=message,
            )
            await redis_service.set_prospecting_job(job_id, state.model_dump())
            await redis_service.publish_event(
                'prospecting_progress',
                {'job_id': job_id, 'progress': progress, 'step': step, 'message': message},
            )

        try:
            candidates, skipped_contacted, exhausted = await _execute_prospecting_pipeline(
                payload=payload,
                provider=provider,
                api_key=api_key,
                existing_phones=existing_phones,
                dismissed_phones=dismissed_phones,
                existing_company_keys=existing_company_keys,
                prospecting_service=prospecting_service,
                evolution_service=evolution_service,
                redis_service=redis_service,
                on_progress=_update,
            )

            try:
                async with AsyncSessionLocal() as bg_db:
                    await _record_prospecting_run(
                        bg_db,
                        payload=payload,
                        candidates=candidates,
                        skipped_contacted=skipped_contacted,
                        exhausted=exhausted,
                    )
            except Exception:
                # Best-effort persistence in background task (e.g. in-memory sqlite test DB)
                pass

            skip_note = (
                f' ({skipped_contacted} já prospectados/descartados pulados)'
                if skipped_contacted > 0
                else ''
            )
            summary_msg = (
                f'Região esgotada nesta busca — todas as empresas encontradas já foram prospectadas{skip_note}.'
                if len(candidates) == 0 and skipped_contacted > 0
                else f'{len(candidates)} oportunidades inéditas encontradas{skip_note}.'
            )

            done = ProspectingJobOut(
                job_id=job_id,
                status='completed',
                progress=100,
                step='done',
                message=summary_msg,
                total_found=len(candidates),
                skipped_already_contacted=skipped_contacted,
                exhausted=exhausted,
                results=candidates,
            )
            await redis_service.set_prospecting_job(job_id, done.model_dump())
            await redis_service.publish_event(
                'prospecting_completed',
                {
                    'job_id': job_id,
                    'total_found': len(candidates),
                    'skipped_already_contacted': skipped_contacted,
                    'exhausted': exhausted,
                },
            )
        except asyncio.CancelledError:
            cancelled = ProspectingJobOut(
                job_id=job_id,
                status='cancelled',
                progress=0,
                step='cancelled',
                message='Busca interrompida pelo usuário.',
            )
            await redis_service.set_prospecting_job(job_id, cancelled.model_dump())
            await redis_service.publish_event(
                'prospecting_cancelled', {'job_id': job_id}
            )
            logger.info(
                'Job de prospecção cancelado pelo usuário.',
                extra={'event': 'prospecting_job_cancelled', 'job_id': job_id},
            )
            return
        except Exception as exc:
            logger.exception(
                'Erro ao executar job de prospecção',
                extra={'event': 'prospecting_job_failed', 'job_id': job_id},
            )
            failed = ProspectingJobOut(
                job_id=job_id,
                status='failed',
                progress=100,
                step='error',
                message='Falha ao concluir a prospecção.',
                error=str(exc),
            )
            await redis_service.set_prospecting_job(job_id, failed.model_dump())
            await redis_service.publish_event(
                'prospecting_failed', {'job_id': job_id, 'error': str(exc)}
            )

    task = asyncio.create_task(_runner())
    _ACTIVE_JOBS[job_id] = task
    task.add_done_callback(lambda _t, jid=job_id: _ACTIVE_JOBS.pop(jid, None))
    return initial


@router.post('/jobs/{job_id}/cancel', response_model=ProspectingJobOut)
async def cancel_prospecting_job(
    job_id: str,
    redis_service: RedisService = Depends(get_redis_service),
) -> ProspectingJobOut:
    """Cancel an in-flight asynchronous prospecting job immediately."""
    task = _ACTIVE_JOBS.get(job_id)
    if task is not None and not task.done():
        task.cancel()

    existing = await redis_service.get_prospecting_job(job_id)
    if existing is None and task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Job de prospecção não encontrado ou expirado.',
        )

    cancelled = ProspectingJobOut(
        job_id=job_id,
        status='cancelled',
        progress=int(existing.get('progress', 0)) if existing else 0,
        step='cancelled',
        message='Busca interrompida pelo usuário.',
    )
    await redis_service.set_prospecting_job(job_id, cancelled.model_dump())
    await redis_service.publish_event('prospecting_cancelled', {'job_id': job_id})
    return cancelled


@router.get('/jobs/{job_id}', response_model=ProspectingJobOut)
async def get_prospecting_job(
    job_id: str,
    redis_service: RedisService = Depends(get_redis_service),
) -> ProspectingJobOut:
    data = await redis_service.get_prospecting_job(job_id)
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Job de prospecção não encontrado ou expirado.',
        )
    return ProspectingJobOut.model_validate(data)


@router.get('/blacklist', response_model=list[DismissedProspectOut])
async def list_blacklist(
    db: AsyncSession = Depends(get_db),
) -> list[DismissedProspectOut]:
    result = await db.execute(
        select(DismissedProspect).order_by(DismissedProspect.created_at.desc())
    )
    return [DismissedProspectOut.model_validate(item) for item in result.scalars().all()]


@router.post('/blacklist', response_model=DismissedProspectOut)
async def add_to_blacklist(
    payload: DismissedProspectCreate,
    db: AsyncSession = Depends(get_db),
) -> DismissedProspectOut:
    phone = normalize_brazil_phone(payload.phone)
    if not phone:
        raise HTTPException(status_code=400, detail='Telefone inválido.')

    variants = brazil_phone_variants(phone)
    existing = await db.execute(
        select(DismissedProspect).where(DismissedProspect.phone.in_(variants))
    )
    found = existing.scalar_one_or_none()
    if found is not None:
        return DismissedProspectOut.model_validate(found)

    entry = DismissedProspect(
        phone=phone,
        company_name=payload.company_name.strip(),
        reason=payload.reason.strip(),
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return DismissedProspectOut.model_validate(entry)


@router.delete('/blacklist/{item_id}')
async def remove_from_blacklist(
    item_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    result = await db.execute(
        select(DismissedProspect).where(DismissedProspect.id == item_id)
    )
    item = result.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail='Registro não encontrado na blacklist.')
    await db.delete(item)
    await db.commit()
    return {'deleted': True}


@router.post('/queue', response_model=BatchQueueResponse)
async def enqueue_prospects(
    payload: BatchQueueRequest,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
) -> BatchQueueResponse:
    existing_result = await db.execute(select(Lead.phone))
    existing_phones: set[str] = set()
    for row in existing_result.all():
        existing_phones.update(brazil_phone_variants(row[0]))

    created_ids: list[str] = []
    skipped = 0

    for item in payload.candidates:
        phone = normalize_brazil_phone(item.phone)
        variants = set(brazil_phone_variants(phone))
        if not phone or (variants & existing_phones):
            skipped += 1
            continue

        lead = Lead(
            company_name=item.company_name,
            niche=item.niche,
            city=item.city,
            neighborhood=item.neighborhood,
            phone=phone,
            website_url=item.website_url,
            instagram_handle=item.instagram_handle,
            diagnostic=item.diagnostic,
            target_service=item.target_service,
            stage='na_fila',
            ai_active=True,
            rating=item.rating,
            reviews_count=item.reviews_count,
        )
        db.add(lead)
        await db.flush()
        existing_phones.update(variants)
        created_ids.append(lead.id)

    await db.commit()

    for lead_id in created_ids:
        await redis_service.enqueue_lead(lead_id)

    if created_ids:
        await redis_service.publish_event(
            'leads_enqueued', {'count': len(created_ids), 'lead_ids': created_ids}
        )

    return BatchQueueResponse(
        enqueued_count=len(created_ids),
        skipped_duplicates=skipped,
        lead_ids=created_ids,
    )
