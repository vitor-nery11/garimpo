import re
from dataclasses import dataclass
from typing import Literal

from app.models.lead import Message


@dataclass
class AiDecision:
    action: Literal['reply', 'handoff', 'wrong_channel', 'ignore']
    reply_text: str | None = None
    handoff_summary: str | None = None
    reason: str | None = None
    alternative_channel: str | None = None
    provider_used: str = 'offline_heuristic'
    model_used: str = 'heuristic'


HANDOFF_TOOL_SCHEMA = {
    'type': 'function',
    'function': {
        'name': 'transferir_para_humano',
        'description': (
            'Acione esta função APENAS quando o cliente pedir explicitamente orçamento, valores, '
            'proposta, reunião ou ligação, OU quando ele ACEITAR uma oferta de prévia/apresentação '
            'que VOCÊ JÁ FEZ em uma mensagem anterior (ex: "pode sim", "pode fazer", "topo"). '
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
    'em breve retornaremos',
    'favor aguardar',
    'aguarde que em breve',
    'respondidas durante o horário de atendimento',
    'respondidas durante o horario de atendimento',
    'fora do horário de atendimento',
    'fora do horario de atendimento',
    'no momento estamos ausentes',
    'assim que possível retornaremos',
    'assim que possivel retornaremos',
    'em breve entraremos em contato',
    'logo responderemos',
    'retornaremos seu contato',
    'estamos fechados no momento',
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
)

IVR_OPTION_LINE_RE = re.compile(r'^\s*\*?(\d{1,2})\*?\s*[-–—.):\]]\s*(.+)$')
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
    'falar com atendente',
    'falar com a equipe',
)


def detect_ivr_commercial_option(history: list[Message]) -> str | None:
    """Detect numbered WhatsApp IVR menus (e.g. '5 - Quero apresentar meu serviço') and return just the digit."""
    ai_messages = [m for m in history if m.sender in ('ai', 'user')]
    if not ai_messages:
        return None

    turns = merge_conversation_turns(history)
    last_lead_text = next(
        (text for role, text in reversed(turns) if role == 'lead'), ''
    )
    if not last_lead_text:
        return None

    options: list[tuple[str, str]] = []
    for line in last_lead_text.splitlines():
        match = IVR_OPTION_LINE_RE.match(line)
        if match:
            options.append((match.group(1), match.group(2).strip().lower()))

    if len(options) < 3:
        return None

    # Prefer explicit commercial/service/partnership options first, then "outros assuntos"
    for keyword in IVR_COMMERCIAL_KEYWORDS:
        for digit, label in options:
            if keyword in label:
                return digit

    return None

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


def is_away_or_wait_auto_reply(
    history: list[Message], handoff_triggers: str = ''
) -> bool:
    """Detect WhatsApp Business away / waiting-queue or instant (<10s) bot greetings after our opening."""
    ai_messages = [m for m in history if m.sender in ('ai', 'user')]
    if not ai_messages:
        return False

    turns = merge_conversation_turns(history)
    last_lead_text = next(
        (text.lower() for role, text in reversed(turns) if role == 'lead'), ''
    )
    if not last_lead_text:
        return False

    if any(phrase in last_lead_text for phrase in WRONG_CHANNEL_HEURISTIC_PHRASES):
        return False

    triggers = [t.strip().lower() for t in handoff_triggers.split(',') if t.strip()]
    if any(trigger in last_lead_text for trigger in triggers):
        return False

    if any(phrase in last_lead_text for phrase in AWAY_AUTO_REPLY_PHRASES):
        return True

    last_ai = ai_messages[-1]
    lead_after_ai = [
        m
        for m in history
        if m.sender == 'lead'
        and m.created_at
        and last_ai.created_at
        and m.created_at >= last_ai.created_at
    ]
    if lead_after_ai:
        first_reply_delta = (
            lead_after_ai[0].created_at - last_ai.created_at
        ).total_seconds()
        if 0 <= first_reply_delta <= 10 and any(
            phrase in last_lead_text for phrase in INSTANT_AUTO_GREETING_PHRASES
        ):
            return True

    return False
