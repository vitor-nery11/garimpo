from datetime import datetime, timezone
import logging
from zoneinfo import ZoneInfo

from google import genai
from google.genai import types as genai_types
from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.lead import BrainSettings, Lead, Message
from app.schemas.followup import (
    FollowupCandidateOut,
    FollowupOverviewOut,
    FollowupSettingsSchema,
    FollowupStatus,
    SilenceReason,
)
from app.services.defaults import (
    DEFAULT_FOLLOWUP_TEMPLATES,
    get_or_create_brain_settings,
    get_or_create_connection_settings,
)
from app.services.evolution_service import EvolutionService
from app.services.redis_service import RedisService
from app.services.sdr.guards import (
    detect_ivr_commercial_option,
    is_away_or_wait_auto_reply,
    is_bot_loop_or_deadend_ivr,
    sanitize_ai_reply,
)
from app.worker.templates import (
    _adapt_to_singular,
    article_for_company,
    clean_city_name,
    clean_company_name,
    is_personal_professional_name,
    render_first_message,
)

logger = logging.getLogger('garimpo.followup')

# Welcome-bot auto-greetings that arrive on first contact without human intent
WELCOME_BOT_MARKERS = (
    'é um prazer recebê-lo',
    'e um prazer recebe-lo',
    'é um prazer atendê-lo',
    'e um prazer atende-lo',
    'equipe de especialistas',
    'ficamos muito felizes com o seu contato',
    'estamos prontos para ajudar',
    'como posso ajudar você hoje',
    'como podemos ajudar você hoje',
    'como podemos te ajudar hoje',
    'seja bem-vindo',
    'seja bem vindo',
    'bem-vindo à',
    'bem-vindo a ',
    'bem vindo à',
    'bem vindo a ',
    'para agilizar seu atendimento',
    'para iniciar seu atendimento',
    'agradecemos seu contato',
    'agradecemos o seu contato',
    'nosso horário de atendimento',
    'nosso horario de atendimento',
    'atendimento automático',
    'atendimento automatico',
    'assistente virtual',
)

HUMAN_INTENT_OVERRIDES = (
    'orçamento',
    'orcamento',
    'quanto custa',
    'qual o valor',
    'preço',
    'preco',
    'como funciona',
    'não temos interesse',
    'nao temos interesse',
    'não tenho interesse',
    'nao tenho interesse',
    'já temos',
    'ja temos',
    'fevereiro',
    'janeiro',
    'semana que vem',
    'mês que vem',
    'mes que vem',
)

# Value-driven Step 1 follow-ups by niche (zero emojis, zero "subir mensagem" clichés)
FOLLOWUP_STEP1_SAUDE_ORG = (
    (
        'Oi, aqui é a Rebeca da Virtus Solution. Uma dúvida rápida sobre a {nome_empresa}: '
        'quando um paciente busca no Google à noite em {cidade} e chama no WhatsApp, '
        'alguém consegue responder na hora ou fica pro dia seguinte?'
    ),
    (
        'Olá, pessoal da {nome_empresa}, aqui é a Rebeca da Virtus Solution. '
        'Notei que quem pesquisa vocês no Google hoje cai direto sem uma página com os tratamentos e agendamento. '
        'Vocês sentem que a recepção perde muito tempo respondendo as mesmas dúvidas básicas no WhatsApp?'
    ),
    (
        'Oi, tudo bem? Rebeca da Virtus Solution por aqui. '
        'Em clínicas de {cidade}, quase metade das mensagens de novos pacientes chega fora do horário comercial. '
        'Hoje vocês já têm algo automático pra responder e filtrar essas dúvidas ou é tudo manual?'
    ),
)

FOLLOWUP_STEP1_SERVICOS_ORG = (
    (
        'Oi, aqui é a Rebeca da Virtus Solution. Uma pergunta direta sobre a {nome_empresa}: '
        'quando um cliente procura esse serviço com urgência no Google em {cidade}, '
        'ele consegue ver fotos dos trabalhos e pedir orçamento rápido ou precisa esperar no WhatsApp?'
    ),
    (
        'Olá, pessoal da {nome_empresa}, Rebeca da Virtus Solution por aqui. '
        'A maioria das empresas técnicas que atendemos em {cidade} perde orçamento porque o cliente compara 3 perfis no Google '
        'e fecha com quem passa mais confiança na hora. Hoje vocês já têm site próprio ou só o perfil no Maps?'
    ),
    (
        'Oi, tudo bem? Aqui é a Rebeca da Virtus Solution. '
        'Quando entra muito pedido de orçamento ao mesmo tempo na {nome_empresa}, '
        'a equipe dá conta de responder rápido no WhatsApp ou acaba escapando cliente?'
    ),
)

