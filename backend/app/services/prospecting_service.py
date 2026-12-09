import asyncio
import logging
import re
import unicodedata
from urllib.parse import quote_plus, urlparse

import httpx

from app.schemas.lead import SiteDiagnostic
from app.schemas.prospecting import BusinessStatus, LeadTemperature, ProspectingCandidateOut

logger = logging.getLogger('garimpo.prospecting')

SOCIAL_OR_BIO_DOMAINS = (
    'instagram.com',
    'linktr.ee',
    'linktree.com',
    'bio.link',
    'beacons.ai',
    'wa.me',
    'api.whatsapp.com',
    'whatsapp.com',
    'facebook.com',
    'fb.com',
    'tiktok.com',
    'youtube.com',
    'youtu.be',
    'bit.ly',
    'tinyurl.com',
    'taplink.cc',
    'campsite.bio',
    'msha.ke',
    'flow.page',
    'lnk.bio',
    'allmylinks.com',
    'solo.to',
    'hoo.be',
    'card.link',
    'g.page',
    'm.me',
    'linkzo.site',
    'contate.me',
    'whats.link',
    'wa.link',
    'instabio.cc',
    'linkr.bio',
    'linklist.bio',
    'encurtador.com.br',
)

FREE_SITE_BUILDER_DOMAINS = (
    'wixsite.com',
    'canva.site',
    'my.canva.site',
    'sites.google.com',
    'negocio.site',
    'business.site',
    'blogspot.com',
    'wordpress.com',
    'carrd.co',
    'weebly.com',
    'jimdofree.com',
    'webnode.com.br',
    'webnode.page',
    'godaddysites.com',
    'ueniweb.com',
    'ola.click',
    'cardapio.ai',
    'anota.ai',
    'instadelivery.com.br',
    'goomer.app',
    'menudino.com',
    'pedir.site',
    'kyte.site',
)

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


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize('NFKD', text or '')
    return ''.join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _extract_host(url: str | None) -> tuple[str, str, str]:
    cleaned = (url or '').strip()
    if not cleaned:
        return '', '', ''
    if not cleaned.startswith(('http://', 'https://')):
        cleaned = f'https://{cleaned}'
    parsed = urlparse(cleaned)
    host = parsed.netloc.lower().removeprefix('www.')
    return cleaned, host, parsed.path


def is_free_site_url(url: str | None) -> bool:
    """Return True if the URL uses a free/amateur site builder instead of a custom domain."""
    _, host, _ = _extract_host(url)
    if not host:
        return False
    return any(domain in host for domain in FREE_SITE_BUILDER_DOMAINS)


def classify_website(url: str | None) -> tuple[SiteDiagnostic, str | None, str | None]:
    """Classify business web presence into sem_site, so_instagram, or possui_site."""
    if not url or not url.strip():
        return 'sem_site', None, None

    cleaned, host, path = _extract_host(url)

    if any(domain in host for domain in SOCIAL_OR_BIO_DOMAINS):
        handle: str | None = None
        if 'instagram.com' in host:
            parts = [p for p in path.split('/') if p]
            if parts:
                handle = f'@{parts[0]}'
        return 'so_instagram', None, handle

    if any(domain in host for domain in FREE_SITE_BUILDER_DOMAINS):
        return 'so_instagram', cleaned, None

    return 'possui_site', cleaned, None


def is_brazil_mobile_phone(raw_phone: str | None) -> bool:
    """Return True for Brazilian mobile numbers (55 + 2-digit DDD + 9 + 8 digits)."""
    clean = normalize_brazil_phone(raw_phone)
    return len(clean) == 13 and clean.startswith('55') and clean[4] == '9'


def is_likely_franchise(company_name: str) -> bool:
    """Detect well-known national franchises/chains unlikely to hire local agencies."""
    norm = _normalize_text(company_name)
    return any(keyword in norm for keyword in KNOWN_FRANCHISE_KEYWORDS)


CRITICAL_SITE_ISSUES = (
    'Site fora do ar',
    'Sem HTTPS (Não seguro)',
    'Não adaptado p/ celular',
)

