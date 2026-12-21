from datetime import datetime
import re
from dataclasses import dataclass, field
from typing import Literal
from zoneinfo import ZoneInfo

from app.models.lead import Message

AUDIO_MESSAGE_MARKER = '[Mensagem de áudio recebida]'


@dataclass
class AiDecision:
    action: Literal['reply', 'handoff', 'wrong_channel', 'ignore', 'close_polite']
    reply_text: str | None = None
    handoff_summary: str | None = None
    reason: str | None = None
    alternative_channel: str | None = None
    provider_used: str = 'offline_heuristic'
    model_used: str = 'heuristic'
    rag_sources: list[dict[str, object]] = field(default_factory=list)


HANDOFF_TOOL_SCHEMA = {
    'type': 'function',
    'function': {
        'name': 'transferir_para_humano',
        'description': (
            'Acione esta função APENAS quando o cliente pedir explicitamente orçamento, valores, '
            'proposta, reunião, ligação ou falar diretamente com uma pessoa/equipe humana, OU quando '
            'ele ACEITAR uma oferta de prévia/apresentação que VOCÊ JÁ FEZ em uma mensagem anterior '
            '(ex: "pode sim", "pode fazer", "topo"). '
            'NUNCA acione enquanto o cliente estiver levantando objeções ou dúvidas antes de aceitar a prévia.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'resumo_contexto': {
                    'type': 'string',
                    'description': (
                        'Resumo objetivo em 1-2 frases explicando a dor do cliente e o que ele pediu.'
                    ),
                },
                'motivo': {
                    'type': 'string',
                    'description': 'Motivo curto do transbordo (ex: pediu_orcamento).',
                },
            },
            'required': ['resumo_contexto', 'motivo'],
        },
    },
}

WRONG_CHANNEL_TOOL_SCHEMA = {
    'type': 'function',
    'function': {
        'name': 'alertar_canal_inadequado',
        'description': (
            'CHAME ESTA FUNÇÃO (sem enviar texto ao cliente) APENAS quando a mensagem RECUSAR '
            'explicitamente demandas comerciais/parcerias ou afirmar que este WhatsApp é EXCLUSIVO '
            'para pacientes, agendamentos ou atendimento da clínica/loja, ou indicar outro e-mail/número '
            'para assuntos comerciais. NÃO chame para saudações genéricas automáticas do WhatsApp Business '
            'como "agradece seu contato. Como podemos ajudar?" ou "Seja bem-vindo, qual seu nome?".'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'resumo_contexto': {
                    'type': 'string',
                    'description': (
                        'Resumo curto explicando o que a recepção ou bot respondeu sobre o canal.'
                    ),
                },
                'canal_alternativo': {
                    'type': 'string',
                    'description': (
                        'Outro número, e-mail, setor ou responsável informado na mensagem (ou "Não informado").'
                    ),
                },
            },
            'required': ['resumo_contexto'],
        },
    },
}

WRONG_CHANNEL_HEURISTIC_PHRASES = (
    'não consigo atender a esse tipo de mensagem',
    'canal é destinado',
    'canal exclusivo',
    'apenas para agendamento',
    'somente para agendamento',
    'somente pacientes',
    'apenas pacientes',
    'não tratamos esse assunto por aqui',
    'não tratamos demandas comerciais',
    'atendimento odontológico',
    'encaminhar para o responsável',
    'encaminhar sua mensagem para um responsável',
)

