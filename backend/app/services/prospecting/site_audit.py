import asyncio
from urllib.parse import urlparse

import httpx

from app.schemas.lead import SiteDiagnostic
from app.schemas.prospecting import ProspectingCandidateOut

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
    'jurisoft.site',
    'jusbrasil.com.br',
)

CRITICAL_SITE_ISSUES = (
    'Site fora do ar',
    'Sem HTTPS (Não seguro)',
    'Não adaptado p/ celular',
)

WAF_PROTECTED_STATUSES = (401, 403, 405, 429)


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
