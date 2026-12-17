import unicodedata

from app.schemas.prospecting import GatekeeperRisk, LeadTemperature, ProspectingCandidateOut
from app.services.prospecting.phone import is_brazil_mobile_phone
from app.services.prospecting.site_audit import CRITICAL_SITE_ISSUES, is_free_site_url
from app.worker.templates import is_personal_professional_name

KNOWN_FRANCHISE_KEYWORDS = (
    'odontocompany',
    'orthodontic',
    'sorridents',
    'oral sin',
    'oralsin',
    'coife odonto',
    'drogasil',
    'droga raia',
    'pague menos',
    'drogaria sao paulo',
    'smart fit',
    'smartfit',
    'bluefit',
    'localiza',
    'movida',
    'porto seguro',
    'o boticario',
    'cacau show',
    'mcdonald',
    'burger king',
    'subway',
    'outback',
    'carrefour',
    'atacadao',
    'magazine luiza',
    'casas bahia',
    'espacolaser',
    'royal face',
    'botoclinic',
    'mais laser',
    'chilli beans',
    '5asec',
    'wizard',
    'kumon',
    'ccaa',
    'yazigi',
)

CLOSED_BUSINESS_MARKERS = (
    'fechado permanentemente',
    'permanently closed',
    'fechado temporariamente',
    'temporarily closed',
)

HIGH_GATEKEEPER_STRUCTURE_KEYWORDS = (
    'hospital',
    'policlinica',
    'centro medico',
    'pronto socorro',
    'laboratorio',
    'diagnostico',
    'shopping',
    'rede ',
    'franquia',
    'unidades',
    'holding',
    'call center',
)

OWNER_DIRECT_NICHE_HINTS = (
    'ar-condicionado',
    'ar condicionado',
    'refrigeracao',
    'climatizacao',
    'eletric',
    'hidraulic',
    'marcenaria',
    'moveis',
    'arquitet',
    'engenheir',
    'psicolog',
    'nutricion',
    'fisioterap',
    'personal',
    'barbear',
    'salao',
    'esteticista',
    'harmoniz',
    'manutencao',
    'solar',
    'chaveir',
    'vidrac',
)


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize('NFKD', text or '')
    return ''.join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def is_likely_franchise(company_name: str) -> bool:
    """Detect well-known national franchises/chains unlikely to hire local agencies."""
    norm = _normalize_text(company_name)
    return any(keyword in norm for keyword in KNOWN_FRANCHISE_KEYWORDS)


