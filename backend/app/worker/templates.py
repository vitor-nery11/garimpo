from datetime import datetime
import re
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from app.models.lead import Lead

PERSONAL_PREFIXES = ('dr ', 'dra ', 'dr.', 'dra.')
LEADING_ROLE_PREFIX_RE = re.compile(
    r'^(?:advogad[oa]|dentista|cirurgi[ãa]o?-?dentista|escrit[óo]rio\s+do|escrit[óo]rio\s+da)\s+(?=(?:dr\.?|dra\.?)\s+)',
    re.IGNORECASE,
)
ORG_KEYWORDS = (
    'advocacia',
    'advogados',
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
    'barba',
    'barber',
    'odonto',
    'assessoria',
    'juridica',
    'jurídica',
    'escritório',
    'escritorio',
    'padaria',
    'cafeteria',
    'firma',
    'oral',
    'dental',
    'dentario',
    'dentário',
    'sorriso',
    'estética',
    'estetica',
    'saúde',
    'saude',
    'clinic',
    'refrigeração',
    'refrigeracao',
    'climatização',
    'climatizacao',
    'ar-condicionado',
    'ar condicionado',
    'elétrica',
    'eletrica',
    'automotivo',
    'automotiva',
    'eletrocenter',
    'soluções',
    'solucoes',
    'serviço',
    'servico',
    'serviços',
    'servicos',
    'assistência',
    'assistencia',
    'manutenção',
    'manutencao',
    'pilates',
    'fisioterapia',
    'dermo',
    'beleza',
    'sobrancelha',
    'sobrancelhas',
    'espaço',
    'espaco',
    'puro',
    'amoras',
)

ORG_EXACT_TOKENS = frozenset({'ar', 'auto', 'tech', 'flor', 'pele'})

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
    'espaço',
    'espaco',
    'salão',
    'salao',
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
    """Strip trailing Brazilian state codes like ', BA' or ' - SP' and fix all-lowercase cities."""
    cleaned = (city or '').strip()
    cleaned = re.sub(r'\s*[,\-/]\s*[A-Za-z]{2}$', '', cleaned).strip() or (city or '').strip()
    if cleaned and cleaned == cleaned.lower():
        small = {'da', 'de', 'do', 'das', 'dos', 'e'}
        cleaned = ' '.join(
            w if (i > 0 and w in small) else w.capitalize()
            for i, w in enumerate(cleaned.split())
        )
    return cleaned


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


LEADING_SEO_CITY_PREFIX_RE = re.compile(
    r'^(?:dentista|cl[ií]nica\s+odontol[oó]gica|advogad[oa]|oficina|est[eé]tica|imobili[áa]ria)'
    r'(?:\s+(?:em\s+)?[A-Za-zÀ-ÿ\s]{2,25})?\s*[-–—|]\s*(.+)$',
    re.IGNORECASE,
)


def clean_company_name(company_name: str, city: str = '') -> str:
    """Clean verbose Google Maps SEO titles so messages sound written by a real human."""
    name = (company_name or '').strip()
    if not name:
        return ''

    name = re.sub(r'\s*\([^)]*\)\s*', ' ', name).strip()

    # Fix missing space after Dr./Dra. (e.g. "Dra.Caroline Nassri" -> "Dra. Caroline Nassri")
    name = re.sub(r'\b(Dr|Dra)\.([A-Za-zÀ-ÿ])', r'\1. \2', name)

    # Strip SEO prefix like "Dentista Ilhéus- Bio Clean Clínica Odontológica" -> "Bio Clean Clínica Odontológica"
    seo_match = LEADING_SEO_CITY_PREFIX_RE.match(name)
    if seo_match:
        tail = seo_match.group(1).strip()
        if len(tail) >= 4:
            name = tail

    for sep in (' | ', '|', ' - ', ' – ', ' — '):
        if sep in name:
            head = name.split(sep, 1)[0].strip()
            if len(head) >= 4:
                name = head

    # Remove redundant leading role before Dr./Dra. (e.g. "Advogado Dr. João Penna" -> "Dr. João Penna")
    name = LEADING_ROLE_PREFIX_RE.sub('', name).strip()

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


