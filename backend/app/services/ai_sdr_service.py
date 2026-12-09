import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Literal

from google import genai
from google.genai import types as genai_types
from openai import AsyncOpenAI

from app.core.config import get_settings
from app.models.lead import BrainSettings, Lead, Message

logger = logging.getLogger('garimpo.ai_sdr')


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
)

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


def is_away_or_wait_auto_reply(history: list[Message], handoff_triggers: str = '') -> bool:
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

    # Instant WhatsApp Business greeting/notice arriving <= 10s after our opening message
    last_ai = ai_messages[-1]
    lead_after_ai = [
        m for m in history if m.sender == 'lead' and m.created_at and last_ai.created_at and m.created_at >= last_ai.created_at
    ]
    if lead_after_ai:
        first_reply_delta = (lead_after_ai[0].created_at - last_ai.created_at).total_seconds()
        if 0 <= first_reply_delta <= 10 and any(
            phrase in last_lead_text for phrase in INSTANT_AUTO_GREETING_PHRASES
        ):
            return True

    return False


def build_system_prompt(lead: Lead, brain: BrainSettings) -> str:
    if lead.rating is not None and lead.rating >= 4.5:
        reviews_info = f' ({lead.reviews_count} avaliações)' if lead.reviews_count else ''
        rating_line = f'- Avaliação no Google: {lead.rating:.1f} estrelas{reviews_info}\n'
    else:
        rating_line = (
            '- Avaliação no Google: Sem avaliações relevantes cadastradas '
            '(NUNCA elogie nota, estrelas ou "ótima reputação no Google"!)\n'
        )

    return (
        f'{brain.persona_prompt}\n\n'
        f'PROBLEMA QUE RESOLVEMOS:\n{brain.problem_solved}\n\n'
        f'OBJEÇÕES COMUNS:\n{brain.common_objections}\n\n'
        f'GATILHOS OBRIGATÓRIOS PARA TRANSFERIR PARA HUMANO:\n{brain.handoff_triggers}\n\n'
        f'DADOS DO LEAD ATUAL:\n'
        f'- Empresa: {lead.company_name}\n'
        f'- Nicho: {lead.niche}\n'
        f'- Cidade: {lead.city} ({lead.neighborhood})\n'
        f'- Diagnóstico do Site: {lead.diagnostic}\n'
        f'{rating_line}\n'
        'MÉTODO DE CONDUÇÃO — FECHAMENTO INVERTIDO:\n'
        '- NUNCA empurre venda, nunca faça pitch genérico nem liste benefícios sem o lead pedir.\n'
        '- NUNCA repita a mesma pergunta nem a mesma abertura que você já mandou no histórico. '
        'Se o lead apenas cumprimentou (ex.: "Bom dia", "Tudo e você?") após você já ter feito a pergunta diagnóstica, '
        'responda o cumprimento de forma leve e avance mudando o ângulo ou indo direto ao ponto sem copiar a frase anterior.\n'
        '- Conduza em 4 passos naturais, sempre com mensagens curtas (máx. 2–3 frases) e no máximo 1 pergunta leve por turno:\n'
        '  1) Diagnóstico (máx. 2 perguntas no total — não vire interrogatório): faça o lead falar com as próprias palavras como capta clientes hoje e onde está o gargalo.\n'
        '  2) Espelhamento: valide e devolva brevemente o que ele disse para gerar concordância (1º "sim"). Se o lead citar tráfego pago/anúncios, aproveite o gancho imediatamente.\n'
        '  3) Escada de sins e recuo tático: assim que o lead citar uma dor (ex.: leads chegam crus tirando dúvidas, dependência de indicação/Instagram ou tráfego pago trazendo curiosos), conecte a solução em 1 frase curta (página rápida focada em credibilidade + filtro + botão WhatsApp, não site cheio de texto). Use recuo tático APENAS se houver resistência real (ex.: sem tempo, agenda cheia), nunca como muleta no final de toda oferta.\n'
        '  4) ÚNICA OFERTA PERMITIDA (Abordagem A): a única entrega que você pode prometer é montar uma prévia sem compromisso da presença digital da empresa e depois combinar 5 minutinhos para mostrar (ex.: "Se fizer sentido, posso montar uma prévia sem compromisso de como ficaria a presença digital da [empresa] e depois combinamos 5 minutinhos pra eu te mostrar. Faz sentido?"). NUNCA prometa vídeo, áudio, print, link de portfólio ou "exemplo de 30 segundos".\n\n'
        'MENSAGENS PICOTADAS DO CLIENTE:\n'
        '- No WhatsApp, o cliente frequentemente quebra uma mesma ideia em 3 a 8 mensagens curtas seguidas (que chegam agrupadas com quebras de linha).\n'
        '- Leia TODAS as linhas do bloco como um único pensamento coeso antes de responder.\n'
        '- NUNCA responda linha por linha nem ignore o contexto das primeiras frases (ex.: se citou gestor de tráfego ou Google Meu Negócio no início e objeção de conversão no final, conecte tudo).\n'
        '- Responda com UMA única mensagem natural, direta e completa (máx. 2–3 frases curtas) que sintetize a objeção ou dor principal do bloco inteiro.\n\n'
        'REGRAS DE DECISÃO (SIGA ESTA ORDEM DE PRIORIDADE):\n'
        '1. PRIORIDADE MÁXIMA — CANAL RESTRITO / RECUSA DE CANAL: Somente se a mensagem '
        'RECUSAR explicitamente demandas comerciais ou afirmar que o WhatsApp é EXCLUSIVO '
        'para pacientes/clientes/agendamentos ou pedir para enviar para outro e-mail/número: '
        'NÃO envie texto e CHAME alertar_canal_inadequado.\n'
        '   IMPORTANTE: Saudações automáticas genéricas do WhatsApp Business como '
        '"Fulano agradece seu contato. Como podemos ajudar?" ou "Olá, seja bem-vindo!" '
        'NÃO são canal restrito — nesses casos, responda normalmente (regra 3) reforçando '
        'de forma breve o motivo do contato!\n'
        '2. PRIORIDADE ALTA — INTERESSE COMERCIAL / ACEITE DA PRÉVIA: Nunca invente preços fechados '
        'e nunca tente agendar horário sozinho. CHAME OBRIGATORIAMENTE transferir_para_humano SOMENTE em dois casos:\n'
        '   a) O cliente pediu explicitamente valores, orçamento, proposta, reunião ou ligação; OU\n'
        '   b) Você JÁ ofereceu a prévia personalizada em uma mensagem anterior e o cliente respondeu aceitando '
        '(ex.: "pode sim", "pode fazer", "pode preparar", "faz sentido", "topo", "quero ver").\n'
        '   ATENÇÃO: Se o cliente ainda está trazendo objeções (ex.: "site não converte", "já temos gestor de tráfego"), '
        'NÃO transfira ainda — responda normalmente (regra 3) contornando a objeção e oferecendo a prévia (Abordagem A).\n'
        '3. RESPOSTA NORMAL: Para qualquer outra resposta (incluindo saudações automáticas '
        '"como podemos ajudar?"), responda em português do Brasil de forma natural e curta (máximo 3 frases).'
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


def _build_gemini_contents(history: list[Message]) -> list[genai_types.Content]:
    """Build strictly alternating user/model turns for Gemini multiturn chat."""
    turns = merge_conversation_turns(history)
    contents_pairs: list[tuple[str, str]] = [
        ('user' if role == 'lead' else 'model', text) for role, text in turns
    ]

    if contents_pairs and contents_pairs[0][0] == 'model':
        contents_pairs.insert(
            0,
            (
                'user',
                '[Início da conversa: você enviou a primeira mensagem de prospecção abaixo para este lead.]',
            ),
        )

    return [
        genai_types.Content(
            role=role,
            parts=[genai_types.Part.from_text(text=text)],
        )
        for role, text in contents_pairs
    ]


class AiSdrService:
    """SDR intelligence powered by OpenAI or Google Gemini with Function Calling."""

    async def evaluate_conversation(
        self,
        *,
        lead: Lead,
        history: list[Message],
        brain: BrainSettings,
        provider: str,
        api_key: str,
    ) -> AiDecision:
        # Do not duplicate outreach when WhatsApp Business sends an automated away/waiting-queue reply
        if is_away_or_wait_auto_reply(history, handoff_triggers=brain.handoff_triggers):
            return AiDecision(
                action='ignore',
                reason='auto_reply_ausencia',
                provider_used='auto_reply_filter',
                model_used='rule',
            )

        settings = get_settings()
        effective_key = api_key.strip() or (
            settings.gemini_api_key if provider == 'gemini' else settings.openai_api_key
        )

        # Fallback rule-based trigger detection when API key is absent (dev/offline mode)
        if not effective_key:
            return self._offline_heuristic(lead=lead, history=history, brain=brain)

        system_prompt = build_system_prompt(lead, brain)

        if provider == 'gemini':
            return await self._call_gemini(
                api_key=effective_key,
                model=settings.gemini_model,
                fallback_model=settings.gemini_fallback_model,
                system_prompt=system_prompt,
                history=history,
            )

        return await self._call_openai(
            api_key=effective_key,
            model=settings.openai_model,
            system_prompt=system_prompt,
            history=history,
        )

    async def _call_openai(
        self,
        *,
        api_key: str,
        model: str,
        system_prompt: str,
        history: list[Message],
    ) -> AiDecision:
        client = AsyncOpenAI(api_key=api_key)
        messages: list[dict[str, str]] = [{'role': 'system', 'content': system_prompt}]
        for role, text in merge_conversation_turns(history):
            messages.append(
                {'role': 'user' if role == 'lead' else 'assistant', 'content': text}
            )

        response = await client.chat.completions.create(
            model=model,
            messages=messages,  # type: ignore[arg-type]
            tools=[HANDOFF_TOOL_SCHEMA, WRONG_CHANNEL_TOOL_SCHEMA],  # type: ignore[list-item]
            tool_choice='auto',
            temperature=0.4,
            max_tokens=500,
        )

        choice = response.choices[0].message
        if choice.tool_calls:
            for tool_call in choice.tool_calls:
                args = json.loads(tool_call.function.arguments or '{}')
                if tool_call.function.name == 'transferir_para_humano':
                    return AiDecision(
                        action='handoff',
                        handoff_summary=args.get(
                            'resumo_contexto',
                            'Lead demonstrou interesse comercial e solicitou atendimento.',
                        ),
                        reason=args.get('motivo', 'interesse_detectado'),
                        provider_used='openai',
                        model_used=model,
                    )
                if tool_call.function.name == 'alertar_canal_inadequado':
                    return AiDecision(
                        action='wrong_channel',
                        handoff_summary=args.get(
                            'resumo_contexto',
                            'Canal informou que não atende demandas comerciais por este número.',
                        ),
                        reason='canal_inadequado',
                        alternative_channel=args.get('canal_alternativo') or None,
                        provider_used='openai',
                        model_used=model,
                    )

        return AiDecision(
            action='reply',
            reply_text=(choice.content or '').strip()
            or 'Perfeito! Posso te explicar como funciona em 2 minutinhos?',
            provider_used='openai',
            model_used=model,
        )

    async def _call_gemini(
        self,
        *,
        api_key: str,
        model: str,
        fallback_model: str,
        system_prompt: str,
        history: list[Message],
    ) -> AiDecision:
        # Disable SDK's long internal retries so we can fail over fast to the fallback model
        client = genai.Client(
            api_key=api_key,
            http_options=genai_types.HttpOptions(
                timeout=12000,
                retry_options=genai_types.HttpRetryOptions(attempts=1),
            ),
        )

        handoff_declaration = genai_types.FunctionDeclaration(
            name='transferir_para_humano',
            description=HANDOFF_TOOL_SCHEMA['function']['description'],
            parameters=genai_types.Schema(
                type=genai_types.Type.OBJECT,
                properties={
                    'resumo_contexto': genai_types.Schema(
                        type=genai_types.Type.STRING,
                        description='Resumo objetivo da dor do cliente e o que ele solicitou.',
                    ),
                    'motivo': genai_types.Schema(
                        type=genai_types.Type.STRING,
                        description='Motivo do transbordo.',
                    ),
                },
                required=['resumo_contexto', 'motivo'],
            ),
        )

        wrong_channel_declaration = genai_types.FunctionDeclaration(
            name='alertar_canal_inadequado',
            description=WRONG_CHANNEL_TOOL_SCHEMA['function']['description'],
            parameters=genai_types.Schema(
                type=genai_types.Type.OBJECT,
                properties={
                    'resumo_contexto': genai_types.Schema(
                        type=genai_types.Type.STRING,
                        description='Resumo curto do que a recepção/bot informou sobre este número.',
                    ),
                    'canal_alternativo': genai_types.Schema(
                        type=genai_types.Type.STRING,
                        description='Outro canal, e-mail, número ou responsável informado (ou "Não informado").',
                    ),
                },
                required=['resumo_contexto'],
            ),
        )

        contents = _build_gemini_contents(history)
        candidate_models: list[str] = []
        for m in (
            model,
            fallback_model,
            'gemini-3.5-flash',
            'gemini-3.6-flash',
            'gemini-3.7-flash',
            'gemini-3.8-flash',
            'gemini-3.5-flash-lite',
            'gemini-3.1-flash-lite',
        ):
            if m and m not in candidate_models:
                candidate_models.append(m)

        response = None
        used_model = model
        last_error: Exception | None = None

        for candidate in candidate_models:
            use_low_thinking = True
            for attempt in range(2):
                try:
                    cfg_kwargs: dict = {
                        'system_instruction': system_prompt,
                        'tools': [
                            genai_types.Tool(
                                function_declarations=[
                                    handoff_declaration,
                                    wrong_channel_declaration,
                                ]
                            )
                        ],
                        'temperature': 0.4,
                        'max_output_tokens': 2048,
                    }
                    if use_low_thinking:
                        cfg_kwargs['thinking_config'] = genai_types.ThinkingConfig(
                            thinking_level=genai_types.ThinkingLevel.LOW
                        )

                    response = await asyncio.wait_for(
                        client.aio.models.generate_content(
                            model=candidate,
                            contents=contents,
                            config=genai_types.GenerateContentConfig(**cfg_kwargs),
                        ),
                        timeout=12.0,
                    )
                    used_model = candidate
                    break
                except Exception as exc:
                    last_error = exc
                    err_str = str(exc).upper()
                    if 'THINKING' in err_str and use_low_thinking:
                        logger.warning(
                            'Gemini %s rejeitou thinking_config (%s). Tentando sem thinking_config...',
                            candidate,
                            exc,
                        )
                        use_low_thinking = False
                        continue
                    is_timeout = isinstance(exc, (TimeoutError, asyncio.TimeoutError))
                    is_transient = is_timeout or any(
                        token in err_str
                        for token in (
                            '503',
                            '504',
                            'UNAVAILABLE',
                            '429',
                            'RESOURCE_EXHAUSTED',
                            'OVERLOADED',
                            'DEADLINE_EXCEEDED',
                        )
                    )
                    is_not_found = '404' in err_str or 'NOT_FOUND' in err_str
                    if is_transient and not is_timeout and attempt == 0:
                        logger.warning(
                            'Gemini %s retornou erro transitório (%s). Tentando novamente...',
                            candidate,
                            exc,
                        )
                        await asyncio.sleep(0.4)
                        continue
                    if is_transient or is_not_found:
                        logger.warning(
                            'Gemini %s lento/indisponível (%s). Trocando para fallback...',
                            candidate,
                            exc,
                        )
                        break
                    raise
            if response is not None:
                break

        if response is None:
            raise last_error or RuntimeError('Nenhum modelo Gemini respondeu.')

        if response.function_calls:
            for fn in response.function_calls:
                args = fn.args or {}
                if fn.name == 'transferir_para_humano':
                    return AiDecision(
                        action='handoff',
                        handoff_summary=str(
                            args.get(
                                'resumo_contexto',
                                'Lead demonstrou interesse e pediu atendimento humano.',
                            )
                        ),
                        reason=str(args.get('motivo', 'interesse_detectado')),
                        provider_used='gemini',
                        model_used=used_model,
                    )
                if fn.name == 'alertar_canal_inadequado':
                    alt = str(args.get('canal_alternativo') or '').strip()
                    return AiDecision(
                        action='wrong_channel',
                        handoff_summary=str(
                            args.get(
                                'resumo_contexto',
                                'Contato informou que este número não trata demandas comerciais.',
                            )
                        ),
                        reason='canal_inadequado',
                        alternative_channel=alt or None,
                        provider_used='gemini',
                        model_used=used_model,
                    )

        return AiDecision(
            action='reply',
            reply_text=(response.text or '').strip()
            or 'Entendi! Posso te mostrar um exemplo prático para o seu segmento?',
            provider_used='gemini',
            model_used=used_model,
        )

    def _offline_heuristic(
        self,
        *,
        lead: Lead,
        history: list[Message],
        brain: BrainSettings,
    ) -> AiDecision:
        turns = merge_conversation_turns(history)
        last_lead_text = next(
            (text.lower() for role, text in reversed(turns) if role == 'lead'), ''
        )
        if any(phrase in last_lead_text for phrase in WRONG_CHANNEL_HEURISTIC_PHRASES):
            return AiDecision(
                action='wrong_channel',
                handoff_summary=(
                    f'A recepção/bot de {lead.company_name} informou que este WhatsApp '
                    f'não atende demandas comerciais.'
                ),
                reason='canal_inadequado',
                alternative_channel='Não informado',
                provider_used='offline_heuristic',
                model_used='heuristic',
            )

        triggers = [t.strip().lower() for t in brain.handoff_triggers.split(',') if t.strip()]
        if any(trigger in last_lead_text for trigger in triggers):
            return AiDecision(
                action='handoff',
                handoff_summary=(
                    f'{lead.company_name} demonstrou interesse e mencionou termos de '
                    f'orçamento/fechamento na última mensagem.'
                ),
                reason='gatilho_detectado',
                provider_used='offline_heuristic',
                model_used='heuristic',
            )
        return AiDecision(
            action='reply',
            reply_text=(
                f'Entendi! Para empresas de {lead.niche} em {lead.city}, estruturamos uma página '
                'focada em aparecer no Google e levar o cliente direto para o WhatsApp. '
                'Faz sentido te mostrar um exemplo?'
            ),
            provider_used='offline_heuristic',
            model_used='heuristic',
        )