def evaluate_candidate_score(
    candidate: ProspectingCandidateOut,
    *,
    prioritize_owner_direct: bool = False,
) -> ProspectingCandidateOut:
    """Calculate closing probability score (0-100), temperature, and qualification reasons."""
    score = 0
    reasons: list[str] = []

    is_free_site = candidate.is_free_site or (
        candidate.diagnostic == 'so_instagram' and is_free_site_url(candidate.website_url)
    )
    is_mobile = is_brazil_mobile_phone(candidate.phone)
    candidate.is_free_site = is_free_site
    candidate.is_mobile_phone = is_mobile

    site_issues = list(candidate.site_issues or [])
    has_critical_issue = any(issue in CRITICAL_SITE_ISSUES for issue in site_issues)
    weak_site = candidate.diagnostic == 'possui_site' and (
        has_critical_issue or len(site_issues) >= 2
    )
    candidate.weak_site = weak_site

    if is_free_site:
        score += 36
        reasons.append('Site gratuito (alta chance de upgrade)')
    elif candidate.diagnostic == 'sem_site':
        score += 34
        reasons.append('Sem site no Google')
    elif candidate.diagnostic == 'so_instagram':
        score += 32
        reasons.append('Só Instagram/Bio (sem site próprio)')
    elif weak_site:
        if 'Site fora do ar' in site_issues:
            score += 32
        elif (
            'Sem HTTPS (Não seguro)' in site_issues
            or 'Não adaptado p/ celular' in site_issues
        ):
            score += 28
        else:
            score += 24
        for issue in site_issues[:2]:
            reasons.append(issue)
    else:
        reasons.append('Já possui site próprio')
        if site_issues:
            reasons.append(site_issues[0])

    rating = candidate.rating
    reviews = candidate.reviews_count or 0

    if rating is not None:
        if rating >= 4.7:
            score += 14
            reasons.append(f'Excelente nota ({rating:.1f}★)')
        elif rating >= 4.3:
            score += 10
            reasons.append(f'Boa nota ({rating:.1f}★)')
        elif rating >= 4.0:
            score += 6
        else:
            score += 1
            reasons.append(f'Nota baixa ({rating:.1f}★)')

    if 20 <= reviews <= 350:
        score += 20
        reasons.append(f'Negócio consolidado ({reviews} aval.)')
    elif 10 <= reviews < 20:
        score += 14
        reasons.append(f'Negócio ativo ({reviews} aval.)')
    elif 350 < reviews <= 1000:
        score += 12
        reasons.append(f'Alto volume ({reviews} aval.)')
    elif 5 <= reviews < 10:
        score += 8
        reasons.append(f'Em crescimento ({reviews} aval.)')
    elif reviews > 1000:
        score += 6
        reasons.append(f'Grande porte ({reviews} aval.)')
    elif 1 <= reviews < 5:
        score += 3
        reasons.append(f'Poucas avaliações ({reviews})')
    else:
        reasons.append('Sem avaliações no Maps')

    if candidate.has_whatsapp:
        score += 18
        reasons.append('WhatsApp ativo')
    else:
        score -= 25
        reasons.append('Sem WhatsApp no número')

    if is_mobile:
        score += 7
        reasons.append('Celular direto')
    else:
        score += 2
        reasons.append('Telefone fixo')

    if candidate.business_status == 'closed':
        score -= 45
        reasons.append('Fechado no Google Maps')
    else:
        score += 5

    if is_likely_franchise(candidate.company_name):
        score -= 18
        reasons.append('Possível franquia/rede')

    # Direct-to-owner vs receptionist/URA gatekeeper estimation
    norm_name = _normalize_text(candidate.company_name)
    norm_niche = _normalize_text(candidate.niche)
    is_solo_owner = is_personal_professional_name(candidate.company_name, candidate.city)
    is_big_structure = (
        is_likely_franchise(candidate.company_name)
        or any(k in norm_name for k in HIGH_GATEKEEPER_STRUCTURE_KEYWORDS)
        or reviews >= 200
        or (not is_mobile and reviews >= 80)
    )
    niche_is_owner_friendly = any(h in norm_niche for h in OWNER_DIRECT_NICHE_HINTS)

    gatekeeper_risk: GatekeeperRisk
    likely_owner_direct: bool
    if is_big_structure:
        gatekeeper_risk = 'alto'
        likely_owner_direct = False
        if prioritize_owner_direct:
            score -= 12
        reasons.append('Alta chance de recepção/URA')
    elif is_mobile and (
        is_solo_owner
        or (reviews <= 90 and niche_is_owner_friendly)
        or (1 <= reviews <= 65)
    ):
        gatekeeper_risk = 'baixo'
        likely_owner_direct = True
        if prioritize_owner_direct:
            score += 12
        reasons.insert(0, 'Dono direto (baixo filtro)')
    else:
        gatekeeper_risk = 'medio'
        likely_owner_direct = False

    candidate.likely_owner_direct = likely_owner_direct
    candidate.gatekeeper_risk = gatekeeper_risk

    has_digital_opportunity = candidate.diagnostic != 'possui_site' or weak_site
    if candidate.business_status == 'closed':
        score = min(score, 15)
    elif not candidate.has_whatsapp:
        score = min(score, 30)
    elif not has_digital_opportunity:
        score = min(score, 35)

    final_score = max(0, min(100, int(round(score))))

    temperature: LeadTemperature
    if (
        final_score >= 75
        and has_digital_opportunity
        and candidate.has_whatsapp
        and candidate.business_status != 'closed'
    ):
        temperature = 'quente'
    elif (
        final_score >= 45
        and has_digital_opportunity
        and candidate.has_whatsapp
        and candidate.business_status != 'closed'
    ):
        temperature = 'morno'
    else:
        temperature = 'frio'

    candidate.lead_score = final_score
    candidate.temperature = temperature
    candidate.score_reasons = reasons[:5]
    return candidate


def score_and_rank_candidates(
    candidates: list[ProspectingCandidateOut],
    *,
    prioritize_owner_direct: bool = False,
) -> list[ProspectingCandidateOut]:
    """Score all candidates and sort from hottest (highest closing chance) to coldest."""
    scored = [
        evaluate_candidate_score(c, prioritize_owner_direct=prioritize_owner_direct)
        for c in candidates
    ]
    risk_order = {'baixo': 0, 'medio': 1, 'alto': 2}
    if prioritize_owner_direct:
        scored.sort(
            key=lambda c: (
                c.already_queued,
                risk_order.get(c.gatekeeper_risk, 1),
                -c.lead_score,
                -(c.reviews_count or 0),
                -(c.rating or 0.0),
            )
        )
    else:
        scored.sort(
            key=lambda c: (
                -c.lead_score,
                c.already_queued,
                -(c.reviews_count or 0),
                -(c.rating or 0.0),
            )
        )
    return scored