WAF_PROTECTED_STATUSES = (401, 403, 405, 429)


async def audit_website_health(url: str, timeout: float = 10.0) -> list[str]:
    """Quickly inspect a business website for redesign opportunities without false-flagging WAFs or slow hosts."""
    cleaned, _, _ = _extract_host(url)
    if not cleaned:
        return []

    issues: list[str] = []
    headers = {
        'User-Agent': (
            'Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36'
        ),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'pt-BR,pt;q=0.9,en;q=0.8',
        'Upgrade-Insecure-Requests': '1',
    }
    client_timeout = httpx.Timeout(connect=5.0, read=timeout, write=5.0, pool=5.0)
    try:
        async with httpx.AsyncClient(
            timeout=client_timeout, follow_redirects=True, verify=True
        ) as client:
            resp = await client.get(cleaned, headers=headers)
            # 401/403/405/429 mean the server is live behind Cloudflare/WAF — NOT offline
            if resp.status_code in WAF_PROTECTED_STATUSES:
                return []
            if resp.status_code in (404, 410) or resp.status_code >= 500:
                return ['Site fora do ar']
            if resp.status_code >= 400:
                return []

            final_url = str(resp.url).lower()
            if final_url.startswith('http://'):
                issues.append('Sem HTTPS (Não seguro)')
            html = (resp.text or '')[:65000].lower()
            if '<html' in html or '<body' in html or '<head' in html:
                if 'name="viewport"' not in html and "name='viewport'" not in html:
                    issues.append('Não adaptado p/ celular')
                if not any(
                    tok in html
                    for tok in ('wa.me', 'api.whatsapp.com', 'whatsapp', 'whats.link')
                ):
                    issues.append('Site sem botão WhatsApp')
    except httpx.TimeoutException:
        issues.append('Site muito lento')
    except httpx.ConnectError as exc:
        err_msg = str(exc).lower()
        if 'ssl' in err_msg or 'certificate' in err_msg or 'tls' in err_msg:
            issues.append('Sem HTTPS (Não seguro)')
        else:
            issues.append('Site fora do ar')
    except Exception:
        return []

    return issues


async def audit_candidates_websites(
    candidates: list[ProspectingCandidateOut], max_concurrent: int = 6
) -> None:
    """Concurrently audit websites of possui_site candidates to surface weak-site redesign leads."""
    targets = [
        c for c in candidates if c.diagnostic == 'possui_site' and c.website_url
    ]
    if not targets:
        return

    sem = asyncio.Semaphore(max_concurrent)

    async def _check(cand: ProspectingCandidateOut) -> None:
        async with sem:
            cand.site_issues = await audit_website_health(cand.website_url or '')

    await asyncio.gather(*[_check(c) for c in targets])


def evaluate_candidate_score(candidate: ProspectingCandidateOut) -> ProspectingCandidateOut:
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

    # 1. Digital gap / pain point (up to 36 pts)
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
        elif 'Sem HTTPS (Não seguro)' in site_issues or 'Não adaptado p/ celular' in site_issues:
            score += 28
        else:
            score += 24
        for issue in site_issues[:2]:
            reasons.append(issue)
    else:
        reasons.append('Já possui site próprio')
        if site_issues:
            reasons.append(site_issues[0])

    # 2. Business health & reputation on Google Maps (up to 34 pts)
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

    # 3. Direct closing channel: WhatsApp + mobile phone (up to 25 pts)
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

    # 4. Operational status & local-business fit (up to 5 pts + penalties)
    if candidate.business_status == 'closed':
        score -= 45
        reasons.append('Fechado no Google Maps')
    else:
        score += 5

    if is_likely_franchise(candidate.company_name):
        score -= 18
        reasons.append('Possível franquia/rede')

    # Hard caps so score and temperature stay aligned for cold/unworkable profiles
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
) -> list[ProspectingCandidateOut]:
    """Score all candidates and sort from hottest (highest closing chance) to coldest."""
    scored = [evaluate_candidate_score(c) for c in candidates]
    scored.sort(
        key=lambda c: (
            -c.lead_score,
            c.already_queued,
            -(c.reviews_count or 0),
            -(c.rating or 0.0),
        )
    )
    return scored