AWAY_AUTO_REPLY_PHRASES = (
    'aguarde nosso retorno',
    'aguardar nosso retorno',
    'aguarde um momento que iremos atender',
    'em breve retornaremos',
    'favor aguardar',
    'aguarde que em breve',
    'respondidas durante o horário de atendimento',
    'respondidas durante o horario de atendimento',
    'fora do horário de atendimento',
    'fora do horario de atendimento',
    'no momento estamos ausentes',
    'não estamos disponível',
    'nao estamos disponivel',
    'não estamos disponíveis',
    'nao estamos disponiveis',
    'nossos horários de atendimento',
    'nossos horarios de atendimento',
    'nosso horário de atendimento',
    'nosso horario de atendimento',
    'assim que possível retornaremos',
    'assim que possivel retornaremos',
    'assim que possível, retornaremos',
    'assim que possivel, retornaremos',
    'retornaremos sua mensagem',
    'dar continuidade ao seu atendimento',
    'assim que possível entraremos em contato',
    'assim que possivel entraremos em contato',
    'deixe sua mensagem que assim que possível',
    'deixe sua mensagem que assim que possivel',
    'retornaremos assim que possível',
    'retornaremos assim que possivel',
    'em breve entraremos em contato',
    'dará continuidade ao seu atendimento',
    'dara continuidade ao seu atendimento',
    'envie seu nome e o serviço desejado',
    'envie seu nome e o servico desejado',
    'em breve responderemos',
    'aguarde, já te atendemos',
    'aguarde, ja te atendemos',
    'horário de funcionamento',
    'horario de funcionamento',
    'temos 2 endereços',
    'temos 2 enderecos',
    'já te atendemos',
    'ja te atendemos',
    'darmos continuidade',
    'em poucos instantes',
    'logo responderemos',
    'retornaremos seu contato',
    'estamos fechados no momento',
    'estamos em horário de almoço',
    'estamos em horario de almoco',
    'estamos no horário de almoço',
    'estamos no horario de almoco',
    'nosso atendimento funciona de',
    'horário de atendimento:',
    'horario de atendimento:',
    'pedimos, gentilmente, que aguarde',
    'nossa equipe irá atendê-lo',
    'nossa equipe ira atende-lo',
    'nossa equipe irá atender',
    'nossa equipe ira atender',
    'será avaliada pela nossa equipe',
    'sera avaliada pela nossa equipe',
    'responder quando disponível',
    'responder quando disponivel',
    'assim que possível um de nossos',
    'em breve um de nossos',
    'não posso lhe dar um retorno imediato',
    'nao posso lhe dar um retorno imediato',
    'dentro de 15 minutos iremos te responder',
    'já conectei você com nossa equipe',
    'ja conectei voce com nossa equipe',
    'vão continuar o atendimento por aqui',
    'vao continuar o atendimento por aqui',
)

IVR_OPTION_LINE_RE = re.compile(
    r'^\s*\*?(\d{1,2})\*?(?:\ufe0f?\u20e3|\s*[-–—.):\]])\s*(.+)$'
)
IVR_COMMERCIAL_KEYWORDS = (
    'apresentar meu serviço',
    'apresentar meu servico',
    'oferecer serviço',
    'oferecer servico',
    'fornecedor',
    'parceria',
    'comercial',
    'outros assuntos',
    'outro assunto',
    'outras informações',
    'outras informacoes',
    'falar com atendente',
    'falar com a equipe',
)

BOT_LOOP_ERROR_PHRASES = (
    'não entendi sua resposta',
    'nao entendi sua resposta',
    'digite apenas o número',
    'digite apenas o numero',
    'digite apenas o *número*',
    'digite apenas o *numero*',
    'opção inválida',
    'opcao invalida',
    'não compreendi sua resposta',
    'nao compreendi sua resposta',
    'não consegui entender',
    'nao consegui entender',
    'escolha uma opção válida',
    'escolha uma opcao valida',
)

PHONE_SOURCE_PHRASES = (
    'como conseguiu meu número',
    'como conseguiu meu numero',
    'como conseguiram meu número',
    'como conseguiram meu numero',
    'onde pegou meu número',
    'onde pegou meu numero',
    'onde pegaram meu número',
    'onde pegaram meu numero',
    'de onde pegou meu número',
    'de onde pegou meu numero',
    'de onde tiraram meu número',
    'de onde tiraram meu numero',
)

PHONE_SOURCE_OPTOUT_REPLY = (
    'O contato estava disponível no perfil público no Google. '
    'Peço desculpas pelo incômodo, já removi seu número da nossa lista.'
)

