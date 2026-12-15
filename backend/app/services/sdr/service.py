import asyncio
from collections.abc import Sequence
import json
import logging

from google import genai
from google.genai import types as genai_types
from openai import AsyncOpenAI

from app.core.config import get_settings
from app.models.lead import BrainSettings, Lead, Message
from app.services.rag_service import RetrievedChunk
from app.services.sdr.guards import (
    AiDecision,
    HANDOFF_TOOL_SCHEMA,
    WRONG_CHANNEL_HEURISTIC_PHRASES,
    WRONG_CHANNEL_TOOL_SCHEMA,
    detect_ivr_commercial_option,
    detect_polite_rejection,
    is_away_or_wait_auto_reply,
    is_bot_loop_or_deadend_ivr,
    merge_conversation_turns,
    sanitize_ai_reply,
)
from app.services.sdr.prompts import _build_gemini_contents, build_system_prompt

logger = logging.getLogger('garimpo.ai_sdr')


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
        retrieved_chunks: Sequence[RetrievedChunk] | None = None,
    ) -> AiDecision:
        # 1. Hard opt-out or polite rejection ("já temos empresa responsável / não temos interesse")
        #    NEVER insist after a polite refusal — prevents WhatsApp spam reports!
        is_rejected, goodbye_text, rej_reason = detect_polite_rejection(
            history, seed=sum(ord(c) for c in (lead.id or '0')[:6])
        )
        if is_rejected:
            return AiDecision(
                action='close_polite',
                reply_text=goodbye_text,
                reason=rej_reason,
                provider_used='anti_ban_guard',
                model_used='rule',
            )

        # 2. Bot-vs-bot loop or dead-end IVR menu (e.g. "não entendi sua resposta" or 1-Clínica/2-Lab)
        if is_bot_loop_or_deadend_ivr(history):
            return AiDecision(
                action='ignore',
                reason='bot_loop_or_deadend_ivr',
                provider_used='anti_ban_guard',
                model_used='rule',
            )

        # 3. Do not duplicate outreach when WhatsApp Business sends an automated away/waiting-queue reply
        if is_away_or_wait_auto_reply(history, handoff_triggers=brain.handoff_triggers):
            return AiDecision(
                action='ignore',
                reason='auto_reply_ausencia',
                provider_used='auto_reply_filter',
                model_used='rule',
            )

        # 4. Numbered WhatsApp IVR menu (e.g. "5 - Quero apresentar meu serviço") -> reply with ONLY the digit
        ivr_digit = detect_ivr_commercial_option(history)
        if ivr_digit is not None:
            return AiDecision(
                action='reply',
                reply_text=ivr_digit,
                reason=f'ivr_menu_option_{ivr_digit}',
                provider_used='ivr_router',
                model_used='rule',
            )

        settings = get_settings()
        effective_key = api_key.strip() or (
            settings.gemini_api_key if provider == 'gemini' else settings.openai_api_key
        )

        rag_sources = [c.to_source_dict() for c in (retrieved_chunks or [])]

        # Fallback rule-based trigger detection when API key is absent (dev/offline mode)
        if not effective_key:
            decision = self._offline_heuristic(lead=lead, history=history, brain=brain)
            decision.rag_sources = rag_sources
            return decision

        system_prompt = build_system_prompt(
            lead, brain, retrieved_chunks=retrieved_chunks
        )

        if provider == 'gemini':
            decision = await self._call_gemini(
                api_key=effective_key,
                model=settings.gemini_model,
                fallback_model=settings.gemini_fallback_model,
                system_prompt=system_prompt,
                history=history,
            )
            decision.rag_sources = rag_sources
            return decision

        decision = await self._call_openai(
            api_key=effective_key,
            model=settings.openai_model,
            system_prompt=system_prompt,
            history=history,
        )
        decision.rag_sources = rag_sources
        return decision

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
            reply_text=sanitize_ai_reply(choice.content or '')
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
                    is_quota = '429' in err_str or 'RESOURCE_EXHAUSTED' in err_str
                    is_transient = is_timeout or is_quota or any(
                        token in err_str
                        for token in (
                            '503',
                            '504',
                            'UNAVAILABLE',
                            'OVERLOADED',
                            'DEADLINE_EXCEEDED',
                        )
                    )
                    is_not_found = '404' in err_str or 'NOT_FOUND' in err_str
                    if is_transient and not is_timeout and not is_quota and attempt == 0:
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
            reply_text=sanitize_ai_reply(response.text or '')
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
