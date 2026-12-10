from app.services.prospecting.phone import (
    brazil_phone_variants,
    is_brazil_mobile_phone,
    normalize_brazil_phone,
)
from app.services.prospecting.scoring import (
    CLOSED_BUSINESS_MARKERS,
    KNOWN_FRANCHISE_KEYWORDS,
    evaluate_candidate_score,
    is_likely_franchise,
    score_and_rank_candidates,
)
from app.services.prospecting.service import (
    ProspectingService,
    _extract_neighborhood_from_address,
)
from app.services.prospecting.site_audit import (
    CRITICAL_SITE_ISSUES,
    FREE_SITE_BUILDER_DOMAINS,
    SOCIAL_OR_BIO_DOMAINS,
    WAF_PROTECTED_STATUSES,
    audit_candidates_websites,
    audit_website_health,
    classify_website,
    is_free_site_url,
)
from app.services.prospecting.territory import (
    compute_territory_coverage,
    normalize_city_key,
    normalize_company_key,
    normalize_niche_key,
)

__all__ = [
    'SOCIAL_OR_BIO_DOMAINS',
    'FREE_SITE_BUILDER_DOMAINS',
    'KNOWN_FRANCHISE_KEYWORDS',
    'CLOSED_BUSINESS_MARKERS',
    'CRITICAL_SITE_ISSUES',
    'WAF_PROTECTED_STATUSES',
    'normalize_brazil_phone',
    'brazil_phone_variants',
    'is_brazil_mobile_phone',
    'is_free_site_url',
    'classify_website',
    'audit_website_health',
    'audit_candidates_websites',
    'is_likely_franchise',
    'evaluate_candidate_score',
    'score_and_rank_candidates',
    '_extract_neighborhood_from_address',
    'ProspectingService',
    'normalize_city_key',
    'normalize_niche_key',
    'normalize_company_key',
    'compute_territory_coverage',
]