HARD_OPTOUT_PHRASES = (
    'pare de mandar',
    'parar de mandar',
    'para de me mandar',
    'pare de me mandar',
    'não mandar mais',
    'nao mandar mais',
    'sai da minha lista',
    'não me chame mais',
    'nao me chame mais',
    'remova meu número',
    'remova meu numero',
    'remover meu número',
    'remover meu numero',
    'retire meu número',
    'retire meu numero',
    'retirar meu número',
    'retirar meu numero',
    'não me mande mais',
    'nao me mande mais',
    'vou denunciar',
    'vou bloquear',
    'para de encher',
)

POLITE_REJECTION_PHRASES = (
    'já temos uma empresa responsável',
    'ja temos uma empresa responsavel',
    'já temos empresa responsável',
    'ja temos empresa responsavel',
    'já temos uma equipe responsável',
    'ja temos uma equipe responsavel',
    'já temos equipe responsável',
    'ja temos equipe responsavel',
    'já temos equipe de marketing',
    'ja temos equipe de marketing',
    'tem uma equipe cuidando',
    'temos uma equipe cuidando',
    'equipe cuidando disso',
    'já temos quem cuida',
    'ja temos quem cuida',
    'já tem quem cuida',
    'ja tem quem cuida',
    'já temos alguém cuidando',
    'ja temos alguem cuidando',
    'não temos interesse',
    'nao temos interesse',
    'não tenho interesse',
    'nao tenho interesse',
    'sem interesse no momento',
    'não precisamos no momento',
    'nao precisamos no momento',
    'não preciso no momento',
    'nao preciso no momento',
    'no momento não precisamos',
    'no momento nao precisamos',
    'obrigado pelo contato, mas no momento',
    'agradecemos pelo seu contato',
    'agradeço o contato',
    'agradeco o contato',
)

POLITE_GOODBYE_VARIATIONS = (
    'Tudo bem, obrigada pela atenção! Se um dia fizer sentido, é só me chamar por aqui.',
    'Combinado, agradeço muito pela atenção! Se um dia fizer sentido, é só me chamar por aqui.',
    'Sem problemas, obrigada por avisar! Desejo muito sucesso por aí.',
)


_THOUGHT_LEAK_RE = re.compile(
    r'^\s*(?:\*\([^)]*\)\*|\((?:nota|obs|pensamento|racioc[ií]nio|interno|esta [ée] uma mensagem)[^)]*\)|\[(?:pensamento|nota|racioc[ií]nio)[^\]]*\])\s*',
    re.IGNORECASE,
)

_XML_THINK_RE = re.compile(r'<think>[\s\S]*?</think>', re.IGNORECASE)
_THINKING_HEADER_RE = re.compile(
    r'^(?:\*\*)?(?:thinking\s+process|thought\s+process|internal\s+reasoning)\s*:?',
    re.IGNORECASE,
)
_CHECKED_TAIL_RE = re.compile(r'\b(?:checked|done)\.\s*', re.IGNORECASE)

_EMOJI_RE = re.compile(r'[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+')


def sanitize_ai_reply(text: str) -> str:
    """Strip leaked LLM thought blocks, Thinking Process reasoning, and emojis before sending to WhatsApp."""
    cleaned = _XML_THINK_RE.sub('', (text or '').strip()).strip()
    if _THINKING_HEADER_RE.match(cleaned):
        checked_matches = list(_CHECKED_TAIL_RE.finditer(cleaned))
        if checked_matches:
            after_checked = cleaned[checked_matches[-1].end() :].strip()
            if after_checked:
                cleaned = after_checked
        else:
            # Fallback: extract last quoted or trailing Portuguese paragraph after numbered reasoning
            draft_match = re.search(
                r'(?:drafting the response|final response)\s*:\s*\n+\s*"?([^\n"]+)"?',
                cleaned,
                re.IGNORECASE,
            )
            if draft_match:
                cleaned = draft_match.group(1).strip()
            else:
                lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
                if lines:
                    cleaned = lines[-1]

    while True:
        updated = _THOUGHT_LEAK_RE.sub('', cleaned).strip()
        if updated == cleaned:
            break
        cleaned = updated
    cleaned = _EMOJI_RE.sub('', cleaned)
    cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
    cleaned = re.sub(r' +([.,!?])', r'\1', cleaned)
    return cleaned.strip()


