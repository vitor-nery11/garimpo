from datetime import datetime, timezone
import logging
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.lead import BrainSettings, Lead, Message
from app.schemas.followup import (
    FollowupCandidateOut,
    FollowupOverviewOut,
    FollowupSettingsSchema,
    FollowupStatus,
    SilenceReason,
)
from app.services.defaults import DEFAULT_FOLLOWUP_TEMPLATES, get_or_create_brain_settings
from app.services.evolution_service import EvolutionService
from app.services.redis_service import RedisService
from app.services.sdr.guards import (
    detect_ivr_commercial_option,
    is_away_or_wait_auto_reply,
    is_bot_loop_or_deadend_ivr,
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

FOLLOWUP_STEP1_VARIATIONS_ORG = (
    (
        'Oi! Passando só pra subir minha mensagem acima — sei que a rotina na {nome_empresa} '
        'é corrida. Faz sentido trocarmos uma ideia rápida ou prefere deixar pra depois?'
    ),
    (
        'Olá, tudo bem? Retomando rapidinho a mensagem anterior sobre o perfil de vocês no Google '
        'em {cidade}. Vocês teriam interesse em dar uma olhada ou agora não é o melhor momento?'
    ),
    (
        'Oi! Só passando pra ver se conseguiram dar uma olhada na minha mensagem anterior sobre '
        'captação de clientes pelo Google. Sem pressa alguma, me avisa se faz sentido conversarmos!'
    ),
    (
        'Olá, pessoal! Sei que o WhatsApp aí da {nome_empresa} deve ser bem movimentado. '
        'Caso tenha ficado lá embaixo, me diz se faz sentido falarmos sobre a presença de vocês no Google.'
    ),
    (
        'Oi, tudo certo por aí em {cidade}? Só resgatando meu contato anterior sobre o Google Maps '
        '— se não for prioridade agora, sem problema nenhum, é só me avisar.'
    ),
    (
        'Olá! Queria apenas confirmar se chegou minha mensagem anterior pro pessoal da {nome_empresa}. '
        'Hoje vocês olham pra novos clientes vindos do Google ou preferem focar só nas indicações?'
    ),
    (
        'Oi! Passando rapidinho só pra não deixar o assunto perdido aqui. '
        'Se fizer sentido melhorar o perfil de vocês no Google em {cidade}, me dá um alô!'
    ),
    (
        'Olá, tudo bem? Retomando sem compromisso a mensagem anterior — sei que a semana passa voando. '
        'Vale trocarmos 2 minutinhos sobre captação pelo Google ou deixamos pra outra hora?'
    ),
)

FOLLOWUP_STEP1_VARIATIONS_SOLO = (
    (
        'Oi, {nome_empresa}! Passando só pra subir minha mensagem acima — sei que a rotina é corrida. '
        'Faz sentido trocarmos uma ideia rápida ou prefere deixar pra depois?'
    ),
    (
        'Olá, {nome_empresa}! Retomando rapidinho a mensagem anterior sobre o seu perfil no Google '
        'em {cidade}. Você teria interesse em dar uma olhada ou agora não é o melhor momento?'
    ),
    (
        'Oi, {nome_empresa}! Só passando pra ver se conseguiu dar uma olhada na minha mensagem '
        'anterior sobre captação de clientes pelo Google. Sem pressa alguma, me avisa se faz sentido!'
    ),
    (
        'Olá, {nome_empresa}, tudo certo? Sei que a agenda deve ser bem corrida em {cidade}. '
        'Se não for prioridade agora mexer no perfil do Google, sem problema nenhum — é só me dizer.'
    ),
    (
        'Oi, {nome_empresa}! Só resgatando meu contato anterior pra não ficar perdido no seu WhatsApp. '
        'Faz sentido conversarmos rapidinho sobre atrair mais contatos do Google?'
    ),
    (
        'Olá, {nome_empresa}! Passando rapidinho sem compromisso: você chegou a ver minha mensagem '
        'anterior sobre o Google Maps ou prefere deixar esse assunto pra um outro momento?'
    ),
)

FOLLOWUP_BREAKUP_VARIATIONS = (
    (
        'Olá! Só passando pra encerrar por aqui e não tomar mais o tempo de vocês. '
        'Se em algum momento fizer sentido ver aquela prévia pro perfil no Google sem compromisso, '
        'é só me dar um toque. Ótima semana!'
    ),
    (
        'Oi! Imagino que a semana esteja super corrida por aí, então vou fechar o contato por aqui '
        'pra não incomodar. Se algum dia quiser fortalecer a presença da {nome_empresa} no Google, '
        'fico à disposição. Sucesso!'
    ),
    (
        'Olá! Como não tive retorno, vou encerrar o acompanhamento por aqui pra respeitar seu tempo. '
        'Qualquer dia que quiser conversar sobre captação pelo Google em {cidade}, é só chamar. Abraço!'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_PREVIA = (
    (
        'Oi! Passando só pra confirmar se faz sentido eu montar aquela prévia sem compromisso '
        'da {nome_empresa} pra vocês já avaliarem com calma pra virada do ano. Sem pressão alguma!'
    ),
    (
        'Olá, tudo bem? Retomando rapidinho nossa conversa sobre a prévia da {nome_empresa} — '
        'quer que eu já deixe esse esboço pronto pra vocês darem uma olhada sem compromisso?'
    ),
    (
        'Oi! Sei que o dia a dia na {nome_empresa} é corrido. Caso ainda queira ver aquela prévia '
        'no Google sem compromisso pra começar o ano bem posicionado, me dá um alô por aqui!'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_ORG = (
    (
        'Oi! Passando só pra retomar nossa conversa por aqui — sei que a rotina na {nome_empresa} '
        'é bem corrida. Conseguiram pensar naquela ideia de organizar a presença no Google?'
    ),
    (
        'Olá, pessoal da {nome_empresa}! Só pra não deixar nosso papo perdido aqui no WhatsApp: '
        'faz sentido retomarmos agora ou preferem alinhar pensando já na virada para janeiro?'
    ),
    (
        'Oi, tudo bem? Sei que o pessoal aí deve estar na correria. Conseguiram falar com quem cuida '
        'dessa parte ou prefere que eu chame em outro momento?'
    ),
    (
        'Olá! Retomando rapidinho nossa conversa de antes sobre a captação da {nome_empresa} no Google. '
        'Se fizer sentido darmos sequência sem compromisso, estou por aqui!'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_SOLO = (
    (
        'Oi, {nome_empresa}! Passando só pra retomar nossa conversa por aqui — sei que a rotina é corrida. '
        'Faz sentido retomarmos agora ou prefere organizar já pensando em janeiro?'
    ),
    (
        'Olá, {nome_empresa}, tudo bem? Só pra não deixar nosso assunto perdido no WhatsApp: '
        'faz sentido prepararmos aquela prévia rápida sem compromisso ou prefere deixar pra depois?'
    ),
    (
        'Oi, {nome_empresa}! Retomando rapidinho nossa conversa anterior sobre sua presença no Google '
        'em {cidade}. Se quiser dar sequência sem pressão alguma, é só me responder por aqui!'
    ),
)

FOLLOWUP_SUMIU_CONVERSA_BREAKUP = (
    (
        'Olá! Só passando pra encerrar nosso acompanhamento por aqui pra não tomar mais o tempo de vocês. '
        'Se na virada de janeiro quiserem retomar aquela conversa sobre a {nome_empresa} no Google, '
        'é só me dar um toque. Ótima semana!'
    ),
    (
        'Oi! Como o fim de ano costuma ser corrido por aí, vou fechar nossa conversa por aqui pra não incomodar. '
        'Quando quiserem ver uma prévia pra {nome_empresa} sem compromisso, fico à disposição!'
    ),
)

def _apply_company_prepositions(text: str, short_name: str, *, is_solo: bool) -> str:
    if is_solo or not short_name:
        return text
    if article_for_company(short_name) == 'o':
        text = text.replace(f'da {short_name}', f'do {short_name}')
        text = text.replace(f'na {short_name}', f'no {short_name}')
    return text
# Avoid auto-blasting very stale leads (> 7 days silent) which increases WhatsApp spam reports
FOLLOWUP_MAX_AUTO_AGE_DAYS = 7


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
        sub_hist = [m for m in messages if (_as_utc(m.created_at) or last_ai_dt) <= (_as_utc(lm.created_at) or last_ai_dt)]
        is_bot = (
            is_away_or_wait_auto_reply(sub_hist, handoff_triggers)
            or is_bot_loop_or_deadend_ivr(sub_hist)
            or (detect_ivr_commercial_option(sub_hist) is not None)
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
    """Next-day rule: leads with no human reply by end of day enter follow-up on the next calendar day (capped at 7d age)."""
    now_utc = _as_utc(now) or datetime.now(timezone.utc)
    ref_utc = _as_utc(last_outbound_dt) or now_utc
    tz = ZoneInfo(tz_name)
    today_local = now_utc.astimezone(tz).date()
    ref_local_date = ref_utc.astimezone(tz).date()

    elapsed_hours = max(0.0, (now_utc - ref_utc).total_seconds() / 3600.0)
    delay_hours = max(4, int(brain.followup_delay_hours or 24))

    # Anti-ban guard: never auto-follow-up very old leads (> 7 days silent) — high spam-report risk
    if enforce_max_age and elapsed_hours > FOLLOWUP_MAX_AUTO_AGE_DAYS * 24:
        return False

    # Never send two outbound follow-ups on the same calendar day
    if today_local <= ref_local_date and bool(brain.followup_next_day):
        return False

    # First follow-up with next-day rule: ready as soon as the calendar day turns!
    if lead.followup_count == 0 and bool(brain.followup_next_day):
        return today_local > ref_local_date

    # Subsequent follow-ups (or strict hour mode): require elapsed >= delay_hours
    return elapsed_hours >= delay_hours


def choose_followup_message(
    lead: Lead,
    brain: BrainSettings,
    *,
    step_number: int | None = None,
    seed: int = 0,
    silence_reason: SilenceReason | None = None,
) -> str:
    """Render a natural, anti-spam follow-up message adapted for company, solo, or stalled active chats."""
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
    idx_seed = seed + sum(ord(c) for c in lead.id[:6])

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
        return _adapt_to_singular(rendered) if is_solo else rendered

    # If the user customized a specific template for this step (different from default), honor it
    tpl_idx = min(max(0, next_step - 1), len(templates) - 1) if templates else -1
    if tpl_idx >= 0:
        tpl_content = (templates[tpl_idx].get('content') or '').strip()
        default_contents = {t['content'].strip() for t in DEFAULT_FOLLOWUP_TEMPLATES}
        if tpl_content and tpl_content not in default_contents:
            rendered = render_first_message(tpl_content, lead)
            return _adapt_to_singular(rendered) if is_solo else rendered

    if is_final_step:
        raw = FOLLOWUP_BREAKUP_VARIATIONS[idx_seed % len(FOLLOWUP_BREAKUP_VARIATIONS)]
    elif is_solo:
        raw = FOLLOWUP_STEP1_VARIATIONS_SOLO[idx_seed % len(FOLLOWUP_STEP1_VARIATIONS_SOLO)]
    else:
        raw = FOLLOWUP_STEP1_VARIATIONS_ORG[idx_seed % len(FOLLOWUP_STEP1_VARIATIONS_ORG)]

    rendered = (
        raw.replace('{nome_empresa}', short_name)
        .replace('{cidade}', short_city)
        .replace('{nicho}', lead.niche)
    )
    return _adapt_to_singular(rendered) if is_solo else rendered


def brain_to_followup_settings(brain: BrainSettings) -> FollowupSettingsSchema:
    templates = brain.followup_templates or DEFAULT_FOLLOWUP_TEMPLATES
    return FollowupSettingsSchema(
        followup_enabled=bool(brain.followup_enabled),
        followup_next_day=bool(brain.followup_next_day),
        followup_delay_hours=int(brain.followup_delay_hours or 24),
        max_followups=int(brain.max_followups or 2),
        followup_auto_no_interest=bool(brain.followup_auto_no_interest),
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

    candidates: list[FollowupCandidateOut] = []
    ready_count = 0
    waiting_count = 0
    queued_count = 0
    completed_count = 0

    for idx, lead in enumerate(leads):
        classified = classify_lead_silence(lead, handoff_triggers=brain.handoff_triggers)
        if classified is None:
            continue
        silence_reason, last_out_dt, last_msg_text = classified
        hours_since = round(max(0.0, (now_utc - last_out_dt).total_seconds() / 3600.0), 1)

        status: FollowupStatus
        if lead.id in queued_ids:
            status = 'queued'
            queued_count += 1
        elif lead.followup_count >= max_fu:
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
                last_message_text=last_msg_text[:240],
                preview_message=preview,
            )
        )

    order = {'ready': 0, 'queued': 1, 'waiting': 2, 'completed': 3}
    reason_order = {'sumiu_conversa': 0, 'sem_resposta': 1, 'so_bot': 2}
    candidates.sort(
        key=lambda c: (
            order[c.status],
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
) -> tuple[bool, str]:
    """Send a follow-up message via Evolution API and persist state atomically."""
    text = (custom_text or '').strip() or choose_followup_message(lead, brain)
    await redis_service.mark_outgoing_message(lead.id, text)
    sent_ok = await evolution_service.send_text_message(lead.phone, text)
    if not sent_ok:
        await redis_service.increment_daily_stat('evolution_errors', 1)
        return False, text

    now = datetime.now(timezone.utc)
    db.add(Message(lead_id=lead.id, sender='ai', text=text, created_at=now))
    lead.followup_count = int(lead.followup_count or 0) + 1
    lead.last_followup_at = now
    lead.last_message_at = now
    await db.commit()

    await redis_service.increment_daily_stat('sent', 1)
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
