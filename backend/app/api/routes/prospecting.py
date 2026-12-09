from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_evolution_service,
    get_prospecting_service,
    get_redis_service,
)
from app.db.session import get_db
from app.models.lead import DismissedProspect, Lead
from app.schemas.prospecting import (
    BatchQueueRequest,
    BatchQueueResponse,
    DismissedProspectCreate,
    DismissedProspectOut,
    ProspectingCandidateOut,
    ProspectingSearchRequest,
)
from app.services.defaults import get_or_create_connection_settings
from app.services.evolution_service import EvolutionService
from app.services.prospecting_service import (
    ProspectingService,
    audit_candidates_websites,
    brazil_phone_variants,
    normalize_brazil_phone,
    score_and_rank_candidates,
)
from app.services.redis_service import RedisService

router = APIRouter(prefix='/prospecting', tags=['Prospecção'])


@router.post('/search', response_model=list[ProspectingCandidateOut])
async def search_prospects(
    payload: ProspectingSearchRequest,
    db: AsyncSession = Depends(get_db),
    redis_service: RedisService = Depends(get_redis_service),
    prospecting_service: ProspectingService = Depends(get_prospecting_service),
    evolution_service: EvolutionService = Depends(get_evolution_service),
) -> list[ProspectingCandidateOut]:
    conn = await get_or_create_connection_settings(db)
    existing_result = await db.execute(select(Lead.phone))
    existing_phones: set[str] = set()
    for row in existing_result.all():
        existing_phones.update(brazil_phone_variants(row[0]))

    dismissed_result = await db.execute(select(DismissedProspect.phone))
    dismissed_phones: set[str] = set()
    for row in dismissed_result.all():
        dismissed_phones.update(brazil_phone_variants(row[0]))

    candidates = await prospecting_service.search(
        city=payload.city,
        niche=payload.niche,
        limit=payload.limit,
        provider=conn.search_provider,
        api_key=conn.search_api_key,
        existing_phones=existing_phones,
        dismissed_phones=dismissed_phones,
        only_hot=payload.only_hot,
    )

    if candidates:
        wa_map = await evolution_service.check_whatsapp_numbers(
            [c.phone for c in candidates]
        )
        for c in candidates:
            variants = brazil_phone_variants(c.phone)
            matched = [wa_map[v] for v in variants if v in wa_map]
            c.has_whatsapp = any(matched) if matched else True

        if payload.audit_websites:
            await audit_candidates_websites(candidates)

        candidates = score_and_rank_candidates(candidates)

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

    return candidates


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

    return BatchQueueResponse(
        enqueued_count=len(created_ids),
        skipped_duplicates=skipped,
        lead_ids=created_ids,
    )
