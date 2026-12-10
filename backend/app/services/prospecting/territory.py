from datetime import datetime, timezone
import re
import unicodedata

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import DismissedProspect, Lead, ProspectingRun
from app.schemas.prospecting import TerritoryCoverageItem, TerritoryCoverageResponse


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize('NFKD', text or '')
    return ''.join(ch for ch in nfkd if not unicodedata.combining(ch))


def normalize_city_key(city: str) -> str:
    """Normalize city names (strip accents, case, and trailing Brazilian state codes like ', BA')."""
    cleaned = _strip_accents(city).lower().strip()
    cleaned = re.sub(r'\s*[,\-/]\s*[a-z]{2}$', '', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()


def normalize_niche_key(niche: str) -> str:
    """Normalize niche labels (strip accents, case, extra spaces)."""
    cleaned = _strip_accents(niche).lower().strip()
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()


def normalize_company_key(company_name: str) -> str:
    """Normalize company name for fast feed-level duplicate detection."""
    cleaned = _strip_accents(company_name).lower().strip()
    cleaned = re.sub(r'[^a-z0-9\s]', ' ', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _prefer_display_label(current: str, candidate: str) -> str:
    """Prefer accented / properly capitalized display labels over plain lowercase ones."""
    cur_clean = (current or '').strip()
    cand_clean = (candidate or '').strip()
    if not cur_clean:
        return cand_clean
    if not cand_clean:
        return cur_clean
    cur_score = sum(1 for c in cur_clean if c.isupper() or ord(c) > 127)
    cand_score = sum(1 for c in cand_clean if c.isupper() or ord(c) > 127)
    return cand_clean if cand_score > cur_score else cur_clean


async def compute_territory_coverage(db: AsyncSession) -> TerritoryCoverageResponse:
    """Aggregate all prospected/dispatched territories by normalized (city, niche)."""
    leads_res = await db.execute(select(Lead))
    all_leads = list(leads_res.scalars().all())

    runs_res = await db.execute(
        select(ProspectingRun).order_by(ProspectingRun.created_at.desc())
    )
    all_runs = list(runs_res.scalars().all())

    dismissed_count_res = await db.execute(select(func.count(DismissedProspect.id)))
    total_dismissed = int(dismissed_count_res.scalar() or 0)

    buckets: dict[tuple[str, str], dict] = {}

    def _get_bucket(city: str, niche: str) -> dict:
        c_norm = normalize_city_key(city) or 'desconhecida'
        n_norm = normalize_niche_key(niche) or 'geral'
        key = (c_norm, n_norm)
        if key not in buckets:
            buckets[key] = {
                'key': f'{c_norm}::{n_norm}',
                'city': city.strip(),
                'niche': niche.strip(),
                'city_norm': c_norm,
                'niche_norm': n_norm,
                'total_leads': 0,
                'na_fila': 0,
                'abordado': 0,
                'em_conversa_ia': 0,
                'assumir_conversa': 0,
                'proposta_fechado': 0,
                'sem_interesse': 0,
                'searches_count': 0,
                'last_searched_at': None,
                'last_dispatched_at': None,
                'exhausted': False,
                'neighborhoods': set(),
            }
        else:
            buckets[key]['city'] = _prefer_display_label(buckets[key]['city'], city)
            buckets[key]['niche'] = _prefer_display_label(buckets[key]['niche'], niche)
        return buckets[key]

    total_dispatched = 0
    for lead in all_leads:
        b = _get_bucket(lead.city, lead.niche)
        b['total_leads'] += 1
        if lead.stage in (
            'na_fila',
            'abordado',
            'em_conversa_ia',
            'assumir_conversa',
            'proposta_fechado',
            'sem_interesse',
        ):
            b[lead.stage] += 1

        if lead.stage != 'na_fila':
            total_dispatched += 1
            dt = _as_utc(lead.last_message_at or lead.updated_at or lead.created_at)
            if dt and (b['last_dispatched_at'] is None or dt > b['last_dispatched_at']):
                b['last_dispatched_at'] = dt

        nb = (lead.neighborhood or '').strip()
        if nb:
            b['neighborhoods'].add(nb)

    # Runs are already sorted newest first
    seen_latest_run: set[tuple[str, str]] = set()
    for run in all_runs:
        b = _get_bucket(run.city, run.niche)
        b['searches_count'] += 1
        r_dt = _as_utc(run.created_at)
        if r_dt and (b['last_searched_at'] is None or r_dt > b['last_searched_at']):
            b['last_searched_at'] = r_dt
        pair = (b['city_norm'], b['niche_norm'])
        if pair not in seen_latest_run:
            seen_latest_run.add(pair)
            b['exhausted'] = bool(run.exhausted)

    items: list[TerritoryCoverageItem] = []
    for b in buckets.values():
        dispatched_total = (
            b['abordado']
            + b['em_conversa_ia']
            + b['assumir_conversa']
            + b['proposta_fechado']
            + b['sem_interesse']
        )
        replied_total = (
            b['em_conversa_ia'] + b['assumir_conversa'] + b['proposta_fechado']
        )
        status = 'saturado' if b['exhausted'] else 'em_andamento'
        items.append(
            TerritoryCoverageItem(
                key=b['key'],
                city=b['city'],
                niche=b['niche'],
                city_norm=b['city_norm'],
                niche_norm=b['niche_norm'],
                total_leads=b['total_leads'],
                na_fila=b['na_fila'],
                abordado=b['abordado'],
                em_conversa_ia=b['em_conversa_ia'],
                assumir_conversa=b['assumir_conversa'],
                proposta_fechado=b['proposta_fechado'],
                sem_interesse=b['sem_interesse'],
                dispatched_total=dispatched_total,
                replied_total=replied_total,
                searches_count=b['searches_count'],
                last_searched_at=b['last_searched_at'],
                last_dispatched_at=b['last_dispatched_at'],
                exhausted=b['exhausted'],
                status=status,
                neighborhoods=sorted(b['neighborhoods'])[:12],
            )
        )

    items.sort(
        key=lambda x: (
            -(x.total_leads),
            -(x.last_dispatched_at.timestamp() if x.last_dispatched_at else 0.0),
            -(x.last_searched_at.timestamp() if x.last_searched_at else 0.0),
        )
    )

    return TerritoryCoverageResponse(
        total_territories=len(items),
        total_unique_leads=len(all_leads),
        total_dispatched=total_dispatched,
        total_dismissed=total_dismissed,
        territories=items,
    )
