import re
from urllib.parse import urlparse

from app.models.lead import Lead

PERSONAL_PREFIXES = ('dr ', 'dra ', 'dr.', 'dra.')
ORG_KEYWORDS = (
    'advocacia',
    'advogados',
    'escritório',
    'escritorio',
    'associados',
    'sociedade',
    'clínica',
    'clinica',
    'oficina',
    'imobiliária',
    'imobiliaria',
    'instituto',
    'centro',
    'estúdio',
    'estudio',
    'studio',
    'grupo',
    'consultoria',
    'contabilidade',
    'barbearia',
    'odonto',
)

MASCULINE_PREFIXES = (
    'escritório',
    'escritorio',
    'instituto',
    'centro',
    'grupo',
    'estúdio',
    'estudio',
    'studio',
    'consultório',
    'consultorio',
    'laboratório',
    'laboratorio',
    'ateliê',
    'atelie',
    'dr ',
    'dr.',
)

SOLO_ROLE_SUFFIX_RE = re.compile(
    r'\s+(?:advogad[oa]|dr\.?|dra\.?)(?:\s+(?:trabalhista|criminalista|previdenci[áa]ri[oa]|'
    r'imobili[áa]ri[oa]|c[íi]vel|tributarista|familiar|especialista.*))?$',
    re.IGNORECASE,
)


def article_for_company(name: str) -> str:
    """Return Portuguese definite article ('o' or 'a') matching the company name."""
    low = (name or '').strip().lower()
    if any(low.startswith(prefix) for prefix in MASCULINE_PREFIXES):
        return 'o'
    return 'a'


def clean_city_name(city: str) -> str:
    """Strip trailing Brazilian state codes like ', BA' or ' - SP' for natural WhatsApp phrasing."""
    cleaned = (city or '').strip()
    cleaned = re.sub(r'\s*[,\-/]\s*[A-Za-z]{2}$', '', cleaned)
    return cleaned.strip() or (city or '').strip()


def _normalize_caps(name: str) -> str:
    """Convert SHOUTING ALL-CAPS company names to clean Title Case while keeping short acronyms."""
    letters = [c for c in name if c.isalpha()]
    if not letters:
        return name
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
    if upper_ratio < 0.85 or len(letters) < 6:
        return name

    small_words = {'e', 'de', 'da', 'do', 'das', 'dos', 'em', 'para', 'com'}
    result_words: list[str] = []
    for idx, word in enumerate(name.split()):
        low = word.lower()
        if idx > 0 and low in small_words:
            result_words.append(low)
        elif len(word) <= 2 and word.isupper():
            result_words.append(word)
        else:
            result_words.append(word.capitalize())
    return ' '.join(result_words)


def clean_company_name(company_name: str, city: str = '') -> str:
    """Clean verbose Google Maps SEO titles so messages sound written by a real human."""
    name = (company_name or '').strip()
    if not name:
        return ''

    name = re.sub(r'\s*\([^)]*\)\s*', ' ', name).strip()

    for sep in (' | ', '|', ' - ', ' – ', ' — '):
        if sep in name:
            head = name.split(sep, 1)[0].strip()
            if len(head) >= 4:
                name = head

    if not any(k in name.lower() for k in ORG_KEYWORDS):
        stripped_role = SOLO_ROLE_SUFFIX_RE.sub('', name).strip(' -|,')
        if len(stripped_role.split()) >= 2:
            name = stripped_role

    short_city = clean_city_name(city)
    if short_city and len(name) > len(short_city) + 4:
        pattern = re.compile(rf'(?:\s+em)?\s+{re.escape(short_city)}$', re.IGNORECASE)
        candidate = pattern.sub('', name).strip(' -|,')
        if len(candidate) >= 4:
            name = candidate

    name = re.sub(r'\s{2,}', ' ', name).strip()
    return _normalize_caps(name)


def is_personal_professional_name(name: str) -> bool:
    low = (name or '').strip().lower()
    if any(low.startswith(p) for p in PERSONAL_PREFIXES):
        return True
    if ('advogado' in low or 'advogada' in low) and not any(k in low for k in ORG_KEYWORDS):
        return True
    return False