def is_personal_professional_name(name: str, city: str = '') -> bool:
    """Detect solo practitioners (e.g. 'Dr. João Penna', 'Julian Andrade | Advocacia', 'Caliana Portugal - Advocacia')."""
    raw = (name or '').strip()
    low = raw.lower()
    if any(low.startswith(p) for p in PERSONAL_PREFIXES):
        return True
    if LEADING_ROLE_PREFIX_RE.search(raw):
        return True
    if ('advogado' in low or 'advogada' in low) and not any(k in low for k in ORG_KEYWORDS):
        return True

    # Check the primary head before '|' or '-' (e.g. "Julian Andrade | Advocacia Previdenciária")
    cleaned_head = clean_company_name(raw, city)
    head_low = cleaned_head.lower()
    words = [w for w in cleaned_head.split() if w]
    has_org_word = (
        any(k in head_low for k in ORG_KEYWORDS)
        or any(
            w.lower() == 'clin'
            or w.lower().endswith('clin')
            or w.lower().strip('.,-') in ORG_EXACT_TOKENS
            for w in words
        )
    )
    if (
        2 <= len(words) <= 3
        and '&' not in cleaned_head
        and ' e ' not in f' {head_low} '
        and not has_org_word
        and not any(w.isupper() and len(w) >= 2 for w in words)
    ):
        # Likely a person's full name (e.g. "Julian Andrade", "Renata Mendonça", "Caliana Portugal")
        return True

    return False


def _adapt_to_singular(text: str) -> str:
    """Convert plural business phrasing to natural singular phrasing for solo professionals."""
    replacements = [
        (r'\b[Oo]\s+perfil\s+de\s+voc[eê]s\b', 'o seu perfil'),
        (r'\bperfil\s+de\s+voc[eê]s\b', 'seu perfil'),
        (r'\b[Aa]\s+agenda\s+de\s+voc[eê]s\b', 'a sua agenda'),
        (r'\btrabalho\s+de\s+voc[eê]s\b', 'seu trabalho'),
        (r'\bavalia[çc][ãa]o\s+muito\s+boa\s+de\s+voc[eê]s\b', 'sua avaliação muito boa'),
        (r'\bVoc[eê]s\s+sentem\b', 'Você sente'),
        (r'\bvoc[eê]s\s+sentem\b', 'você sente'),
        (r'\bVoc[eê]s\s+t[eê]m\b', 'Você tem'),
        (r'\bvoc[eê]s\s+t[eê]m\b', 'você tem'),
        (r'\bvoc[eê]s\s+dependem\b', 'você depende'),
        (r'\bvoc[eê]s\s+conseguem\b', 'você consegue'),
        (r'\bvoc[eê]s\s+costumam\b', 'você costuma'),
        (r'\bvoc[eê]s\s+mandam\b', 'você manda'),
        (r'\bj[áa]\s+usam\b', 'já usa'),
        (r'\bj[áa]\s+conseguem\b', 'já consegue'),
        (r'\bainda\s+n[ãa]o\s+t[eê]m\b', 'ainda não tem'),
        (r'\bvoc[eê]s\b', 'você'),
    ]
    out = text
    for pat, repl in replacements:
        out = re.sub(pat, repl, out)
    return out


def render_first_message(template_text: str, lead: Lead) -> str:
    short_city = clean_city_name(lead.city)
    short_name = clean_company_name(lead.company_name, short_city)
    art = article_for_company(short_name)
    is_solo = is_personal_professional_name(lead.company_name, short_city)

    text = (
        template_text.replace('{nome_empresa}', short_name)
        .replace('{cidade}', short_city)
        .replace('{nicho}', lead.niche)
    )
    if art == 'o' and not is_solo:
        text = text.replace(f'Vi a {short_name}', f'Vi o {short_name}')
        text = text.replace(f'da {short_name}', f'do {short_name}')
    if is_solo:
        text = re.sub(r'\b(pessoal|equipe)\s+d[aeo]\s+', '', text, flags=re.IGNORECASE)
        text = text.replace(f'Vi a {short_name}', f'Vi o perfil de {short_name}')
        text = _adapt_to_singular(text)
    text = re.sub(
        r'agenda de Escritório de Advocacia',
        'agenda do escritório',
        text,
        flags=re.IGNORECASE,
    )
    return text


DEFAULT_SENDER_INTRO = 'Aqui é a Rebeca, da Virtus Solutions.'