def normalize_brazil_phone(raw_phone: str | None) -> str:
    """Normalize Brazilian phone numbers to digits-only format starting with 55."""
    if not raw_phone:
        return ''
    digits = re.sub(r'\D+', '', raw_phone)
    if not digits:
        return ''
    if digits.startswith('0'):
        digits = digits[1:]
    if not digits.startswith('55') and len(digits) in (10, 11):
        digits = f'55{digits}'
    return digits


def brazil_phone_variants(raw_phone: str | None) -> list[str]:
    """Return both 12-digit and 13-digit Brazilian WhatsApp variants (with/without 9th digit)."""
    clean = normalize_brazil_phone(raw_phone)
    if not clean:
        return []
    variants = [clean]
    if clean.startswith('55'):
        ddd = clean[2:4]
        subscriber = clean[4:]
        if len(subscriber) == 9 and subscriber.startswith('9'):
            without_nine = f'55{ddd}{subscriber[1:]}'
            if without_nine not in variants:
                variants.append(without_nine)
        elif len(subscriber) == 8:
            with_nine = f'55{ddd}9{subscriber}'
            if with_nine not in variants:
                variants.append(with_nine)
    return variants


def _extract_neighborhood_from_address(address: str) -> str:
    if not address:
        return ''
    if ' - ' in address and ',' in address:
        after_dash = address.split(' - ', 1)[1]
        return after_dash.split(',', 1)[0].strip()
    parts = [p.strip() for p in address.split(',') if p.strip()]
    return parts[1] if len(parts) > 1 else ''


