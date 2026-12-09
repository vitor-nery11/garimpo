import asyncio
import logging
import random
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.models.lead import Lead, Message
from app.services.ai_sdr_service import AiSdrService
from app.services.defaults import (
    get_or_create_brain_settings,
    get_or_create_connection_settings,
    is_within_business_hours,
)
from app.services.evolution_service import EvolutionService
from app.services.redis_service import RedisService

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
)
logger = logging.getLogger('garimpo.worker')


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

    # Remove parenthetical tags like "(previdenciário)"
    name = re.sub(r'\s*\([^)]*\)\s*', ' ', name).strip()

    # Keep the primary business name before '|' or ' - ' descriptive suffixes
    for sep in (' | ', '|', ' - ', ' – ', ' — '):
        if sep in name:
            head = name.split(sep, 1)[0].strip()
            if len(head) >= 4:
                name = head

    # Remove trailing solo-practitioner role titles (e.g. "Marcus Portugal Advogado Trabalhista" -> "Marcus Portugal")
    if not any(k in name.lower() for k in ORG_KEYWORDS):
        stripped_role = SOLO_ROLE_SUFFIX_RE.sub('', name).strip(' -|,')
        if len(stripped_role.split()) >= 2:
            name = stripped_role

    # Remove trailing city name repetition (e.g. "Habib Advocacia Ilhéus" -> "Habib Advocacia")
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
    # Fix feminine article before masculine nouns ("Vi a Escritório..." -> "Vi o Escritório...")
    if art == 'o':
        text = text.replace(f'Vi a {short_name}', f'Vi o {short_name}')
        text = text.replace(f'da {short_name}', f'do {short_name}')
    # Soften awkward "pessoal da Dra..." / "equipe da Dr..." for solo practitioners
    if is_personal_professional_name(lead.company_name):
        text = re.sub(r'\b(pessoal|equipe)\s+d[aeo]\s+', '', text, flags=re.IGNORECASE)
    # Fix awkward "agenda de Escritório de Advocacia"
    text = re.sub(r'agenda de Escritório de Advocacia', 'agenda do escritório', text, flags=re.IGNORECASE)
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
    greeting = f'Olá, {short_name}! Tudo bem?' if is_solo else f'Olá! Tudo bem? Vi {art} {short_name} aqui em {short_city}'

    # 1. Businesses with an existing website — honest Fechamento Invertido opening (never falsely claim site is down)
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

    # Helper to classify user-defined templates so we never send factually wrong claims
    def _mentions_instagram(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('instagram', 'link externo', 'linktree'))

    def _mentions_no_site(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('sem site', 'sem um site'))

    def _praises_rating(content: str) -> bool:
        low = content.lower()
        return any(tok in low for tok in ('avaliaç', 'nota excelente', 'ótima nota', 'ótimas'))

    # 2. Businesses with Instagram / Linktree / Free site
    if lead.diagnostic == 'so_instagram':
        matching = [t for t in templates if _mentions_instagram(t.get('content', ''))]
        if matching:
            chosen = matching[sent_today % len(matching)]
            return render_first_message(chosen.get('content', ''), lead)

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

        # Clean factual fallback when rating is absent or < 4.5 (never fabricate praise!)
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

    # Default fallback to user templates
    non_contradictory = [
        t for t in templates if not (lead.diagnostic == 'so_instagram' and _mentions_no_site(t.get('content', '')))
    ]
    pool = non_contradictory or templates
    chosen = pool[sent_today % len(pool)]
    return render_first_message(chosen.get('content', ''), lead)