FOLLOWUP_STEP1_JURIDICO_ORG = (
    (
        'Olá, aqui é a Rebeca da Virtus Solution. Uma pergunta rápida sobre a {nome_empresa}: '
        'quando um cliente busca no Google em {cidade} antes de agendar uma consulta, '
        'ele encontra uma página institucional clara com as áreas de atuação de vocês?'
    ),
    (
        'Oi, pessoal da {nome_empresa}, Rebeca da Virtus Solution por aqui. '
        'Hoje vocês filtram o primeiro contato pelo WhatsApp de forma manual ou já usam alguma triagem antes de passar pro responsável?'
    ),
)

FOLLOWUP_STEP1_VARIATIONS_ORG = (
    (
        'Oi, aqui é a Rebeca da Virtus Solution. Uma dúvida rápida sobre a {nome_empresa}: '
        'quando alguém encontra vocês no Google em {cidade} fora do horário comercial, '
        'consegue tirar as dúvidas básicas e deixar contato ou precisa esperar até o dia seguinte?'
    ),
    (
        'Olá, pessoal da {nome_empresa}, Rebeca da Virtus Solution por aqui. '
        'Notei que vocês têm ótima reputação no Google em {cidade}, mas sem uma página oficial ligada ao perfil. '
        'Hoje o atendimento inicial pelo WhatsApp ainda depende 100% da equipe responder manualmente?'
    ),
    (
        'Oi, tudo bem? Aqui é a Rebeca da Virtus Solution. '
        'Vocês hoje olham para captação de novos clientes pelo Google em {cidade} ou preferem focar só em indicações?'
    ),
)

FOLLOWUP_STEP1_VARIATIONS_SOLO = (
    (
        'Oi, {nome_empresa}, aqui é a Rebeca da Virtus Solution. '
        'Uma pergunta rápida: quando um cliente busca seu nome no Google em {cidade} à noite, '
        'ele consegue ver seus serviços e deixar o agendamento encaminhado ou fica esperando retorno no WhatsApp?'
    ),
    (
        'Olá, {nome_empresa}, Rebeca da Virtus Solution por aqui. '
        'Sei que atender e ainda responder dúvidas repetidas no WhatsApp toma bastante tempo. '
        'Hoje você já usa alguma automação ou página pra filtrar os primeiros contatos?'
    ),
    (
        'Oi, {nome_empresa}, tudo bem? Aqui é a Rebeca da Virtus Solution. '
        'Você hoje busca trazer novos clientes pelo Google em {cidade} ou sua agenda já gira só por indicação?'
    ),
)

# Step 2 (micro-curiosity / concrete value offer before final break-up)
FOLLOWUP_STEP2_VALUE_ORG = (
    (
        'Oi, pessoal da {nome_empresa}, aqui é a Rebeca da Virtus Solution. '
        'Olhei como vocês aparecem nas buscas do Google em {cidade} comparado com quem está no topo: '
        'quer que eu mande um resumo curto em 3 pontos aqui mesmo, sem compromisso?'
    ),
    (
        'Olá, aqui é a Rebeca da Virtus Solution. '
        'Posso montar uma prévia rápida de como ficaria a página da {nome_empresa} com botão direto pro WhatsApp '
        'e respostas automáticas. Sem compromisso: você só dá uma olhada. Posso preparar?'
    ),
)

FOLLOWUP_STEP2_VALUE_SOLO = (
    (
        'Oi, {nome_empresa}, aqui é a Rebeca da Virtus Solution. '
        'Olhei como seu perfil aparece nas buscas do Google em {cidade} comparado com quem está no topo: '
        'quer que eu mande um resumo curto em 3 pontos aqui mesmo, sem compromisso?'
    ),
    (
        'Olá, {nome_empresa}, aqui é a Rebeca da Virtus Solution. '
        'Posso montar uma prévia rápida de como ficaria sua página profissional com agendamento direto pro WhatsApp. '
        'Sem compromisso: você só dá uma olhada. Posso preparar?'
    ),
)