class ProspectingService:
    """Fetches local B2B establishments via Playwright (Google Maps), Google Places API, or Serper.dev."""

    async def search(
        self,
        *,
        city: str,
        niche: str,
        limit: int,
        provider: str,
        api_key: str,
        existing_phones: set[str],
        dismissed_phones: set[str] | None = None,
        only_hot: bool = False,
    ) -> list[ProspectingCandidateOut]:
        dismissed = dismissed_phones or set()
        fetch_limit = (
            min(max(limit * 2 + 10, 25), 90)
            if only_hot
            else (min(limit + len(dismissed), 80) if dismissed else limit)
        )

        if provider == 'playwright':
            raw = await self._search_playwright(
                city=city,
                niche=niche,
                limit=fetch_limit,
                existing_phones=existing_phones,
            )
        elif not api_key.strip():
            raw = self._fallback_candidates(
                city=city, niche=niche, limit=fetch_limit, existing_phones=existing_phones
            )
        elif provider == 'serper':
            raw = await self._search_serper(
                city=city,
                niche=niche,
                limit=fetch_limit,
                api_key=api_key,
                existing_phones=existing_phones,
            )
        else:
            raw = await self._search_google_places(
                city=city,
                niche=niche,
                limit=fetch_limit,
                api_key=api_key,
                existing_phones=existing_phones,
            )

        if dismissed:
            raw = [
                c
                for c in raw
                if not (set(brazil_phone_variants(c.phone)) & dismissed)
            ]

        return raw if only_hot else raw[:limit]

    async def _search_playwright(
        self,
        *,
        city: str,
        niche: str,
        limit: int,
        existing_phones: set[str],
    ) -> list[ProspectingCandidateOut]:
        from playwright.async_api import TimeoutError as PlaywrightTimeout
        from playwright.async_api import async_playwright

        query = quote_plus(f'{niche} em {city}')
        maps_url = f'https://www.google.com/maps/search/{query}?hl=pt-BR'
        target_urls_count = min(max(limit + 8, int(limit * 1.45)), 100)

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-dev-shm-usage'],
            )
            context = await browser.new_context(
                locale='pt-BR',
                viewport={'width': 1280, 'height': 900},
            )

            # Block heavy images, fonts, and media to speed up Google Maps scraping
            async def _block_heavy_resources(route):
                if route.request.resource_type in ('image', 'media', 'font'):
                    await route.abort()
                else:
                    await route.continue_()

            await context.route('**/*', _block_heavy_resources)
            page = await context.new_page()

            try:
                await page.goto(maps_url, wait_until='domcontentloaded', timeout=30000)

                for btn_text in ('Aceitar tudo', 'Accept all'):
                    btn = page.locator(f'button:has-text("{btn_text}")').first
                    if await btn.count() > 0 and await btn.is_visible():
                        await btn.click()
                        break

                feed = page.locator('div[role="feed"]').first
                try:
                    await feed.wait_for(state='visible', timeout=15000)
                except PlaywrightTimeout:
                    logger.warning('Feed de resultados do Google Maps não carregou para: %s', query)
                    return []

                place_urls: list[str] = []
                seen_urls: set[str] = set()
                stagnant_scrolls = 0

                while len(place_urls) < target_urls_count and stagnant_scrolls < 10:
                    anchors = await page.locator('a.hfpxzc').all()
                    before_count = len(place_urls)
                    for anchor in anchors:
                        href = await anchor.get_attribute('href')
                        if href and '/maps/place/' in href and href not in seen_urls:
                            seen_urls.add(href)
                            place_urls.append(href)
                            if len(place_urls) >= target_urls_count:
                                break

                    if len(place_urls) >= target_urls_count:
                        break

                    stagnant_scrolls = (
                        stagnant_scrolls + 1 if len(place_urls) == before_count else 0
                    )
                    await feed.evaluate('(el) => el.scrollBy(0, el.scrollHeight)')
                    await page.wait_for_timeout(900)

                await page.close()

                # Scrape place details concurrently with up to 6 tabs
                semaphore = asyncio.Semaphore(6)

                async def _scrape_one(idx: int, place_url: str) -> ProspectingCandidateOut | None:
                    async with semaphore:
                        detail_page = await context.new_page()
                        try:
                            await detail_page.goto(
                                place_url, wait_until='domcontentloaded', timeout=18000
                            )
                            title_el = detail_page.locator('h1.DUwDvf').first
                            await title_el.wait_for(state='visible', timeout=7000)
                            company_name = (await title_el.inner_text()).strip()

                            phone_raw = ''
                            phone_btn = detail_page.locator(
                                'button[data-item-id^="phone:tel:"]'
                            ).first
                            if await phone_btn.count() > 0:
                                data_id = await phone_btn.get_attribute('data-item-id') or ''
                                phone_raw = data_id.replace('phone:tel:', '') or (
                                    await phone_btn.inner_text()
                                )

                            phone = normalize_brazil_phone(phone_raw)
                            if not phone:
                                return None

                            website_href: str | None = None
                            web_link = detail_page.locator('a[data-item-id="authority"]').first
                            if await web_link.count() > 0:
                                website_href = await web_link.get_attribute('href')

                            address_text = ''
                            addr_btn = detail_page.locator('button[data-item-id="address"]').first
                            if await addr_btn.count() > 0:
                                address_text = (await addr_btn.inner_text()).strip()

                            rating: float | None = None
                            reviews_count: int | None = None
                            rating_box = detail_page.locator('div.F7nice').first
                            if await rating_box.count() > 0:
                                rating_text = (await rating_box.inner_text()).strip()
                                match_rating = re.search(r'(\d+[.,]\d+)', rating_text)
                                if match_rating:
                                    rating = float(match_rating.group(1).replace(',', '.'))
                                match_reviews = re.search(r'\((\d[\d\.]*)\)', rating_text)
                                if match_reviews:
                                    reviews_count = int(
                                        match_reviews.group(1).replace('.', '')
                                    )

                            diagnostic, website_url, ig_handle = classify_website(website_href)
                            free_site = is_free_site_url(website_href)

                            business_status: BusinessStatus = 'active'
                            main_panel = detail_page.locator('div[role="main"]').first
                            if await main_panel.count() > 0:
                                panel_text = (await main_panel.inner_text()).lower()
                                if any(marker in panel_text for marker in CLOSED_BUSINESS_MARKERS):
                                    business_status = 'closed'

                            phone_variants = set(brazil_phone_variants(phone))

                            return ProspectingCandidateOut(
                                id=f'pw-{idx + 1}-{phone[-4:]}',
                                company_name=company_name,
                                niche=niche,
                                city=city,
                                neighborhood=_extract_neighborhood_from_address(address_text),
                                phone=phone,
                                website_url=website_url,
                                instagram_handle=ig_handle,
                                maps_url=place_url,
                                diagnostic=diagnostic,
                                rating=rating,
                                reviews_count=reviews_count,
                                has_whatsapp=True,
                                already_queued=bool(phone_variants & existing_phones),
                                is_mobile_phone=is_brazil_mobile_phone(phone),
                                is_free_site=free_site,
                                business_status=business_status,
                            )
                        except Exception as exc:
                            logger.debug('Erro ao ler card %s: %s', place_url, exc)
                            return None
                        finally:
                            await detail_page.close()

                scraped = await asyncio.gather(
                    *[_scrape_one(idx, u) for idx, u in enumerate(place_urls)]
                )

                candidates: list[ProspectingCandidateOut] = []
                seen_phones: set[str] = set()
                for item in scraped:
                    if item is None or item.phone in seen_phones:
                        continue
                    seen_phones.add(item.phone)
                    candidates.append(item)
                    if len(candidates) >= limit:
                        break

                return candidates
            finally:
                await context.close()
                await browser.close()

    async def _search_google_places(
        self,
        *,
        city: str,
        niche: str,
        limit: int,
        api_key: str,
        existing_phones: set[str],
    ) -> list[ProspectingCandidateOut]:
        url = 'https://places.googleapis.com/v1/places:searchText'
        headers = {
            'Content-Type': 'application/json',
            'X-Goog-Api-Key': api_key,
            'X-Goog-FieldMask': (
                'places.id,places.displayName,places.formattedAddress,'
                'places.nationalPhoneNumber,places.internationalPhoneNumber,'
                'places.websiteUri,places.googleMapsUri,places.rating,'
                'places.userRatingCount,places.businessStatus'
            ),
        }
        payload = {
            'textQuery': f'{niche} em {city}',
            'languageCode': 'pt-BR',
            'maxResultCount': min(limit, 20),
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        candidates: list[ProspectingCandidateOut] = []
        for idx, place in enumerate(data.get('places', [])[:limit]):
            phone = normalize_brazil_phone(
                place.get('internationalPhoneNumber') or place.get('nationalPhoneNumber')
            )
            if not phone:
                continue

            raw_website = place.get('websiteUri')
            diagnostic, website_url, ig_handle = classify_website(raw_website)
            free_site = is_free_site_url(raw_website)
            raw_status = str(place.get('businessStatus') or 'OPERATIONAL').upper()
            business_status: BusinessStatus = (
                'closed' if 'CLOSED' in raw_status else 'active'
            )
            address = place.get('formattedAddress', '')
            neighborhood = address.split(',')[1].strip() if ',' in address else ''
            phone_variants = set(brazil_phone_variants(phone))

            company_name = place.get('displayName', {}).get('text', 'Empresa')
            maps_uri = place.get('googleMapsUri') or (
                f'https://www.google.com/maps/search/?api=1&query={quote_plus(f"{company_name} {city}")}'
            )

            candidates.append(
                ProspectingCandidateOut(
                    id=place.get('id') or f'gp-{idx}',
                    company_name=company_name,
                    niche=niche,
                    city=city,
                    neighborhood=neighborhood,
                    phone=phone,
                    website_url=website_url,
                    instagram_handle=ig_handle,
                    maps_url=maps_uri,
                    diagnostic=diagnostic,
                    rating=place.get('rating'),
                    reviews_count=place.get('userRatingCount'),
                    has_whatsapp=True,
                    already_queued=bool(phone_variants & existing_phones),
                    is_mobile_phone=is_brazil_mobile_phone(phone),
                    is_free_site=free_site,
                    business_status=business_status,
                )
            )
        return candidates

    async def _search_serper(
        self,
        *,
        city: str,
        niche: str,
        limit: int,
        api_key: str,
        existing_phones: set[str],
    ) -> list[ProspectingCandidateOut]:
        url = 'https://google.serper.dev/places'
        headers = {'X-API-KEY': api_key, 'Content-Type': 'application/json'}
        payload = {'q': f'{niche} {city}', 'gl': 'br', 'hl': 'pt-br', 'num': min(limit, 20)}

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        candidates: list[ProspectingCandidateOut] = []
        for idx, place in enumerate(data.get('places', [])[:limit]):
            phone = normalize_brazil_phone(place.get('phoneNumber'))
            if not phone:
                continue

            raw_website = place.get('website')
            diagnostic, website_url, ig_handle = classify_website(raw_website)
            free_site = is_free_site_url(raw_website)
            address = place.get('address', '')
            neighborhood = address.split(',')[1].strip() if ',' in address else ''
            phone_variants = set(brazil_phone_variants(phone))

            company_name = place.get('title', 'Empresa')
            cid = place.get('cid')
            maps_uri = (
                f'https://www.google.com/maps?cid={cid}'
                if cid
                else f'https://www.google.com/maps/search/?api=1&query={quote_plus(f"{company_name} {city}")}'
            )

            candidates.append(
                ProspectingCandidateOut(
                    id=str(cid or f'serper-{idx}'),
                    company_name=company_name,
                    niche=niche,
                    city=city,
                    neighborhood=neighborhood,
                    phone=phone,
                    website_url=website_url,
                    instagram_handle=ig_handle,
                    maps_url=maps_uri,
                    diagnostic=diagnostic,
                    rating=place.get('rating'),
                    reviews_count=place.get('ratingCount'),
                    has_whatsapp=True,
                    already_queued=bool(phone_variants & existing_phones),
                    is_mobile_phone=is_brazil_mobile_phone(phone),
                    is_free_site=free_site,
                    business_status='active',
                )
            )
        return candidates

    def _fallback_candidates(
        self,
        *,
        city: str,
        niche: str,
        limit: int,
        existing_phones: set[str],
    ) -> list[ProspectingCandidateOut]:
        """Local deterministic candidates when external search API key is not configured."""
        samples = [
            ('Clínica Odonto Sorriso Vivo', 'Moema', '5511988421094', 'https://instagram.com/odontosorrisovivo', 4.8, 143),
            ('Oficina Precision Car', 'Lapa', '5511987012233', None, 4.6, 92),
            ('Instituto Dental Paulista', 'Bela Vista', '5511976543210', 'https://institutodentalpaulista.com.br', 4.9, 310),
            ('Prime House Soluções', 'Centro', '5511998223190', 'https://linktr.ee/primehouse', 4.7, 48),
            ('Ateliê Renovare', 'Pinheiros', '5511974106599', None, 4.9, 84),
        ]
        results: list[ProspectingCandidateOut] = []
        for idx in range(limit):
            base = samples[idx % len(samples)]
            phone = base[2] if idx < len(samples) else f'55119{81000000 + idx * 173}'
            name = base[0] if idx < len(samples) else f'{niche.title()} Modelo {idx + 1}'
            diagnostic, website_url, ig_handle = classify_website(base[3])
            free_site = is_free_site_url(base[3])
            phone_variants = set(brazil_phone_variants(phone))
            results.append(
                ProspectingCandidateOut(
                    id=f'demo-{idx + 1}',
                    company_name=name,
                    niche=niche,
                    city=city,
                    neighborhood=base[1],
                    phone=phone,
                    website_url=website_url,
                    instagram_handle=ig_handle,
                    maps_url=f'https://www.google.com/maps/search/?api=1&query={quote_plus(f"{name} {city}")}',
                    diagnostic=diagnostic,
                    rating=base[4],
                    reviews_count=base[5],
                    has_whatsapp=True,
                    already_queued=bool(phone_variants & existing_phones),
                    is_mobile_phone=is_brazil_mobile_phone(phone),
                    is_free_site=free_site,
                    business_status='active',
                )
            )
        return results