def _niche_pain_variations(
    *,
    niche_low: str,
    short_name: str,
    short_city: str,
    art: str,
    prep_de: str,
    niche_natural: str,
    diagnostic: str,
    is_solo: bool,
    has_good_rating: bool = False,
    rating: float | None = None,
    reviews_count: int | None = None,
) -> list[str] | None:
    """Return pain-driven anti-ban opening variations for specialized niches with Rebeca intro & safe rating guard."""
    channel_hint = (
        'pelo Instagram/link do perfil'
        if diagnostic == 'so_instagram'
        else 'direto pelo WhatsApp do perfil'
    )
    if has_good_rating and rating is not None and (reviews_count or 0) >= 8:
        rating_str = f'{rating:.1f}'.replace('.', ',')
        rating_note = f', com nota {rating_str} ({int(reviews_count or 0)} avaliações no Google)'
    else:
        rating_note = ''

    if any(k in niche_low for k in ('odonto', 'dent', 'ortodon', 'implant')):
        if is_solo:
            variations = [
                (
                    f'Oi, {short_name}! {DEFAULT_SENDER_INTRO} Trabalho com automação e páginas para '
                    f'consultórios e fiquei com uma dúvida rápida: hoje, dos pacientes agendados pelo WhatsApp, '
                    f'costuma ter muita falta sem avisar?'
                ),
                (
                    f'Olá, {short_name}! {DEFAULT_SENDER_INTRO} Vi seu perfil aqui em {short_city}'
                    f'{rating_note} e notei que hoje o contato vai {channel_hint}. Hoje a maioria dos '
                    f'pacientes chega por indicação e Instagram mesmo?'
                ),
                (
                    f'Oi, {short_name}! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} '
                    f'encontrei seu perfil no Google{rating_note}. Hoje quem chama aí já vai direto pro '
                    f'agendamento ou você perde muito tempo tirando dúvidas básicas e respondendo "tem horário amanhã?"?'
                ),
            ]
        else:
            variations = [
                (
                    f'Oi, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} Trabalho com automação e '
                    f'páginas para consultórios e fiquei com uma dúvida rápida: hoje, dos pacientes agendados '
                    f'pelo WhatsApp, costuma ter muita falta sem avisar?'
                ),
                (
                    f'Olá! {DEFAULT_SENDER_INTRO} Vi {art} {short_name} aqui em {short_city}{rating_note} '
                    f'e notei que o contato vai {channel_hint}. Hoje a maioria dos pacientes chega por '
                    f'indicação e Instagram mesmo?'
                ),
                (
                    f'Oi, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} No Google aqui de '
                    f'{short_city} encontrei {art} {short_name}{rating_note}. Hoje quem chama vocês já agenda '
                    f'direto ou a equipe perde tempo respondendo dúvidas repetidas e "tem horário amanhã?" no WhatsApp?'
                ),
            ]
        return variations

    if any(k in niche_low for k in ('advog', 'advoc', 'jurid', 'juríd')):
        if is_solo:
            variations = [
                (
                    f'Olá, {short_name}! Tudo bem? {DEFAULT_SENDER_INTRO} Uma pergunta rápida: quando '
                    f'alguém pesquisa o seu nome no Google antes de entrar em contato, o que encontra hoje?'
                ),
                (
                    f'Olá, {short_name}! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} '
                    f'vi seu perfil no Google (atendimento {channel_hint}). Você prefere manter só esse canal '
                    f'mesmo ou já pensou em ter uma página institucional sóbria com suas áreas de atuação?'
                ),
                (
                    f'Oi, {short_name}! {DEFAULT_SENDER_INTRO} Desenvolvo páginas institucionais para '
                    f'escritórios em tom informativo (normas da OAB, com revisão final sua). Hoje quem '
                    f'procura seu nome no Google já encontra suas áreas de atuação com clareza?'
                ),
            ]
        else:
            variations = [
                (
                    f'Olá, tudo bem? {DEFAULT_SENDER_INTRO} Vi {art} {short_name} em {short_city} no Google '
                    f'(contato {channel_hint}). Uma pergunta rápida: quando alguém pesquisa o escritório '
                    f'antes de entrar em contato, o que encontra hoje?'
                ),
                (
                    f'Olá, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} '
                    f'em {short_city} vi o perfil no Google. Vocês mantêm o atendimento só pelo canal atual '
                    f'ou já pensaram em uma página sóbria apresentando áreas de atuação e contato institucional?'
                ),
                (
                    f'Oi, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} Desenvolvo páginas '
                    f'institucionais para escritórios em tom informativo (normas da OAB, com revisão final da '
                    f'equipe). Hoje quem procura {art} {short_name} no Google já encontra suas áreas de atuação com clareza?'
                ),
            ]
        return variations

    if any(k in niche_low for k in ('contab', 'contábil', 'contador')):
        variations = [
            (
                f'Olá! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} vi o perfil '
                f'{prep_de} {short_name} no Google (contato {channel_hint}). Hoje quem pesquisa vocês '
                f'antes de fechar encontra fácil os serviços de abertura, impostos e folha?'
            ),
            (
                f'Oi, tudo bem? {DEFAULT_SENDER_INTRO} Uma pergunta rápida para {art} {short_name}: quando '
                f'uma empresa de {short_city} pesquisa o escritório no Google antes de chamar no WhatsApp, '
                f'o que ela encontra hoje?'
            ),
        ]
        return [_adapt_to_singular(v) if is_solo else v for v in variations]

    if any(k in niche_low for k in ('estet', 'estét', 'salao', 'salão', 'barbear')):
        variations = [
            (
                f'Oi! {DEFAULT_SENDER_INTRO} Vi o perfil {prep_de} {short_name} em {short_city} no Google{rating_note} '
                f'({channel_hint}). Uma curiosidade: quando alguém chama à noite ou no domingo pra marcar '
                f'horário, vocês conseguem responder na hora ou acaba ficando pro outro dia?'
            ),
            (
                f'Olá! {DEFAULT_SENDER_INTRO} Estava vendo opções de {niche_natural} em {short_city} no '
                f'Google e encontrei {art} {short_name}. Hoje os horários são marcados todos manualmente '
                f'no WhatsApp ou já usam algum sistema com confirmação automática?'
            ),
            (
                f'Oi, tudo bem? {DEFAULT_SENDER_INTRO} Vi {art} {short_name} aqui em {short_city} no Google. '
                f'Vocês costumam ter muita falta ou buraco na agenda de última hora quando marcam pelo WhatsApp?'
            ),
        ]
        return [_adapt_to_singular(v) if is_solo else v for v in variations]

    if any(k in niche_low for k in ('psicolog', 'psicólog', 'nutricion', 'fisioterap')):
        variations = [
            (
                f'Oi, {short_name}! Tudo bem? {DEFAULT_SENDER_INTRO} Uma pergunta sincera de quem cria '
                f'automações para consultórios: você ainda gasta muito tempo por dia respondendo WhatsApp '
                f'para marcar, remarcar e confirmar atendimento?'
            ),
            (
                f'Olá, {short_name}! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} '
                f'vi seu perfil no Google ({channel_hint}). Hoje os pacientes já encontram seus serviços '
                f'com clareza antes de chamar no WhatsApp ou chegam só perguntando como funciona?'
            ),
            (
                f'Oi, {short_name}, tudo certo? {DEFAULT_SENDER_INTRO} Trabalho com páginas e agendamento '
                f'automático no WhatsApp para profissionais de saúde. Hoje você sente mais falta de tempo '
                f'na agenda ou de pacientes confirmando consulta sem falhar?'
            ),
        ]
        return [_adapt_to_singular(v) if is_solo else v for v in variations]

    if any(
        k in niche_low
        for k in (
            'ar-condicionado',
            'ar condicionado',
            'climatiz',
            'eletric',
            'elétric',
            'dedetiz',
            'desentup',
            'chaveir',
            'reform',
            'manuten',
        )
    ):
        variations = [
            (
                f'Oi, tudo bem? {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} '
                f'encontrei {art} {short_name} no Google{rating_note} ({channel_hint}). Uma curiosidade: quando um '
                f'cliente novo pede orçamento, ele costuma pedir fotos de serviços anteriores antes de fechar?'
            ),
            (
                f'Olá! {DEFAULT_SENDER_INTRO} Vi {art} {short_name} aqui em {short_city} no Google Maps '
                f'({channel_hint}). Hoje quem busca esse serviço com urgência já chama pronto pra fechar '
                f'ou a equipe perde muito tempo filtrando curioso no WhatsApp?'
            ),
            (
                f'Oi, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} Vi o trabalho de vocês em '
                f'{short_city}. Hoje os pedidos de orçamento já chegam organizados no WhatsApp (com serviço '
                f'e bairro) ou chegam muito picotados?'
            ),
        ]
        return [_adapt_to_singular(v) if is_solo else v for v in variations]

    if any(k in niche_low for k in ('arquitet', 'engenh', 'design de interior', 'interiores')):
        variations = [
            (
                f'Olá! {DEFAULT_SENDER_INTRO} Vi o trabalho {prep_de} {short_name} em {short_city} '
                f'({channel_hint}). Quando um cliente novo pede referências de projetos, vocês mandam o '
                f'Instagram ou já têm um portfólio organizado em um link próprio?'
            ),
            (
                f'Oi, tudo bem? {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} '
                f'encontrei {art} {short_name} no Google. Quem contrata projeto de valor maior costuma '
                f'pesquisar bastante antes — hoje vocês já mostram o portfólio em página própria ou só em rede social?'
            ),
        ]
        return [_adapt_to_singular(v) if is_solo else v for v in variations]

    return None