FOLLOWUP_BREAKUP_VARIATIONS = (
    (
        'Olá! Aqui é a Rebeca da Virtus Solution. Vou encerrar o acompanhamento por aqui pra não tomar mais o tempo de vocês. '
        'Se em algum momento fizer sentido ver uma prévia pra {nome_empresa} sem compromisso, é só chamar. Ótima semana!'
    ),
    (
        'Oi! Imagino que a rotina na {nome_empresa} esteja bem corrida, então vou fechar o contato por aqui pra não incomodar. '
        'Se algum dia quiser estruturar o site ou automatizar o atendimento no WhatsApp, fico à disposição. Sucesso!'
    ),
    (
        'Olá! Como não tivemos retorno, vou encerrar por aqui pra respeitar seu tempo. '
        'Quando quiser conversar sobre presença no Google ou automação de WhatsApp em {cidade}, é só me chamar.'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_PREVIA = (
    (
        'Oi! Aqui é a Rebeca da Virtus Solution. Retomando rapidinho nossa conversa: '
        'posso preparar aquela prévia da {nome_empresa} sem compromisso pra vocês darem uma olhada com calma?'
    ),
    (
        'Olá, tudo bem? Só passando pra confirmar sobre aquela prévia da {nome_empresa}: '
        'quer que eu já deixe esse esboço pronto aqui ou prefere retomarmos em outra data?'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_ORG = (
    (
        'Oi! Aqui é a Rebeca da Virtus Solution, retomando nossa conversa anterior sobre a {nome_empresa}. '
        'Conseguiram pensar naquela ideia ou prefere que eu chame em uma data melhor?'
    ),
    (
        'Olá, pessoal da {nome_empresa}! Só pra não deixar nosso papo aberto: '
        'faz sentido retomarmos agora ou preferem alinhar mais pra frente?'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_SOLO = (
    (
        'Oi, {nome_empresa}, aqui é a Rebeca da Virtus Solution. '
        'Retomando nossa conversa anterior: faz sentido seguirmos agora ou prefere que eu te chame em uma data mais tranquila?'
    ),
    (
        'Olá, {nome_empresa}, tudo bem? Sobre o que conversamos antes, '
        'quer que eu prepare aquela prévia rápida sem compromisso ou prefere deixar pra depois?'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_BREAKUP = (
    (
        'Olá! Aqui é a Rebeca da Virtus Solution. Vou encerrar nosso acompanhamento por aqui pra não tomar mais seu tempo. '
        'Se mais pra frente quiser retomar nossa conversa sobre a {nome_empresa}, é só chamar por aqui. Ótima semana!'
    ),
    (
        'Oi! Sei que a rotina na {nome_empresa} é corrida, então vou fechar por aqui pra não incomodar. '
        'Quando quiser ver aquela prévia sem compromisso, fico à disposição.'
    ),
)

# Avoid auto-blasting very stale leads (> 7 days silent) which increases WhatsApp spam reports
FOLLOWUP_MAX_AUTO_AGE_DAYS = 7


def _followup_niche_bucket(niche: str) -> str:
    low = (niche or '').lower()
    if any(
        k in low
        for k in (
            'odonto',
            'dentist',
            'clínica',
            'clinica',
            'estétic',
            'estetic',
            'dermat',
            'fisiot',
            'psicol',
            'médic',
            'medic',
            'harmoniz',
            'nutri',
            'veterin',
            'saúde',
            'saude',
        )
    ):
        return 'saude'
    if any(
        k in low
        for k in (
            'ar-condicionado',
            'ar condicionado',
            'refrigera',
            'climatiz',
            'elétric',
            'eletric',
            'hidráulic',
            'hidraulic',
            'manuten',
            'oficina',
            'solar',
            'arquitet',
            'engenh',
            'vidra',
            'móveis',
            'moveis',
        )
    ):
        return 'servicos'
    if any(k in low for k in ('advoc', 'advog', 'contab', 'contad', 'imobil', 'consultor')):
        return 'juridico'
    return 'geral'


def _apply_company_prepositions(text: str, short_name: str, *, is_solo: bool) -> str:
    if is_solo or not short_name:
        return text
    if article_for_company(short_name) == 'o':
        text = text.replace(f'da {short_name}', f'do {short_name}')
        text = text.replace(f'na {short_name}', f'no {short_name}')
        text = text.replace(f'sobre a {short_name}', f'sobre o {short_name}')
        text = text.replace(f'pra {short_name}', f'pro {short_name}')
        text = text.replace(f'para a {short_name}', f'para o {short_name}')
        text = text.replace(f'pela {short_name}', f'pelo {short_name}')
    return text


def _is_welcome_bot_text(text: str) -> bool:
    low = (text or '').strip().lower()
    if not low:
        return False
    if any(override in low for override in HUMAN_INTENT_OVERRIDES):
        return False
    return any(marker in low for marker in WELCOME_BOT_MARKERS)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def classify_lead_silence(
    lead: Lead, handoff_triggers: str = ''
) -> tuple[SilenceReason, datetime, str] | None:
    """Return (silence_reason, last_outbound_dt, last_msg_text) if the lead is awaiting human response."""
    if (
        lead.stage not in ('abordado', 'em_conversa_ia')
        or not lead.ai_active
        or lead.dispatch_error is not None
    ):
        return None

    messages = sorted(
        list(lead.messages or []),
        key=lambda m: _as_utc(m.created_at) or datetime.min.replace(tzinfo=timezone.utc),
    )
    ai_messages = [m for m in messages if m.sender in ('ai', 'user')]
    if not ai_messages:
        return None

    lead_messages = [m for m in messages if m.sender == 'lead']
    last_ai = ai_messages[-1]
    last_ai_dt = _as_utc(last_ai.created_at) or _as_utc(lead.last_message_at) or _as_utc(lead.updated_at)
    if last_ai_dt is None:
        return None

    # Case 1: Zero replies at all (pure 'abordado')
    if not lead_messages:
        return 'sem_resposta', last_ai_dt, last_ai.text

    # Case 2: Only automated bot replies arrived (WhatsApp Business away/greeting/URA/dead-end bot)
    all_lead_are_bots = True
    for lm in lead_messages:
        sub_hist = [
            m
            for m in messages
            if (_as_utc(m.created_at) or last_ai_dt) <= (_as_utc(lm.created_at) or last_ai_dt)
        ]
        is_bot = (
            is_away_or_wait_auto_reply(sub_hist, handoff_triggers)
            or is_bot_loop_or_deadend_ivr(sub_hist)
            or (detect_ivr_commercial_option(sub_hist) is not None)
            or _is_welcome_bot_text(lm.text)
        )
        if not is_bot:
            all_lead_are_bots = False
            break

    if all_lead_are_bots:
        last_msg = messages[-1]
        ref_dt = _as_utc(lead.last_followup_at) or last_ai_dt
        return 'so_bot', max(ref_dt, last_ai_dt), last_msg.text

    # Case 3: Human replied earlier, then AI/user responded last and the lead went silent
    last_msg = messages[-1]
    if last_msg.sender in ('ai', 'user'):
        return 'sumiu_conversa', last_ai_dt, last_msg.text

    # Human sent the latest message (AI still owes a reply or debounce is pending) -> NOT a follow-up candidate
    return None


def is_followup_due(
    *,
    lead: Lead,
    last_outbound_dt: datetime,
    brain: BrainSettings,
    tz_name: str = 'America/Sao_Paulo',
    now: datetime | None = None,
    enforce_max_age: bool = True,
) -> bool:
    """Evaluate follow-up readiness: honors explicit next_followup_at, spaced cadence_days, or next-day rule."""
    now_utc = _as_utc(now) or datetime.now(timezone.utc)

    # 1. Explicit scheduled return date ("data combinada") overrides cadence & 7-day auto-age cap
    sched_utc = _as_utc(getattr(lead, 'next_followup_at', None))
    if sched_utc is not None:
        return now_utc >= sched_utc

    ref_utc = _as_utc(last_outbound_dt) or now_utc
    tz = ZoneInfo(tz_name)
    today_local = now_utc.astimezone(tz).date()
    ref_local_date = ref_utc.astimezone(tz).date()

    elapsed_hours = max(0.0, (now_utc - ref_utc).total_seconds() / 3600.0)
    delay_hours = max(4, int(brain.followup_delay_hours or 24))

    cadence = [
        int(d)
        for d in (getattr(brain, 'followup_cadence_days', None) or [])
        if isinstance(d, (int, float)) and int(d) > 0
    ]

    # Anti-ban guard: never auto-follow-up very old leads (> 7 days silent, or cadence max + 5 days)
    max_age_days = max(
        FOLLOWUP_MAX_AUTO_AGE_DAYS,
        (max(cadence) + 5) if cadence else FOLLOWUP_MAX_AUTO_AGE_DAYS,
    )
    if enforce_max_age and elapsed_hours > max_age_days * 24:
        return False

    # 2. Spaced multi-step cadence (e.g. [2, 5, 8] -> D+2, +3d = D+5, +3d = D+8)
    if cadence:
        step_idx = int(lead.followup_count or 0)
        if step_idx == 0:
            required_days = cadence[0]
        elif step_idx < len(cadence):
            required_days = max(1, cadence[step_idx] - cadence[step_idx - 1])
        else:
            required_days = (
                max(1, cadence[-1] - cadence[-2]) if len(cadence) >= 2 else max(1, cadence[0])
            )
        days_elapsed_local = (today_local - ref_local_date).days
        return days_elapsed_local >= required_days

    # 3. Default backward-compatible mode: next-day for step 1, delay_hours for subsequent steps
    if today_local <= ref_local_date and bool(brain.followup_next_day):
        return False

    if lead.followup_count == 0 and bool(brain.followup_next_day):
        return today_local > ref_local_date

    return elapsed_hours >= delay_hours


def choose_followup_message(
    lead: Lead,
    brain: BrainSettings,
    *,
    step_number: int | None = None,
    seed: int = 0,
    silence_reason: SilenceReason | None = None,
) -> str:
    """Render a natural, niche-aware, emoji-free follow-up message adapted for company, solo, or stalled chats."""
    max_fu = max(1, int(brain.max_followups or 2))
    next_step = step_number if step_number is not None else ((lead.followup_count or 0) + 1)
    templates = brain.followup_templates or DEFAULT_FOLLOWUP_TEMPLATES
    is_solo = is_personal_professional_name(lead.company_name)
    is_final_step = next_step >= max_fu and max_fu >= 2

    if silence_reason is None:
        classified = classify_lead_silence(lead, handoff_triggers=brain.handoff_triggers)
        if classified is not None:
            silence_reason = classified[0]

    short_city = clean_city_name(lead.city)
    short_name = clean_company_name(lead.company_name, short_city)
    idx_seed = seed + sum(ord(c) for c in (lead.id or '0')[:6])

    # Stalled active conversations (human replied earlier and stopped) get contextual warm copy
    if silence_reason == 'sumiu_conversa':
        outbound_texts = ' '.join(
            (m.text or '').lower() for m in (lead.messages or []) if m.sender in ('ai', 'user')
        )
        offered_preview = 'prévia' in outbound_texts or 'previa' in outbound_texts
        if is_final_step:
            raw = FOLLOWUP_SUMIU_CONVERSA_BREAKUP[idx_seed % len(FOLLOWUP_SUMIU_CONVERSA_BREAKUP)]
        elif offered_preview:
            raw = FOLLOWUP_SUMIU_CONVERSA_PREVIA[idx_seed % len(FOLLOWUP_SUMIU_CONVERSA_PREVIA)]
        elif is_solo:
            raw = FOLLOWUP_SUMIU_CONVERSA_SOLO[idx_seed % len(FOLLOWUP_SUMIU_CONVERSA_SOLO)]
        else:
            raw = FOLLOWUP_SUMIU_CONVERSA_ORG[idx_seed % len(FOLLOWUP_SUMIU_CONVERSA_ORG)]

        rendered = (
            raw.replace('{nome_empresa}', short_name)
            .replace('{cidade}', short_city)
            .replace('{nicho}', lead.niche)
        )
        rendered = _apply_company_prepositions(rendered, short_name, is_solo=is_solo)
        rendered = _adapt_to_singular(rendered) if is_solo else rendered
        return sanitize_ai_reply(rendered)

    # If the user customized a specific template for this step (different from default), honor it
    tpl_idx = min(max(0, next_step - 1), len(templates) - 1) if templates else -1
    if tpl_idx >= 0:
        tpl_content = (templates[tpl_idx].get('content') or '').strip()
        default_contents = {t['content'].strip() for t in DEFAULT_FOLLOWUP_TEMPLATES}
        if tpl_content and tpl_content not in default_contents:
            rendered = render_first_message(tpl_content, lead)
            rendered = _apply_company_prepositions(rendered, short_name, is_solo=is_solo)
            rendered = _adapt_to_singular(rendered) if is_solo else rendered
            return sanitize_ai_reply(rendered)

    if is_final_step:
        raw = FOLLOWUP_BREAKUP_VARIATIONS[idx_seed % len(FOLLOWUP_BREAKUP_VARIATIONS)]
    elif next_step == 2 and max_fu >= 3:
        pool = FOLLOWUP_STEP2_VALUE_SOLO if is_solo else FOLLOWUP_STEP2_VALUE_ORG
        raw = pool[idx_seed % len(pool)]
    elif is_solo:
        raw = FOLLOWUP_STEP1_VARIATIONS_SOLO[idx_seed % len(FOLLOWUP_STEP1_VARIATIONS_SOLO)]
    else:
        bucket = _followup_niche_bucket(lead.niche)
        if bucket == 'saude':
            pool = FOLLOWUP_STEP1_SAUDE_ORG
        elif bucket == 'servicos':
            pool = FOLLOWUP_STEP1_SERVICOS_ORG
        elif bucket == 'juridico':
            pool = FOLLOWUP_STEP1_JURIDICO_ORG
        else:
            pool = FOLLOWUP_STEP1_VARIATIONS_ORG
        raw = pool[idx_seed % len(pool)]

    rendered = (
        raw.replace('{nome_empresa}', short_name)
        .replace('{cidade}', short_city)
        .replace('{nicho}', lead.niche)
    )
    rendered = _apply_company_prepositions(rendered, short_name, is_solo=is_solo)
    rendered = _adapt_to_singular(rendered) if is_solo else rendered
    return sanitize_ai_reply(rendered)


async def generate_ai_followup_message(
    *,
    db: AsyncSession,
    lead: Lead,
    brain: BrainSettings,
    silence_reason: SilenceReason | None = None,
) -> tuple[str, str, str]:
    """Generate a concise, contextual WhatsApp follow-up via Groq/Gemini/OpenAI, falling back to template."""
    fallback = choose_followup_message(lead, brain, silence_reason=silence_reason)
    settings = get_settings()
    conn = await get_or_create_connection_settings(db)
    provider = (conn.ai_provider or 'groq').strip().lower()
    explicit_key = (conn.ai_api_key or '').strip()

    groq_key = (explicit_key if provider == 'groq' else '') or settings.groq_api_key.strip()
    gemini_key = (explicit_key if provider == 'gemini' else '') or settings.gemini_api_key.strip()
    openai_key = (explicit_key if provider == 'openai' else '') or settings.openai_api_key.strip()

    if not any((groq_key, gemini_key, openai_key)):
        return fallback, 'template_fallback', 'deterministic'

    short_city = clean_city_name(lead.city)
    short_name = clean_company_name(lead.company_name, short_city)
    next_step = (lead.followup_count or 0) + 1
    max_fu = max(1, int(brain.max_followups or 2))
    is_final = next_step >= max_fu and max_fu >= 2

    recent_msgs = sorted(
        list(lead.messages or []),
        key=lambda m: _as_utc(m.created_at) or datetime.min.replace(tzinfo=timezone.utc),
    )[-8:]
    transcript = '\n'.join(
        f"- {'Cliente' if m.sender == 'lead' else 'Rebeca'}: {(m.text or '').strip()}"
        for m in recent_msgs
        if (m.text or '').strip()
    )

    system_prompt = (
        'Você é a Rebeca, assistente virtual da Virtus Solution (empresa de desenvolvimento de sites, sistemas, '
        'IA e automações de WhatsApp). Escreva UMA única mensagem curta de follow-up para WhatsApp em português do Brasil.\n'
        'Regras obrigatórias:\n'
        '- Máximo 2 frases curtas (até 260 caracteres), tom humano, educado e direto.\n'
        '- NUNCA use emojis, asteriscos, markdown, aspas ao redor da mensagem ou explicações/pensamentos.\n'
        '- NUNCA use clichês como "subir minha mensagem", "passando só pra lembrar" ou "não sei se viu".\n'
        '- Se o cliente já respondeu antes, cite naturalmente o contexto específico que ele trouxe.\n'
        '- Se for o toque final (despedida), encerre com elegância sem pressão deixando a porta aberta.\n'
        '- Caso contrário, termine com uma pergunta leve de baixo atrito (ou propondo uma prévia rápida sem compromisso).\n'
        '- Retorne APENAS o texto final da mensagem a enviar ao cliente.'
    )
    user_prompt = (
        f'Empresa: {short_name}\n'
        f'Nicho: {lead.niche}\n'
        f'Cidade: {short_city}\n'
        f'Diagnóstico: {lead.diagnostic}\n'
        f'Motivo do silêncio: {silence_reason or "sumiu_conversa"}\n'
        f'Toque: #{next_step} de {max_fu} ({"Despedida/Break-up" if is_final else "Retomada"})\n'
        f'Histórico recente:\n{transcript or "(sem histórico)"}\n\n'
        'Escreva a mensagem de follow-up agora:'
    )

    async def _call_openai_compat(api_key: str, model: str, base_url: str | None = None) -> str:
        client = AsyncOpenAI(api_key=api_key, base_url=base_url) if base_url else AsyncOpenAI(api_key=api_key)
        resp = await client.chat.completions.create(
            model=model,
            messages=[
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_prompt},
            ],
            temperature=0.5,
            max_tokens=1024,
        )
        return (resp.choices[0].message.content or '').strip()

    async def _call_gemini_text(api_key: str, model: str) -> str:
        client = genai.Client(api_key=api_key)
        cfg = genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.5,
            max_output_tokens=600,
            thinking_config=genai_types.ThinkingConfig(include_thoughts=False),
        )
        resp = await client.aio.models.generate_content(
            model=model,
            contents=user_prompt,
            config=cfg,
        )
        candidates = getattr(resp, 'candidates', None) or []
        parts: list[str] = []
        if candidates and getattr(candidates[0], 'content', None):
            for p in getattr(candidates[0].content, 'parts', None) or []:
                if getattr(p, 'thought', False):
                    continue
                if getattr(p, 'text', None):
                    parts.append(str(p.text))
        return (' '.join(parts).strip() or (getattr(resp, 'text', None) or '').strip())

    attempts: list[tuple[str, str]] = []
    if provider == 'groq':
        if groq_key:
            attempts.append(('groq', settings.groq_model))
            if settings.groq_fallback_model and settings.groq_fallback_model != settings.groq_model:
                attempts.append(('groq', settings.groq_fallback_model))
        if gemini_key:
            attempts.append(('gemini', settings.gemini_model))
        if openai_key:
            attempts.append(('openai', settings.openai_model))
    elif provider == 'gemini':
        if gemini_key:
            attempts.append(('gemini', settings.gemini_model))
        if groq_key:
            attempts.append(('groq', settings.groq_model))
            if settings.groq_fallback_model and settings.groq_fallback_model != settings.groq_model:
                attempts.append(('groq', settings.groq_fallback_model))
        if openai_key:
            attempts.append(('openai', settings.openai_model))
    else:
        if openai_key:
            attempts.append(('openai', settings.openai_model))
        if groq_key:
            attempts.append(('groq', settings.groq_model))
            if settings.groq_fallback_model and settings.groq_fallback_model != settings.groq_model:
                attempts.append(('groq', settings.groq_fallback_model))
        if gemini_key:
            attempts.append(('gemini', settings.gemini_model))

    for prov, model in attempts:
        try:
            if prov == 'groq':
                raw = await _call_openai_compat(groq_key, model, base_url=settings.groq_base_url)
            elif prov == 'gemini':
                raw = await _call_gemini_text(gemini_key, model)
            else:
                raw = await _call_openai_compat(openai_key, model)
            cleaned = sanitize_ai_reply(raw).strip().strip('"').strip("'")
            if len(cleaned) >= 20:
                return cleaned, prov, model
        except Exception as exc:
            logger.warning(
                'Falha ao gerar follow-up contextual via %s (%s): %s',
                prov,
                model,
                exc,
            )

    return fallback, 'template_fallback', 'deterministic'


def brain_to_followup_settings(brain: BrainSettings) -> FollowupSettingsSchema:
    templates = brain.followup_templates or DEFAULT_FOLLOWUP_TEMPLATES
    cadence = [
        int(d)
        for d in (getattr(brain, 'followup_cadence_days', None) or [])
        if isinstance(d, (int, float)) and int(d) > 0
    ]
    return FollowupSettingsSchema(
        followup_enabled=bool(brain.followup_enabled),
        followup_next_day=bool(brain.followup_next_day),
        followup_delay_hours=int(brain.followup_delay_hours or 24),
        max_followups=int(brain.max_followups or 2),
        followup_auto_no_interest=bool(brain.followup_auto_no_interest),
        followup_cadence_days=cadence,
        followup_daily_quota=max(0, int(getattr(brain, 'followup_daily_quota', 0) or 0)),
        followup_window_start=(getattr(brain, 'followup_window_start', '') or '').strip(),
        followup_window_end=(getattr(brain, 'followup_window_end', '') or '').strip(),
        followup_ai_enabled=bool(getattr(brain, 'followup_ai_enabled', True)),
        followup_templates=templates,  # type: ignore[arg-type]
    )


async def build_followup_overview(
    db: AsyncSession,
    redis_service: RedisService,
    *,
    tz_name: str = 'America/Sao_Paulo',
    now: datetime | None = None,
) -> FollowupOverviewOut:
    now_utc = _as_utc(now) or datetime.now(timezone.utc)
    brain = await get_or_create_brain_settings(db)
    queued_ids = await redis_service.followup_queue_ids()

    res = await db.execute(
        select(Lead)
        .options(selectinload(Lead.messages))
        .where(
            Lead.stage.in_(('abordado', 'em_conversa_ia')),
            Lead.ai_active.is_(True),
            Lead.dispatch_error.is_(None),
        )
        .order_by(Lead.last_message_at.asc().nullsfirst())
    )
    leads = list(res.scalars().all())
    max_fu = max(1, int(brain.max_followups or 2))

    # Recovery metrics across all leads that ever received at least 1 follow-up
    fu_res = await db.execute(
        select(Lead)
        .options(selectinload(Lead.messages))
        .where(Lead.followup_count > 0)
    )
    followed_leads = list(fu_res.scalars().all())
    recovered_count = 0
    for fl in followed_leads:
        if fl.stage in ('assumir_conversa', 'proposta_fechado'):
            recovered_count += 1
            continue
        last_fu_dt = _as_utc(fl.last_followup_at)
        if last_fu_dt is not None:
            has_human_reply_after = any(
                m.sender == 'lead'
                and (_as_utc(m.created_at) or datetime.min.replace(tzinfo=timezone.utc)) > last_fu_dt
                and not _is_welcome_bot_text(m.text)
                for m in (fl.messages or [])
            )
            if has_human_reply_after:
                recovered_count += 1
    total_followed = len(followed_leads)
    recovery_rate = round((recovered_count / total_followed) * 100) if total_followed > 0 else 0
    followups_sent_today = await redis_service.get_daily_stat('followups_sent')

    candidates: list[FollowupCandidateOut] = []
    ready_count = 0
    waiting_count = 0
    queued_count = 0
    completed_count = 0
    scheduled_count = 0

    for idx, lead in enumerate(leads):
        classified = classify_lead_silence(lead, handoff_triggers=brain.handoff_triggers)
        if classified is None:
            continue
        silence_reason, last_out_dt, last_msg_text = classified
        hours_since = round(max(0.0, (now_utc - last_out_dt).total_seconds() / 3600.0), 1)
        sched_dt = _as_utc(getattr(lead, 'next_followup_at', None))
        is_scheduled = sched_dt is not None
        if is_scheduled:
            scheduled_count += 1

        status: FollowupStatus
        if lead.id in queued_ids:
            status = 'queued'
            queued_count += 1
        elif lead.followup_count >= max_fu and not is_scheduled:
            status = 'completed'
            completed_count += 1
        elif is_followup_due(
            lead=lead,
            last_outbound_dt=last_out_dt,
            brain=brain,
            tz_name=tz_name,
            now=now_utc,
        ):
            status = 'ready'
            ready_count += 1
        else:
            status = 'waiting'
            waiting_count += 1

        next_step = min(max_fu, lead.followup_count + 1)
        preview = choose_followup_message(
            lead,
            brain,
            step_number=next_step,
            seed=idx,
            silence_reason=silence_reason,
        )

        candidates.append(
            FollowupCandidateOut(
                lead_id=lead.id,
                company_name=lead.company_name,
                niche=lead.niche,
                city=lead.city,
                phone=lead.phone,
                diagnostic=lead.diagnostic,  # type: ignore[arg-type]
                stage=lead.stage,  # type: ignore[arg-type]
                silence_reason=silence_reason,
                status=status,
                followup_count=lead.followup_count,
                max_followups=max_fu,
                next_step=next_step,
                hours_since_last_outbound=hours_since,
                last_outbound_at=last_out_dt,
                last_followup_at=lead.last_followup_at,
                next_followup_at=sched_dt,
                is_scheduled=is_scheduled,
                last_message_text=last_msg_text[:240],
                preview_message=preview,
            )
        )

    order = {'ready': 0, 'queued': 1, 'waiting': 2, 'completed': 3}
    reason_order = {'sumiu_conversa': 0, 'sem_resposta': 1, 'so_bot': 2}
    candidates.sort(
        key=lambda c: (
            order[c.status],
            0 if (c.status == 'ready' and c.is_scheduled) else 1,
            reason_order[c.silence_reason],
            c.hours_since_last_outbound if c.silence_reason == 'sumiu_conversa' else -c.hours_since_last_outbound,
        )
    )

    return FollowupOverviewOut(
        settings=brain_to_followup_settings(brain),
        ready_count=ready_count,
        waiting_count=waiting_count,
        queued_count=queued_count,
        completed_count=completed_count,
        scheduled_count=scheduled_count,
        recovered_count=recovered_count,
        recovery_rate=recovery_rate,
        followups_sent_today=followups_sent_today,
        candidates=candidates,
    )


async def send_followup_to_lead(
    *,
    db: AsyncSession,
    lead: Lead,
    brain: BrainSettings,
    redis_service: RedisService,
    evolution_service: EvolutionService,
    custom_text: str | None = None,
    use_ai: bool = True,
) -> tuple[bool, str]:
    """Send a follow-up message via Evolution API and persist state atomically."""
    classified = classify_lead_silence(lead, handoff_triggers=brain.handoff_triggers)
    silence_reason = classified[0] if classified is not None else None

    if (custom_text or '').strip():
        text = sanitize_ai_reply(custom_text or '').strip()
    elif (
        use_ai
        and bool(getattr(brain, 'followup_ai_enabled', True))
        and silence_reason == 'sumiu_conversa'
    ):
        text, _, _ = await generate_ai_followup_message(
            db=db,
            lead=lead,
            brain=brain,
            silence_reason=silence_reason,
        )
    else:
        text = choose_followup_message(lead, brain, silence_reason=silence_reason)

    await redis_service.mark_outgoing_message(lead.id, text)
    sent_ok = await evolution_service.send_text_message(lead.phone, text)
    if not sent_ok:
        await redis_service.increment_daily_stat('evolution_errors', 1)
        return False, text

    now = datetime.now(timezone.utc)
    db.add(Message(lead_id=lead.id, sender='ai', text=text, created_at=now))
    lead.followup_count = int(lead.followup_count or 0) + 1
    lead.last_followup_at = now
    lead.next_followup_at = None
    lead.last_message_at = now
    await db.commit()

    await redis_service.increment_daily_stat('sent', 1)
    await redis_service.increment_daily_stat('followups_sent', 1)
    await redis_service.record_global_send()
    await redis_service.reset_circuit_failures()
    await redis_service.publish_event(
        'followup_sent',
        {
            'lead_id': lead.id,
            'company_name': lead.company_name,
            'followup_count': lead.followup_count,
        },
    )
    logger.info(
        'Follow-up #%s enviado para %s (%s).',
        lead.followup_count,
        lead.company_name,
        lead.phone,
        extra={
            'event': 'followup_sent',
            'lead_id': lead.id,
            'followup_count': lead.followup_count,
        },
    )
    return True, text