def _extract_ivr_options(text: str) -> list[tuple[str, str]]:
    options: list[tuple[str, str]] = []
    for line in (text or '').splitlines():
        match = IVR_OPTION_LINE_RE.match(line)
        if match:
            options.append((match.group(1), match.group(2).strip().lower()))
    return options


def detect_ivr_commercial_option(history: list[Message]) -> str | None:
    """Detect numbered WhatsApp IVR menus (2+ options) with a commercial/other option and return ONLY the digit."""
    ai_messages = [m for m in history if m.sender in ('ai', 'user')]
    if not ai_messages:
        return None

    turns = merge_conversation_turns(history)
    last_lead_text = next(
        (text for role, text in reversed(turns) if role == 'lead'), ''
    )
    if not last_lead_text:
        return None

    options = _extract_ivr_options(last_lead_text)
    if len(options) < 2:
        return None

    for keyword in IVR_COMMERCIAL_KEYWORDS:
        for digit, label in options:
            if keyword in label:
                # Never repeat the exact same IVR digit twice in a row (breaks URA loops like Odontofaza 3 -> menu -> 3)
                prev_assistant = next(
                    (text.strip() for role, text in reversed(turns[:-1]) if role == 'assistant'),
                    '',
                )
                if prev_assistant == digit:
                    return None
                return digit

    return None


def is_bot_loop_or_deadend_ivr(history: list[Message]) -> bool:
    """Stop bot-vs-bot loops immediately (e.g. 'não entendi sua resposta' or menus with no commercial option)."""
    ai_messages = [m for m in history if m.sender in ('ai', 'user')]
    if not ai_messages:
        return False

    turns = merge_conversation_turns(history)
    last_lead_text = next(
        (text.lower() for role, text in reversed(turns) if role == 'lead'), ''
    )
    if not last_lead_text:
        return False

    # 1. Explicit bot confusion / invalid-option loop (e.g. Médico Center bug!)
    if any(phrase in last_lead_text for phrase in BOT_LOOP_ERROR_PHRASES):
        return True

    # 2. Numbered IVR menu (2+ options) that has NO commercial/other option (e.g. 1-Clínica / 2-Laboratório)
    options = _extract_ivr_options(last_lead_text)
    if len(options) >= 2 and detect_ivr_commercial_option(history) is None:
        return True

    return False


def detect_polite_rejection(
    history: list[Message], *, seed: int = 0
) -> tuple[bool, str | None, str]:
    """Detect opt-outs or polite rejections so the AI NEVER insists (prevents WhatsApp spam reports)."""
    ai_messages = [m for m in history if m.sender in ('ai', 'user')]
    if not ai_messages:
        return False, None, ''

    turns = merge_conversation_turns(history)
    last_lead_text = next(
        (text.lower() for role, text in reversed(turns) if role == 'lead'), ''
    )
    if not last_lead_text:
        return False, None, ''

    # Lead asked how we got their number -> honest, polite apology + permanent opt-out
    if any(phrase in last_lead_text for phrase in PHONE_SOURCE_PHRASES):
        return True, PHONE_SOURCE_OPTOUT_REPLY, 'phone_source_optout'

    # Hard opt-out -> close silently, ZERO further messages!
    if any(phrase in last_lead_text for phrase in HARD_OPTOUT_PHRASES):
        return True, None, 'hard_optout'

    # If the lead explicitly asked a question or showed buying interest, don't treat as rejection
    if '?' in last_lead_text and any(
        k in last_lead_text for k in ('quanto', 'valor', 'como funciona', 'prévia', 'previa')
    ):
        return False, None, ''

    # Polite rejection (e.g. "já temos equipe responsável! Agradeço o contato")
    matched_rejection = any(phrase in last_lead_text for phrase in POLITE_REJECTION_PHRASES)
    # Require explicit refusal/already-have-provider phrasing (avoid false positives on pure "agradeço o contato" inside a question)
    if matched_rejection and (
        'já temos' in last_lead_text
        or 'ja temos' in last_lead_text
        or 'tem uma equipe' in last_lead_text
        or 'temos uma equipe' in last_lead_text
        or 'equipe cuidando' in last_lead_text
        or 'quem cuida' in last_lead_text
        or 'alguém cuidando' in last_lead_text
        or 'alguem cuidando' in last_lead_text
        or 'não tem' in last_lead_text
        or 'nao tem' in last_lead_text
        or 'não tenh' in last_lead_text
        or 'nao tenh' in last_lead_text
        or 'sem interesse' in last_lead_text
        or 'não precis' in last_lead_text
        or 'nao precis' in last_lead_text
        or 'mas no momento' in last_lead_text
    ):
        goodbye = POLITE_GOODBYE_VARIATIONS[seed % len(POLITE_GOODBYE_VARIATIONS)]
        return True, goodbye, 'polite_rejection'

    return False, None, ''