def choose_first_message(
    lead: Lead, templates: list[dict[str, str]], sent_today: int
) -> str:
    """Pick a factually accurate, non-repetitive opening based on target_service, diagnostic, website, and real rating."""
    target_service = getattr(lead, 'target_service', None) or 'geral'
    if target_service in ('site', 'agendamento_whatsapp', 'triagem_ia', 'automacao_sistema'):
        return choose_service_opening(lead, target_service, sent_today)

    short_city = clean_city_name(lead.city)
    short_name = clean_company_name(lead.company_name, short_city)
    # Require >= 8 real reviews before praising rating (avoids praising 0–5 review profiles!)
    has_good_rating = (
        lead.rating is not None
        and lead.rating >= 4.5
        and (lead.reviews_count or 0) >= 8
    )
    rating_proof = (
        f' com nota {f"{lead.rating:.1f}".replace(".", ",")} ({int(lead.reviews_count or 0)} avaliações no Google)'
        if has_good_rating and lead.rating is not None
        else ''
    )
    is_solo = is_personal_professional_name(lead.company_name, short_city)
    art = article_for_company(short_name)
    prep_de = 'de' if is_solo else ('do' if art == 'o' else 'da')
    niche_natural = (lead.niche or '').strip().lower() or 'serviços locais'
    lead_seed = sum(ord(c) for c in lead.id[:6]) if lead.id else 0
    rot_idx = sent_today + lead_seed
    greeting = (
        f'Olá, {short_name}! Tudo bem?'
        if is_solo
        else f'Olá! Tudo bem? Vi {art} {short_name} aqui em {short_city}'
    )

    # 1. Businesses with an existing website — NEVER claim "abri o site" (could be offline/DNS dead)
    if lead.diagnostic == 'possui_site':
        host = ''
        if lead.website_url:
            parsed = urlparse(lead.website_url)
            host = parsed.netloc.removeprefix('www.')
        site_ref = f' ({host})' if host else ''

        if any(
            k in niche_natural
            for k in (
                'odonto',
                'dent',
                'ortodon',
                'implant',
                'estet',
                'estét',
                'salao',
                'salão',
                'barbear',
                'psicolog',
                'psicólog',
                'nutricion',
                'fisioterap',
            )
        ):
            variations = [
                (
                    f'Olá! {DEFAULT_SENDER_INTRO} Vi o perfil {prep_de} {short_name} em {short_city} no '
                    f'Google com o link{site_ref}. Hoje o site já permite escolher horário com lembrete '
                    f'automático no WhatsApp ou ainda fica tudo manual na recepção?'
                ),
                (
                    f'Olá! {DEFAULT_SENDER_INTRO} Estava vendo opções em {short_city} e vi {art} {short_name} '
                    f'no Google com o link{site_ref}. Hoje vocês ainda perdem tempo respondendo "tem horário '
                    f'amanhã?" no WhatsApp ou a agenda já roda integrada ao site?'
                ),
            ]
        elif any(k in niche_natural for k in ('advog', 'advoc', 'jurid', 'juríd')):
            variations = [
                (
                    f'Olá! Tudo bem? {DEFAULT_SENDER_INTRO} Vi o perfil {prep_de} {short_name} em {short_city} '
                    f'no Google com o link{site_ref}. Hoje essa página já apresenta as áreas de atuação e '
                    f'facilita o contato institucional de forma clara para quem pesquisa o escritório?'
                ),
                (
                    f'Olá! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} vi o perfil '
                    f'{prep_de} {short_name} no Google com o link{site_ref}. Pergunta rápida: hoje quem pesquisa '
                    f'o escritório encontra com clareza as informações institucionais e canal de contato?'
                ),
            ]
        else:
            variations = [
                (
                    f'Olá! Tudo bem? {DEFAULT_SENDER_INTRO} Vi o perfil {prep_de} {short_name} em {short_city} '
                    f'no Google com o link{site_ref}. Hoje o site já ajuda a filtrar pedidos no WhatsApp ou '
                    f'a maioria ainda chega com dúvidas básicas?'
                ),
                (
                    f'Olá! {DEFAULT_SENDER_INTRO} Pesquisando opções em {short_city} vi o perfil {prep_de} '
                    f'{short_name} no Google com o link{site_ref}. Pergunta rápida: hoje o site já gera '
                    f'contatos qualificados no WhatsApp ou vocês dependem mais de indicação?'
                ),
            ]
        chosen_text = variations[sent_today % len(variations)]
        return _adapt_to_singular(chosen_text) if is_solo else chosen_text

    # 1b. Specialized pain-driven openings for expanded test niches (Oferta 1 Agenda / Oferta 2 Orçamento & Portfólio)
    if lead.diagnostic in ('sem_site', 'so_instagram'):
        niche_pain_pool = _niche_pain_variations(
            niche_low=niche_natural,
            short_name=short_name,
            short_city=short_city,
            art=art,
            prep_de=prep_de,
            niche_natural=niche_natural,
            diagnostic=lead.diagnostic,
            is_solo=is_solo,
            has_good_rating=has_good_rating,
            rating=lead.rating,
            reviews_count=lead.reviews_count,
        )
        if niche_pain_pool:
            return niche_pain_pool[rot_idx % len(niche_pain_pool)]

    # 2. Businesses with Instagram / Linktree / Free site — rotate across 5 distinct variations (anti-spam!)
    if lead.diagnostic == 'so_instagram':
        ig_variations = (
            [
                (
                    f'Olá, {short_name}! Tudo bem? {DEFAULT_SENDER_INTRO} Vi seu perfil no Google em {short_city}{rating_proof} e notei '
                    f'que ele direciona pro Instagram/link externo em vez de um site próprio. '
                    f'Você sente que perde parte de quem pesquisa direto no Google ou já capta bem por lá?'
                ),
                (
                    f'Oi, {short_name}! {DEFAULT_SENDER_INTRO} Estava olhando opções de {niche_natural} em {short_city} no Maps '
                    f'e vi que o link do seu perfil leva para rede social. Hoje a maioria dos seus '
                    f'clientes chega por indicação e Instagram mesmo?'
                ),
                (
                    f'Olá, {short_name}! {DEFAULT_SENDER_INTRO} Encontrei seu perfil aqui em {short_city} no Google e vi '
                    f'que ainda não há um site oficial vinculado (só link externo). Pergunta rápida '
                    f'sem compromisso: hoje você busca atrair mais clientes vindos do Google ou a agenda já está cheia?'
                ),
                (
                    f'Oi, {short_name}, tudo certo? {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} vi '
                    f'seu perfil no Google levando direto pro Instagram. Quem te encontra pelo Google hoje '
                    f'já chega pronto pra agendar ou costuma mandar muitas dúvidas básicas antes?'
                ),
                (
                    f'Olá, {short_name}! {DEFAULT_SENDER_INTRO} Vi seu perfil no Google Maps aqui em {short_city} usando '
                    f'apenas rede social no lugar de site próprio. Você já chegou a pensar em ter uma página '
                    f'rápida ligada ao Google para filtrar curiosos antes do WhatsApp?'
                ),
            ]
            if is_solo
            else [
                (
                    f'Olá! Tudo bem? {DEFAULT_SENDER_INTRO} Vi o perfil {prep_de} {short_name} no Google em {short_city}{rating_proof} '
                    f'e notei que o link direciona pro Instagram/página externa. Vocês sentem que '
                    f'perdem parte de quem busca direto no Google ou hoje já captam bem esse público?'
                ),
                (
                    f'Oi, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} Estava olhando opções de {niche_natural} em '
                    f'{short_city} no Maps e vi que o perfil leva para rede social em vez de site próprio. '
                    f'Hoje a maioria dos clientes chega por indicação e Instagram mesmo?'
                ),
                (
                    f'Olá! {DEFAULT_SENDER_INTRO} Encontrei {art} {short_name} aqui em {short_city} no Google e notei '
                    f'que o perfil usa apenas link externo/rede social. Pergunta rápida: '
                    f'hoje vocês têm interesse em captar mais pedidos vindos do Google ou a agenda já está no limite?'
                ),
                (
                    f'Oi, tudo bem? {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} encontrei {art} '
                    f'{short_name} no Google usando link de rede social no lugar de site. Hoje quem chega '
                    f'pelo Google já vem pronto pra agendar ou ainda tira muitas dúvidas no WhatsApp?'
                ),
                (
                    f'Olá! {DEFAULT_SENDER_INTRO} Vi {art} {short_name} no Google Maps em {short_city} e percebi que vocês '
                    f'ainda não têm uma página própria conectada ao perfil. A captação de novos clientes '
                    f'hoje acontece mais por indicação e Instagram mesmo?'
                ),
            ]
        )
        return ig_variations[rot_idx % len(ig_variations)]

    def _mentions_instagram(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('instagram', 'link externo', 'linktree'))

    def _mentions_no_site(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('sem site', 'sem um site'))

    def _praises_rating(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('avaliaç', 'nota excelente', 'ótima nota', 'ótimas'))

    # 3. Businesses with NO website at all (sem_site)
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

        timing_phrase = (
            'já pensando na virada de janeiro'
            if datetime.now(ZoneInfo('America/Sao_Paulo')).month == 12
            else 'nos próximos meses'
        )
        intro_greeting = (
            f'Olá, {short_name}! Tudo bem? {DEFAULT_SENDER_INTRO}'
            if is_solo
            else f'Olá! Tudo bem? {DEFAULT_SENDER_INTRO} Vi {art} {short_name} aqui em {short_city}'
        )
        fallbacks = (
            [
                f'{intro_greeting} Encontrei seu perfil aqui em {short_city} no Google{rating_proof} e notei que ainda está sem site oficial vinculado. Hoje a maioria dos clientes chega por indicação mesmo?',
                f'{intro_greeting} Vi seu perfil no Google Maps aqui em {short_city} e notei que ainda está sem site próprio vinculado. Pergunta rápida: hoje você tem interesse em atrair mais contatos vindos do Google ou a agenda já está no limite?',
                f'Oi, {short_name}! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} encontrei seu perfil no Google, mas sem link de site próprio. Quem te acha pelo Google hoje já chama pronto pra agendar ou costuma chegar cheio de dúvidas?',
                f'Olá, {short_name}, tudo certo? {DEFAULT_SENDER_INTRO} Vi seu perfil no Google Maps em {short_city} sem página oficial conectada. Hoje sua captação de novos clientes depende mais de indicação e redes sociais?',
                f'Oi, {short_name}! Tudo bem? {DEFAULT_SENDER_INTRO} Notei no Google aqui de {short_city} que seu perfil ainda não tem um site oficial ligado a ele. Você já pensou em deixar uma página rápida estruturada {timing_phrase} para trazer contatos direto pro WhatsApp?',
            ]
            if is_solo
            else [
                f'{intro_greeting} no Google{rating_proof} e notei que o perfil ainda está sem um site oficial vinculado. Hoje a maioria dos clientes chega por indicação e redes sociais mesmo?',
                f'Olá! {DEFAULT_SENDER_INTRO} Vi {art} {short_name} no Google Maps aqui em {short_city} e notei que ainda não têm um site próprio ligado ao perfil. Pergunta rápida: hoje vocês têm interesse em atrair mais pedidos vindos do Google ou a agenda já está no limite?',
                f'Oi, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} Pesquisando {niche_natural} em {short_city} encontrei o perfil de vocês no Google, mas sem site oficial vinculado. Hoje a maioria dos contatos chega por indicação e Instagram mesmo?',
                f'Olá, tudo bem? {DEFAULT_SENDER_INTRO} Encontrei {art} {short_name} no Google em {short_city} e vi que o perfil ainda não leva para um site próprio. Quem encontra vocês pelo Google hoje já chega pronto pra agendar ou costuma tirar muitas dúvidas antes?',
                f'Oi! Tudo certo por aí? {DEFAULT_SENDER_INTRO} Vi o perfil {prep_de} {short_name} aqui em {short_city} no Maps sem site conectado. Vocês têm planos de fortalecer a captação pelo Google {timing_phrase}?',
                *(
                    [
                        (
                            f'Oi, pessoal {prep_de} {short_name}! {DEFAULT_SENDER_INTRO} Trabalho com automação para consultórios e '
                            f'fiquei com uma dúvida rápida: hoje os pacientes que marcam pelo WhatsApp '
                            f'costumam faltar sem avisar ou vocês já usam lembrete automático?'
                        )
                    ]
                    if ('odonto' in niche_natural or 'dent' in niche_natural)
                    else []
                ),
            ]
        )
        return fallbacks[rot_idx % len(fallbacks)]

    non_contradictory = [
        t
        for t in templates
        if not (lead.diagnostic == 'so_instagram' and _mentions_no_site(t.get('content', '')))
    ]
    pool = non_contradictory or templates
    chosen = pool[sent_today % len(pool)]
    return render_first_message(chosen.get('content', ''), lead)