async def process_one_dispatch(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_service: RedisService,
    evolution_service: EvolutionService,
    tz_name: str = 'America/Sao_Paulo',
) -> int:
    """Process at most 1 queued lead and return the anti-ban delay in seconds (0 if idle)."""
    if not await redis_service.is_worker_running():
        return 5

    async with session_factory() as db:
        brain = await get_or_create_brain_settings(db)
        if not is_within_business_hours(
            brain.allowed_start_time, brain.allowed_end_time, tz_name
        ):
            return 30

        sent_today = await redis_service.get_daily_stat('sent')
        if sent_today >= brain.max_daily_messages:
            logger.info('Limite diário de disparos atingido (%s).', brain.max_daily_messages)
            return 60

        lead_id = await redis_service.dequeue_lead()
        if not lead_id:
            return 3

        lock_token = await redis_service.acquire_lead_lock(lead_id, ttl_seconds=45)
        if not lock_token:
            await redis_service.enqueue_lead(lead_id)
            return 2

        try:
            result = await db.execute(select(Lead).where(Lead.id == lead_id))
            lead = result.scalar_one_or_none()
            if lead is None or lead.stage != 'na_fila' or not lead.ai_active:
                return 1

            templates = brain.templates or []
            if not templates:
                return 10

            text = choose_first_message(lead, templates, sent_today)

            await redis_service.mark_outgoing_message(lead.id, text)
            sent_ok = await evolution_service.send_text_message(lead.phone, text)
            if not sent_ok:
                retry_key = f'garimpo:dispatch:retries:{lead.id}'
                retries = int(await redis_service.client.incr(retry_key))
                await redis_service.client.expire(retry_key, 600)
                if retries <= 3:
                    logger.warning(
                        'Falha ao enviar 1ª mensagem via Evolution API para %s (%s) (tentativa %s/3). Re-enfileirando.',
                        lead.company_name,
                        lead.phone,
                        retries,
                    )
                    await redis_service.enqueue_lead(lead.id)
                    return 15
                logger.error(
                    'Falha ao enviar 1ª mensagem 3x para %s (%s). Mantendo em na_fila sem gravar envio falso.',
                    lead.company_name,
                    lead.phone,
                )
                return 10

            await redis_service.client.delete(f'garimpo:dispatch:retries:{lead.id}')

            now = datetime.now(timezone.utc)
            db.add(Message(lead_id=lead.id, sender='ai', text=text, created_at=now))
            lead.stage = 'abordado'
            lead.last_message_at = now
            await db.commit()

            await redis_service.increment_daily_stat('sent', 1)

            min_s = max(10, brain.min_interval_sec)
            max_s = max(min_s, brain.max_interval_sec)
            delay = random.randint(min_s, max_s)
            await redis_service.set_next_dispatch_at(time.time() + delay)
            logger.info(
                '1ª mensagem disparada para %s (%s). Próximo disparo em %ss.',
                lead.company_name,
                lead.phone,
                delay,
            )
            return delay
        finally:
            await redis_service.release_lead_lock(lead_id, lock_token)


async def process_ready_debounces(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_service: RedisService,
    evolution_service: EvolutionService,
    ai_service: AiSdrService,
) -> int:
    """Process all leads whose ~10s inbound message debounce window has expired."""
    ready_ids = await redis_service.get_ready_debounce_lead_ids()
    if not ready_ids:
        return 0

    processed = 0
    for lead_id in ready_ids:
        lock_token = await redis_service.acquire_lead_lock(lead_id, ttl_seconds=45)
        if not lock_token:
            continue

        try:
            buffered = await redis_service.pop_debounce_messages(lead_id)
            if not buffered:
                continue

            async with session_factory() as db:
                result = await db.execute(
                    select(Lead)
                    .options(selectinload(Lead.messages))
                    .where(Lead.id == lead_id)
                )
                lead = result.scalar_one_or_none()
                if lead is None or not lead.ai_active:
                    continue

                brain = await get_or_create_brain_settings(db)
                conn = await get_or_create_connection_settings(db)

                try:
                    decision = await ai_service.evaluate_conversation(
                        lead=lead,
                        history=list(lead.messages),
                        brain=brain,
                        provider=conn.ai_provider,
                        api_key=conn.ai_api_key,
                    )
                except Exception as exc:
                    retry_key = f'garimpo:debounce:retries:{lead_id}'
                    retries = int(await redis_service.client.incr(retry_key))
                    await redis_service.client.expire(retry_key, 300)
                    if retries <= 3:
                        logger.warning(
                            'Erro ao avaliar IA para %s (tentativa %s/3): %s. Reagendando em 15s.',
                            lead.company_name,
                            retries,
                            exc,
                        )
                        await redis_service.push_debounce_message(
                            lead_id, '\n'.join(buffered), debounce_seconds=15
                        )
                    else:
                        logger.error(
                            'IA falhou 3x para %s (%s). Desistindo deste turno.',
                            lead.company_name,
                            exc,
                        )
                    continue

                await redis_service.client.delete(f'garimpo:debounce:retries:{lead_id}')

                # Guard against stale replies: if the lead sent more fragments while the LLM
                # was generating a response, abort this reply so the next debounce cycle
                # answers the complete burst in a single coherent message.
                if decision.action == 'reply' and await redis_service.has_pending_debounce(lead_id):
                    logger.info(
                        'Novas mensagens chegaram para %s enquanto a IA gerava resposta; aguardando fim do bloco.',
                        lead.company_name,
                    )
                    continue

                now = datetime.now(timezone.utc)
                if decision.action == 'handoff':
                    lead.ai_active = False
                    lead.stage = 'assumir_conversa'
                    lead.handoff_summary = decision.handoff_summary
                    lead.last_message_at = now
                    await db.commit()

                    await evolution_service.send_hot_lead_alert(
                        alert_phone=conn.alert_phone,
                        company_name=lead.company_name,
                        lead_phone=lead.phone,
                        summary=decision.handoff_summary or 'Lead pediu atendimento humano.',
                    )
                    logger.info(
                        'Transbordo acionado pela IA para %s (%s).',
                        lead.company_name,
                        decision.reason,
                    )
                elif decision.action == 'wrong_channel':
                    alt_suffix = (
                        f' | Canal alternativo: {decision.alternative_channel}'
                        if decision.alternative_channel
                        and decision.alternative_channel.lower() != 'não informado'
                        else ''
                    )
                    summary_text = (
                        decision.handoff_summary
                        or 'Contato informou que este número não atende demandas comerciais.'
                    )
                    lead.ai_active = False
                    lead.stage = 'assumir_conversa'
                    lead.handoff_summary = f'⚠️ [Canal Restrito] {summary_text}{alt_suffix}'
                    lead.last_message_at = now
                    await db.commit()

                    await evolution_service.send_wrong_channel_alert(
                        alert_phone=conn.alert_phone,
                        company_name=lead.company_name,
                        lead_phone=lead.phone,
                        summary=summary_text,
                        alternative_channel=decision.alternative_channel,
                    )
                    logger.info(
                        'Alerta de canal restrito acionado pela IA para %s.',
                        lead.company_name,
                    )
                elif decision.action == 'ignore':
                    logger.info(
                        'Auto-resposta de ausência/fila detectada para %s (%s) — mantendo IA ativa e aguardando humano.',
                        lead.company_name,
                        decision.reason,
                    )
                elif decision.reply_text:
                    await redis_service.mark_outgoing_message(lead.id, decision.reply_text)
                    sent_ok = await evolution_service.send_text_message(
                        lead.phone, decision.reply_text
                    )
                    if not sent_ok:
                        retry_key = f'garimpo:debounce:retries:{lead_id}'
                        retries = int(await redis_service.client.incr(retry_key))
                        await redis_service.client.expire(retry_key, 300)
                        if retries <= 3:
                            logger.warning(
                                'Falha ao enviar resposta da IA via Evolution API para %s (tentativa %s/3). Reagendando em 15s.',
                                lead.company_name,
                                retries,
                            )
                            await redis_service.push_debounce_message(
                                lead_id, '\n'.join(buffered), debounce_seconds=15
                            )
                        else:
                            logger.error(
                                'Falha ao enviar resposta da IA 3x para %s. Desistindo deste turno.',
                                lead.company_name,
                            )
                        continue

                    db.add(
                        Message(
                            lead_id=lead.id,
                            sender='ai',
                            text=decision.reply_text,
                            created_at=now,
                        )
                    )
                    lead.stage = 'em_conversa_ia'
                    lead.last_message_at = now
                    await db.commit()
                    await redis_service.increment_daily_stat('sent', 1)
                    logger.info('IA respondeu para %s.', lead.company_name)

                processed += 1
        finally:
            await redis_service.release_lead_lock(lead_id, lock_token)

    return processed