def _is_within_local_hours(
    allowed_start: str,
    allowed_end: str,
    tz_name: str = 'America/Sao_Paulo',
    now: datetime | None = None,
) -> bool:
    try:
        current = now.astimezone(ZoneInfo(tz_name)) if now is not None else datetime.now(ZoneInfo(tz_name))
    except Exception:
        current = now or datetime.now()
    if current.weekday() >= 5:
        return False
    try:
        sh, sm = (int(p) for p in allowed_start.split(':'))
        eh, em = (int(p) for p in allowed_end.split(':'))
    except Exception:
        return True
    cur_m = current.hour * 60 + current.minute
    return (sh * 60 + sm) <= cur_m <= (eh * 60 + em)


def detect_audio_message(
    history: list[Message],
    *,
    allowed_start_time: str = '08:30',
    allowed_end_time: str = '18:00',
    tz_name: str = 'America/Sao_Paulo',
    now: datetime | None = None,
) -> tuple[bool, str | None, str]:
    """Detect incoming WhatsApp audio/voice notes so Rebeca acknowledges and hands off to a human."""
    latest_burst = _trailing_lead_burst(history)
    if not latest_burst:
        return False, None, ''

    marker_norm = AUDIO_MESSAGE_MARKER.lower()
    has_audio = any(
        marker_norm in (m.text or '').strip().lower()
        for m in latest_burst
    )
    if not has_audio:
        return False, None, ''

    if _is_within_local_hours(allowed_start_time, allowed_end_time, tz_name=tz_name, now=now):
        reply = (
            'Recebi seu áudio! Vou pedir pra alguém da equipe te responder por aqui ainda hoje.'
        )
    else:
        reply = (
            f'Recebi seu áudio! Vou pedir pra alguém da equipe te responder por aqui amanhã a partir das {allowed_start_time}.'
        )
    summary = (
        'Lead enviou mensagem de áudio no WhatsApp. Rebeca avisou que a equipe vai ouvir e responder.'
    )
    return True, reply, summary


INSTANT_AUTO_GREETING_PHRASES = (
    'agradece seu contato',
    'seja bem-vindo',
    'seja bem vindo',
    'seja muito bem-vindo',
    'seja muito bem vindo',
    'comunicamos que estamos atendendo',
    'como podemos ajudar',
    'como posso ajudar',
    'em que posso ajudar',
    'em que podemos ajudar',
)


def merge_conversation_turns(
    history: list[Message], max_turns: int = 15, max_raw_messages: int = 60
) -> list[tuple[str, str]]:
    """Merge consecutive fragments from the same speaker so multi-bubble bursts read as one turn."""
    merged: list[tuple[str, list[str]]] = []
    for msg in history[-max_raw_messages:]:
        role = 'lead' if msg.sender == 'lead' else 'assistant'
        text = (msg.text or '').strip()
        if not text:
            continue
        if merged and merged[-1][0] == role:
            merged[-1][1].append(text)
        else:
            merged.append((role, [text]))

    merged = merged[-max_turns:]
    return [(role, '\n'.join(parts)) for role, parts in merged]