def choose_service_opening(
    lead: Lead,
    target_service: str,
    variation_index: int = 0,
) -> str:
    """Return a short, humanized opening message tailored to a specific service."""
    short_city = clean_city_name(lead.city)
    short_name = clean_company_name(lead.company_name, short_city)
    niche_natural = (lead.niche or '').strip().lower() or 'serviços locais'
    is_solo = is_personal_professional_name(lead.company_name, short_city)
    art = article_for_company(short_name)
    prep_de = 'de' if is_solo else ('do' if art == 'o' else 'da')

    if is_solo:
        pools: dict[str, list[str]] = {
            'site': [
                f'Oi, {short_name}! Estava procurando {niche_natural} aqui em {short_city} no Google e vi seu perfil. Hoje quem ainda não te segue no Instagram consegue te achar fácil por lá?',
                f'Olá, {short_name}, tudo bem? Vi seu perfil aqui em {short_city}. Hoje a maioria dos seus clientes novos chega por indicação ou já vem bastante gente pelo Google?',
                f'Oi, {short_name}! Reparei que no Google aqui de {short_city} você ainda não tem uma página própria. Já pensou em ter uma página simples só pro pessoal cair direto no seu WhatsApp?',
            ],
            'agendamento_whatsapp': [
                f'Oi, {short_name}! Vi seu perfil no Google aqui em {short_city}. Hoje quando o cliente marca pelo WhatsApp costuma aparecer certinho ou rola bastante falta em cima da hora?',
                f'Olá, {short_name}, tudo bem? Você confirma os horários da agenda na mão mesmo, um por um no WhatsApp, entre um atendimento e outro?',
                f'Oi, {short_name}! Quando alguém desmarca ou esquece do horário, você consegue encaixar outro fácil ou acaba ficando buraco na agenda?',
            ],
            'triagem_ia': [
                f'Oi, {short_name}, tudo bem? Quando alguém manda mensagem à noite ou no fim de semana aí em {short_city}, você consegue responder ou fica só pro dia seguinte?',
                f'Olá, {short_name}! Vi seu perfil aqui em {short_city}. Você perde muito tempo respondendo as mesmas dúvidas básicas no WhatsApp (valor, endereço, horário)?',
                f'Oi, {short_name}! Em dia corrido, quando você tá atendendo, o WhatsApp acumula bastante mensagem ou você consegue dar conta?',
            ],
            'automacao_sistema': [
                f'Oi, {short_name}, tudo bem? Hoje seu controle de atendimentos e orçamentos já roda em sistema ou ainda tem bastante coisa em planilha e WhatsApp?',
                f'Olá, {short_name}! Na sua rotina tem alguma tarefa chata e repetitiva (tipo passar dado de um lugar pro outro) que toma tempo todo dia?',
                f'Oi, {short_name}! Quando chega um contato novo pelo WhatsApp, ele já fica organizado em algum lugar ou você anota tudo na mão mesmo?',
            ],
        }
    else:
        pools = {
            'site': [
                f'Oi, pessoal {prep_de} {short_name}! Estava procurando {niche_natural} aqui em {short_city} no Google e vi vocês. Hoje quem ainda não conhece vocês no Instagram consegue achar fácil por lá?',
                f'Olá, tudo bem? Vi {art} {short_name} aqui em {short_city}. Pergunta rápida: hoje a maioria dos clientes novos vem de indicação ou já chega bastante gente pelo Google?',
                f'Oi, pessoal {prep_de} {short_name}! Reparei que no Google aqui de {short_city} vocês ainda não têm uma página própria. Vocês já pensaram em ter uma página simples só pro pessoal cair direto no WhatsApp?',
            ],
            'agendamento_whatsapp': [
                f'Oi, pessoal {prep_de} {short_name}! Vi vocês no Google aqui em {short_city}. Hoje quando o cliente marca pelo WhatsApp costuma aparecer certinho ou rola bastante falta em cima da hora?',
                f'Olá, tudo bem? Estava vendo {niche_natural} aqui em {short_city} e fiquei numa dúvida: hoje vocês confirmam os horários da agenda na mão mesmo, um por um no WhatsApp?',
                f'Oi, equipe {prep_de} {short_name}! Vi o perfil de vocês em {short_city}. Quando alguém desmarca ou esquece do horário, vocês conseguem encaixar outro cliente fácil ou acaba ficando buraco na agenda?',
            ],
            'triagem_ia': [
                f'Oi, pessoal {prep_de} {short_name}! Tudo bem? Quando alguém manda mensagem à noite ou no fim de semana aí em {short_city}, alguém consegue responder ou fica só pro dia seguinte?',
                f'Olá, equipe {prep_de} {short_name}! Vi vocês no Google aqui em {short_city}. Hoje o pessoal perde muito tempo respondendo as mesmas dúvidas básicas no WhatsApp (preço, endereço, horário)?',
                f'Oi, tudo bem? Pergunta rápida pra {short_name}: em horário de pico, quando a equipe tá atendendo, o WhatsApp acumula bastante ou alguém fica só por conta dele?',
            ],
            'automacao_sistema': [
                f'Oi, pessoal {prep_de} {short_name}! Tudo bem? Vi o trabalho de vocês aqui em {short_city}. Hoje o controle de pedidos e atendimentos já roda em sistema ou ainda tem bastante coisa em planilha e WhatsApp?',
                f'Olá, equipe {prep_de} {short_name}! Pergunta rápida: hoje na rotina de vocês tem alguma tarefa chata e repetitiva (tipo passar dado de um lugar pro outro) que toma tempo todo dia?',
                f'Oi, tudo bem? Vi {art} {short_name} aqui em {short_city}. Quando chega um contato novo, ele já cai organizado pro time atender ou alguém precisa ficar anotando tudo na mão?',
            ],
        }

    chosen_pool = pools.get(target_service)
    if not chosen_pool:
        return choose_first_message(lead, [], variation_index)
    return chosen_pool[variation_index % len(chosen_pool)]