def render_first_message(template_text: str, lead: Lead) -> str:
    short_city = clean_city_name(lead.city)
    short_name = clean_company_name(lead.company_name, short_city)
    art = article_for_company(short_name)
    text = (
        template_text.replace('{nome_empresa}', short_name)
        .replace('{cidade}', short_city)
        .replace('{nicho}', lead.niche)
    )
    if art == 'o':
        text = text.replace(f'Vi a {short_name}', f'Vi o {short_name}')
        text = text.replace(f'da {short_name}', f'do {short_name}')
    if is_personal_professional_name(lead.company_name):
        text = re.sub(r'\b(pessoal|equipe)\s+d[aeo]\s+', '', text, flags=re.IGNORECASE)
    text = re.sub(
        r'agenda de Escritório de Advocacia',
        'agenda do escritório',
        text,
        flags=re.IGNORECASE,
    )
    return text


def choose_first_message(
    lead: Lead, templates: list[dict[str, str]], sent_today: int
) -> str:
    """Pick a factually accurate opening message based on diagnostic, website, and rating."""
    short_city = clean_city_name(lead.city)
    short_name = clean_company_name(lead.company_name, short_city)
    has_good_rating = lead.rating is not None and lead.rating >= 4.5
    is_solo = is_personal_professional_name(lead.company_name)
    art = article_for_company(short_name)
    prep_de = 'de' if is_solo else ('do' if art == 'o' else 'da')
    greeting = (
        f'Olá, {short_name}! Tudo bem?'
        if is_solo
        else f'Olá! Tudo bem? Vi {art} {short_name} aqui em {short_city}'
    )

    if lead.diagnostic == 'possui_site':
        host = ''
        if lead.website_url:
            parsed = urlparse(lead.website_url)
            host = parsed.netloc.removeprefix('www.')
        site_ref = f' ({host})' if host else ''
        variations = [
            (
                f'Olá! Tudo bem? Vi o perfil {prep_de} {short_name} aqui em {short_city} no Google e '
                f'dei uma olhada no site{site_ref}. Hoje vocês sentem que o site já traz clientes novos '
                f'direto pro WhatsApp ou a maioria ainda chega por indicação e pelo Maps?'
            ),
            (
                f'Olá! Estava pesquisando opções em {short_city}, vi o perfil {prep_de} {short_name} no Google '
                f'e abri o site{site_ref}. Pergunta rápida sem compromisso: hoje o site já gera pedidos '
                f'de orçamento no WhatsApp com frequência ou vocês dependem mais de indicação?'
            ),
        ]
        return variations[sent_today % len(variations)]

    def _mentions_instagram(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('instagram', 'link externo', 'linktree'))

    def _mentions_no_site(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('sem site', 'sem um site'))

    def _praises_rating(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('avaliaç', 'nota excelente', 'ótima nota', 'ótimas'))

    if lead.diagnostic == 'so_instagram':
        matching = [t for t in templates if _mentions_instagram(t.get('content', ''))]
        if matching:
            chosen = matching[sent_today % len(matching)]
            return render_first_message(chosen.get('content', ''), lead)

    if lead.diagnostic == 'sem_site':
        matching = [
            t
            for t in templates
            if not _mentions_instagram(t.get('content', ''))
            and (has_good_rating or not _praises_rating(t.get('content', '')))
        ]
        if matching:
            chosen = matching[sent_today % len(matching)]
            return render_first_message(chosen.get('content', ''), lead)

        if not has_good_rating:
            fallbacks = [
                (
                    f'{greeting} no Google e notei que o perfil ainda está sem um site oficial '
                    f'vinculado. Hoje a maioria dos clientes chega por indicação e redes sociais mesmo?'
                    if not is_solo
                    else f'{greeting} Encontrei seu perfil aqui em {short_city} no Google e notei que ainda '
                    f'está sem site oficial vinculado. Hoje a maioria dos clientes chega por indicação mesmo?'
                ),
                (
                    f'Olá! Vi {art} {short_name} no Google Maps aqui em {short_city} e notei que ainda '
                    f'não têm um site próprio ligado ao perfil. Pergunta rápida sem compromisso: hoje vocês '
                    f'têm interesse em atrair mais pedidos vindos do Google ou a agenda já está no limite?'
                    if not is_solo
                    else f'{greeting} Vi seu perfil no Google Maps aqui em {short_city} e notei que ainda '
                    f'está sem site próprio vinculado. Pergunta rápida sem compromisso: hoje você tem interesse '
                    f'em atrair mais contatos vindos do Google ou a agenda já está no limite?'
                ),
            ]
            return fallbacks[sent_today % len(fallbacks)]

    non_contradictory = [
        t
        for t in templates
        if not (lead.diagnostic == 'so_instagram' and _mentions_no_site(t.get('content', '')))
    ]
    pool = non_contradictory or templates
    chosen = pool[sent_today % len(pool)]
    return render_first_message(chosen.get('content', ''), lead)