def _trailing_lead_burst(history: list[Message], max_gap_sec: int = 60) -> list[Message]:
    """Return only the latest continuous burst of lead messages after the last assistant turn."""
    last_ai_idx = -1
    for idx, m in enumerate(history):
        if m.sender in ('ai', 'user'):
            last_ai_idx = idx

    trailing = [
        m
        for m in history[last_ai_idx + 1 :]
        if m.sender == 'lead' and (m.text or '').strip()
    ]
    if len(trailing) <= 1:
        return trailing

    burst = [trailing[-1]]
    for prev_msg in reversed(trailing[:-1]):
        curr_msg = burst[-1]
        if prev_msg.created_at and curr_msg.created_at:
            gap = (curr_msg.created_at - prev_msg.created_at).total_seconds()
            if gap > max_gap_sec:
                break
        burst.append(prev_msg)
    burst.reverse()
    return burst


def is_away_or_wait_auto_reply(
    history: list[Message], handoff_triggers: str = ''
) -> bool:
    """Detect WhatsApp Business away / waiting-queue or instant (<10s) bot greetings after our opening."""
    ai_messages = [m for m in history if m.sender in ('ai', 'user')]
    if not ai_messages:
        return False

    latest_burst = _trailing_lead_burst(history)
    if not latest_burst:
        return False

    last_lead_text = '\n'.join(
        (m.text or '').strip() for m in latest_burst if (m.text or '').strip()
    ).lower()
    if not last_lead_text:
        return False

    if any(phrase in last_lead_text for phrase in WRONG_CHANNEL_HEURISTIC_PHRASES):
        return False

    triggers = [t.strip().lower() for t in handoff_triggers.split(',') if t.strip()]
    if any(trigger in last_lead_text for trigger in triggers):
        return False

    if any(phrase in last_lead_text for phrase in AWAY_AUTO_REPLY_PHRASES):
        return True

    if any(
        greet in last_lead_text
        for greet in ('agradece seu contato', 'agradecemos pelo seu contato')
    ) and any(
        hint in last_lead_text
        for hint in (
            'como podemos ajudar',
            'endereço',
            'endereco',
            'horário',
            'horario',
            'segunda',
            'sábado',
            'sabado',
            'feriado',
        )
    ):
        return True

    last_ai = ai_messages[-1]
    if latest_burst[0].created_at and last_ai.created_at:
        first_reply_delta = (
            latest_burst[0].created_at - last_ai.created_at
        ).total_seconds()
        if 0 <= first_reply_delta <= 10 and any(
            phrase in last_lead_text for phrase in INSTANT_AUTO_GREETING_PHRASES
        ):
            return True

    return False


_WAIT_ACK_AI_PHRASES = (
    'aguardo seu retorno',
    'fico no aguardo',
    'aguardo você',
    'aguardo voce',
    'pode verificar com calma',
    'pode olhar com calma',
)
_WAIT_ACK_LEAD_TOKENS = frozenset(
    {
        'ok',
        'okay',
        'blz',
        'beleza',
        'certo',
        'ta',
        'tá',
        'tabom',
        'show',
        'combinado',
        'tranquilo',
        'valeu',
        'obrigado',
        'obrigada',
        'obg',
    }
)


def is_short_wait_ack(history: list[Message]) -> bool:
    """Ignore short acknowledgments ('Ok', 'Certo', 'Blz') sent right after we said we're waiting."""
    ai_messages = [m for m in history if m.sender in ('ai', 'user')]
    if not ai_messages:
        return False
    latest_burst = _trailing_lead_burst(history)
    if not latest_burst:
        return False

    last_ai_text = (ai_messages[-1].text or '').strip().lower()
    if not any(phrase in last_ai_text for phrase in _WAIT_ACK_AI_PHRASES):
        return False

    raw = ' '.join((m.text or '').strip().lower() for m in latest_burst)
    cleaned = re.sub(r'[^\wáéíóúâêôãõç\s]', '', raw).strip()
    if not cleaned:
        return False
    tokens = cleaned.split()
    return len(tokens) <= 2 and all(tok in _WAIT_ACK_LEAD_TOKENS for tok in tokens)
