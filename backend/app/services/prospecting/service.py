import asyncio
import logging
import re
from urllib.parse import quote_plus

import httpx

from app.schemas.prospecting import BusinessStatus, ProspectingCandidateOut
from app.services.prospecting.phone import (
    brazil_phone_variants,
    is_brazil_mobile_phone,
    normalize_brazil_phone,
)
from app.services.prospecting.scoring import (
    CLOSED_BUSINESS_MARKERS,
    score_and_rank_candidates,
)
from app.services.prospecting.site_audit import classify_website, is_free_site_url
from app.services.prospecting.territory import normalize_company_key

logger = logging.getLogger('garimpo.prospecting')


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

    def __init__(self) -> None:
        self.last_skipped_contacted: int = 0
        self.last_feed_exhausted: bool = False
        self._current_skip_company_keys: set[str] = set()
        self._current_skip_already_contacted: bool = False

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
        existing_company_keys: set[str] | None = None,
        only_hot: bool = False,
        skip_already_contacted: bool = True,
    ) -> list[ProspectingCandidateOut]:
        dismissed = dismissed_phones or set()
        known_names = existing_company_keys or set()
        self.last_skipped_contacted = 0
        self.last_feed_exhausted = False

        extra_buffer = (
            min(len(known_names) + len(dismissed), 60)
            if skip_already_contacted
            else len(dismissed)
        )
        fetch_limit = (
            min(max(limit * 2 + 12, limit + extra_buffer + 10), 110)
            if only_hot
            else (
                min(limit + extra_buffer + 8, 100)
                if (skip_already_contacted and (existing_phones or known_names or dismissed))
                else (min(limit + len(dismissed), 80) if dismissed else limit)
            )
        )

        self._current_skip_company_keys = known_names if skip_already_contacted else set()
        self._current_skip_already_contacted = skip_already_contacted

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

        filtered: list[ProspectingCandidateOut] = []
        skipped_here = 0
        for c in raw:
            variants = set(brazil_phone_variants(c.phone))
            if dismissed and (variants & dismissed):
                skipped_here += 1
                continue
            is_contacted = (
                bool(c.already_queued)
                or bool(variants & existing_phones)
                or (
                    bool(known_names)
                    and normalize_company_key(c.company_name) in known_names
                )
            )
            if is_contacted:
                c.already_queued = True
                if skip_already_contacted:
                    skipped_here += 1
                    continue
            filtered.append(c)

        self.last_skipped_contacted += skipped_here
        if skip_already_contacted and len(filtered) < limit:
            self.last_feed_exhausted = True

        return filtered if only_hot else filtered[:limit]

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
        skip_names = self._current_skip_company_keys
        skip_already_contacted = self._current_skip_already_contacted
        target_urls_count = min(max(limit + 8, int(limit * 1.45)), 120)
        max_stagnant_scrolls = 14 if skip_already_contacted else 10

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
                skipped_feed_urls = 0
                stagnant_scrolls = 0

                while len(place_urls) < target_urls_count and stagnant_scrolls < max_stagnant_scrolls:
                    anchors = await page.locator('a.hfpxzc').all()
                    before_seen = len(seen_urls)
                    for anchor in anchors:
                        href = await anchor.get_attribute('href')
                        if not href or '/maps/place/' not in href or href in seen_urls:
                            continue
                        seen_urls.add(href)

                        # Fast feed-level skip: avoid opening tabs for businesses already prospected/dismissed
                        if skip_already_contacted and skip_names:
                            aria_name = (await anchor.get_attribute('aria-label') or '').strip()
                            if aria_name and normalize_company_key(aria_name) in skip_names:
                                skipped_feed_urls += 1
                                continue

                        place_urls.append(href)
                        if len(place_urls) >= target_urls_count:
                            break

                    if len(place_urls) >= target_urls_count:
                        break

                    stagnant_scrolls = (
                        stagnant_scrolls + 1 if len(seen_urls) == before_seen else 0
                    )
                    await feed.evaluate('(el) => el.scrollBy(0, el.scrollHeight)')
                    await page.wait_for_timeout(900)

                self.last_skipped_contacted += skipped_feed_urls
                if stagnant_scrolls >= max_stagnant_scrolls and len(place_urls) < limit:
                    self.last_feed_exhausted = True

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
                                if reviews_count is None:
                                    rev_el = rating_box.locator(
                                        '[aria-label*="avaliaç"], [aria-label*="review"]'
                                    ).first
                                    if await rev_el.count() > 0:
                                        aria_rev = (await rev_el.get_attribute('aria-label')) or ''
                                        m_aria = re.search(r'(\d[\d\.]*)', aria_rev)
                                        if m_aria:
                                            reviews_count = int(m_aria.group(1).replace('.', ''))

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