async def dispatch_loop(
    redis_service: RedisService, evolution_service: EvolutionService
) -> None:
    settings = get_settings()
    while True:
        try:
            wait_seconds = await process_one_dispatch(
                session_factory=AsyncSessionLocal,
                redis_service=redis_service,
                evolution_service=evolution_service,
                tz_name=settings.timezone,
            )
            await asyncio.sleep(max(1, wait_seconds))
        except Exception as exc:
            logger.exception('Erro no loop de disparos: %s', exc)
            await asyncio.sleep(5)


async def debounce_loop(
    redis_service: RedisService,
    evolution_service: EvolutionService,
    ai_service: AiSdrService,
) -> None:
    while True:
        try:
            await process_ready_debounces(
                session_factory=AsyncSessionLocal,
                redis_service=redis_service,
                evolution_service=evolution_service,
                ai_service=ai_service,
            )
        except Exception as exc:
            logger.exception('Erro no loop de debounce IA: %s', exc)
        await asyncio.sleep(1.5)


async def reconcile_queued_leads(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_service: RedisService,
) -> int:
    """Re-enqueue any DB leads stuck in na_fila that are missing from the Redis queue."""
    queued_in_redis = await redis_service.queued_lead_ids()
    async with session_factory() as db:
        result = await db.execute(
            select(Lead.id)
            .where(Lead.stage == 'na_fila', Lead.ai_active.is_(True))
            .order_by(Lead.created_at.asc())
        )
        db_ids = [row[0] for row in result.all()]

    added = 0
    for lead_id in db_ids:
        if lead_id not in queued_in_redis:
            await redis_service.enqueue_lead(lead_id)
            added += 1
    if added:
        logger.info('Reconciliados %s lead(s) órfão(s) em na_fila de volta para o Redis.', added)
    return added


async def run_worker() -> None:
    redis_service = RedisService.from_settings()
    evolution_service = EvolutionService()
    ai_service = AiSdrService()
    await evolution_service.ensure_webhook()
    await reconcile_queued_leads(
        session_factory=AsyncSessionLocal, redis_service=redis_service
    )
    logger.info('Garimpo Worker iniciado (Disparos + Debounce IA).')
    try:
        await asyncio.gather(
            dispatch_loop(redis_service, evolution_service),
            debounce_loop(redis_service, evolution_service, ai_service),
        )
    finally:
        await redis_service.close()


if __name__ == '__main__':
    asyncio.run(run_worker())
