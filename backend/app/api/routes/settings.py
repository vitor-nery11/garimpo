import io
import json
import zipfile
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_evolution_service, get_redis_service
from app.core.security import is_masked_secret, mask_secret
from app.db.session import Base, get_db
from app.models.lead import BrainSettings, Lead, Message
from app.schemas.settings import (
    BrainConfigSchema,
    BrainTestChatRequest,
    BrainTestChatResponse,
    BrainTestOpeningRequest,
    BrainTestOpeningResponse,
    BrainTestWhatsAppRequest,
    BrainTestWhatsAppResponse,
    ConnectionConfigSchema,
    TestAlertRequest,
    WhatsAppStatusOut,
)
from app.services.ai_sdr_service import AiSdrService
from app.services.defaults import (
    get_or_create_brain_settings,
    get_or_create_connection_settings,
)
from app.services.evolution_service import EvolutionService
from app.services.prospecting_service import (
    brazil_phone_variants,
    normalize_brazil_phone,
)
from app.services.rag_service import retrieve_relevant_chunks
from app.services.redis_service import RedisService
from app.worker.templates import choose_first_message, choose_service_opening

router = APIRouter(tags=['Configurações & Conexões'])


@router.get('/settings/brain', response_model=BrainConfigSchema)
async def get_brain_settings(db: AsyncSession = Depends(get_db)) -> BrainConfigSchema:
    brain = await get_or_create_brain_settings(db)
    return BrainConfigSchema(
        persona_prompt=brain.persona_prompt,
        problem_solved=brain.problem_solved,
        common_objections=brain.common_objections,
        handoff_triggers=brain.handoff_triggers,
        templates=brain.templates,  # type: ignore[arg-type]
        allowed_start_time=brain.allowed_start_time,
        allowed_end_time=brain.allowed_end_time,
        max_daily_messages=brain.max_daily_messages,
        min_interval_sec=brain.min_interval_sec,
        max_interval_sec=brain.max_interval_sec,
    )


@router.put('/settings/brain', response_model=BrainConfigSchema)
async def update_brain_settings(
    payload: BrainConfigSchema,
    db: AsyncSession = Depends(get_db),
) -> BrainConfigSchema:
    brain = await get_or_create_brain_settings(db)
    brain.persona_prompt = payload.persona_prompt
    brain.problem_solved = payload.problem_solved
    brain.common_objections = payload.common_objections
    brain.handoff_triggers = payload.handoff_triggers
    brain.templates = [t.model_dump() for t in payload.templates]
    brain.allowed_start_time = payload.allowed_start_time
    brain.allowed_end_time = payload.allowed_end_time
    brain.max_daily_messages = payload.max_daily_messages
    brain.min_interval_sec = payload.min_interval_sec
    brain.max_interval_sec = max(payload.min_interval_sec, payload.max_interval_sec)
    await db.commit()
    return payload


@router.get('/settings/connections', response_model=ConnectionConfigSchema)
async def get_connection_settings(
    db: AsyncSession = Depends(get_db),
) -> ConnectionConfigSchema:
    conn = await get_or_create_connection_settings(db)
    return ConnectionConfigSchema(
        alert_phone=conn.alert_phone,
        search_provider=conn.search_provider,  # type: ignore[arg-type]
        search_api_key=mask_secret(conn.search_api_key),
        ai_provider=conn.ai_provider,  # type: ignore[arg-type]
        ai_api_key=mask_secret(conn.ai_api_key),
    )


@router.put('/settings/connections', response_model=ConnectionConfigSchema)
async def update_connection_settings(
    payload: ConnectionConfigSchema,
    db: AsyncSession = Depends(get_db),
) -> ConnectionConfigSchema:
    conn = await get_or_create_connection_settings(db)
    conn.alert_phone = payload.alert_phone
    conn.search_provider = payload.search_provider
    if not is_masked_secret(payload.search_api_key):
        conn.search_api_key = payload.search_api_key
    conn.ai_provider = payload.ai_provider
    if not is_masked_secret(payload.ai_api_key):
        conn.ai_api_key = payload.ai_api_key
    await db.commit()
    return ConnectionConfigSchema(
        alert_phone=conn.alert_phone,
        search_provider=conn.search_provider,  # type: ignore[arg-type]
        search_api_key=mask_secret(conn.search_api_key),
        ai_provider=conn.ai_provider,  # type: ignore[arg-type]
        ai_api_key=mask_secret(conn.ai_api_key),
    )


@router.get('/whatsapp/status', response_model=WhatsAppStatusOut)
async def get_whatsapp_status(
    evolution_service: EvolutionService = Depends(get_evolution_service),
) -> WhatsAppStatusOut:
    return await evolution_service.get_connection_state()


@router.post('/whatsapp/connect', response_model=WhatsAppStatusOut)
async def connect_whatsapp(
    evolution_service: EvolutionService = Depends(get_evolution_service),
    redis_service: RedisService = Depends(get_redis_service),
) -> WhatsAppStatusOut:
    await redis_service.invalidate_wa_status_cache()
    return await evolution_service.connect_qr_code()


@router.post('/whatsapp/logout', response_model=dict[str, bool])
async def logout_whatsapp(
    evolution_service: EvolutionService = Depends(get_evolution_service),
    redis_service: RedisService = Depends(get_redis_service),
) -> dict[str, bool]:
    await redis_service.invalidate_wa_status_cache()
    ok = await evolution_service.logout_instance()
    return {'logged_out': ok}


@router.post('/whatsapp/test-alert', response_model=dict[str, str | bool])
async def send_test_alert(
    payload: TestAlertRequest,
    evolution_service: EvolutionService = Depends(get_evolution_service),
) -> dict[str, str | bool]:
    clean_phone = normalize_brazil_phone(payload.phone)
    if len(clean_phone) < 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Número inválido. Informe com DDI + DDD (ex: 5573988323477).',
        )

    wa_status = await evolution_service.get_connection_state()
    if not wa_status.connected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='WhatsApp de prospecção não está conectado. Pareie via QR Code primeiro.',
        )

    sent = await evolution_service.send_text_message(
        clean_phone,
        (
            '✅ *Teste de Alerta — Garimpo*\n\n'
            'Seu número pessoal está configurado para receber avisos em tempo real '
            'sempre que um lead ficar quente!'
        ),
    )
    if not sent:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail='Evolution API não confirmou o envio da mensagem de teste.',
        )

    return {'sent': True, 'phone': clean_phone}


@router.post('/settings/brain/test-chat', response_model=BrainTestChatResponse)
async def test_brain_chat(
    payload: BrainTestChatRequest,
    db: AsyncSession = Depends(get_db),
) -> BrainTestChatResponse:
    conn = await get_or_create_connection_settings(db)

    simulated_lead = Lead(
        id='sim-lead',
        company_name=payload.company_name,
        niche=payload.niche,
        city=payload.city,
        neighborhood=payload.neighborhood,
        phone='5500000000000',
        diagnostic=payload.diagnostic,
        stage='em_conversa_ia',
        ai_active=True,
    )
    service_focus_map = {
        'site': (
            'SERVIÇO-ALVO NESTE TESTE: SITE / PÁGINA RÁPIDA NO GOOGLE. '
            'Foque a conversa em presença no Google local, credibilidade e página rápida com botão pro WhatsApp. '
            'Só mencione agendamento/automação se o próprio lead citar dor de agenda ou atendimento.'
        ),
        'agendamento_whatsapp': (
            'SERVIÇO-ALVO NESTE TESTE: AGENDAMENTO ONLINE + CONFIRMAÇÃO E LEMBRETE NO WHATSAPP. '
            'Foque a conversa em faltas na agenda, desmarques de última hora e tempo perdido confirmando horários manualmente.'
        ),
        'triagem_ia': (
            'SERVIÇO-ALVO NESTE TESTE: ATENDENTE / TRIAGEM COM IA NO WHATSAPP. '
            'Foque a conversa em demora para responder, mensagens fora do horário comercial (noite/fim de semana) e dúvidas repetitivas.'
        ),
        'automacao_sistema': (
            'SERVIÇO-ALVO NESTE TESTE: AUTOMAÇÃO INTERNA / SISTEMA WEB SOB MEDIDA. '
            'Foque a conversa em processos manuais, planilhas, integrações entre ferramentas (CRM/WhatsApp/NF-e) e leitura de documentos.'
        ),
    }
    focus_note = service_focus_map.get(payload.target_service, '')
    problem_solved_text = (
        f'{payload.problem_solved}\n\n{focus_note}'
        if focus_note
        else payload.problem_solved
    )

    simulated_brain = BrainSettings(
        id=1,
        persona_prompt=payload.persona_prompt,
        problem_solved=problem_solved_text,
        common_objections=payload.common_objections,
        handoff_triggers=payload.handoff_triggers,
        templates=[],
    )
    history = [
        Message(id=f'sim-{idx}', lead_id='sim-lead', sender=m.sender, text=m.text)
        for idx, m in enumerate(payload.messages)
    ]

    selected_provider = payload.ai_provider or conn.ai_provider
    selected_api_key = (
        conn.ai_api_key if selected_provider == conn.ai_provider else ''
    )

    rag_query = next(
        (m.text for m in reversed(payload.messages) if m.sender == 'lead'), ''
    )
    retrieved_chunks = await retrieve_relevant_chunks(
        db,
        query=rag_query,
        niche=payload.niche,
        provider=selected_provider,
        api_key=selected_api_key,
        top_k=3,
    )

    ai_service = AiSdrService()
    try:
        decision = await ai_service.evaluate_conversation(
            lead=simulated_lead,
            history=history,
            brain=simulated_brain,
            provider=selected_provider,
            api_key=selected_api_key,
            retrieved_chunks=retrieved_chunks,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f'Erro ao consultar a IA ({selected_provider}): {exc}',
        ) from exc

    return BrainTestChatResponse(
        action=decision.action,
        reply_text=decision.reply_text,
        handoff_summary=decision.handoff_summary,
        reason=decision.reason,
        alternative_channel=decision.alternative_channel,
        provider_used=decision.provider_used,
        model_used=decision.model_used,
        rag_sources=decision.rag_sources,
    )


@router.post('/settings/brain/test-opening', response_model=BrainTestOpeningResponse)
async def preview_brain_opening(
    payload: BrainTestOpeningRequest,
    db: AsyncSession = Depends(get_db),
) -> BrainTestOpeningResponse:
    brain = await get_or_create_brain_settings(db)
    simulated_lead = Lead(
        id='sim-opening',
        company_name=payload.company_name.strip() or 'Empresa Teste',
        niche=payload.niche.strip() or 'Serviços Locais',
        city=payload.city.strip() or 'São Paulo',
        phone='5500000000000',
        diagnostic=payload.diagnostic,
        stage='na_fila',
        ai_active=True,
    )
    if payload.target_service and payload.target_service != 'geral':
        opening = choose_service_opening(
            simulated_lead,
            payload.target_service,
            payload.variation_index,
        )
    else:
        opening = choose_first_message(
            simulated_lead,
            payload.templates or brain.templates,
            payload.variation_index,
        )
    return BrainTestOpeningResponse(opening_message=opening)


@router.post('/settings/brain/test-whatsapp', response_model=BrainTestWhatsAppResponse)
async def test_brain_whatsapp(
    payload: BrainTestWhatsAppRequest,
    db: AsyncSession = Depends(get_db),
    evolution_service: EvolutionService = Depends(get_evolution_service),
    redis_service: RedisService = Depends(get_redis_service),
) -> BrainTestWhatsAppResponse:
    conn = await get_or_create_connection_settings(db)
    brain = await get_or_create_brain_settings(db)

    raw_target = (payload.phone or '').strip() or conn.alert_phone
    clean_phone = normalize_brazil_phone(raw_target)
    if len(clean_phone) < 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Cadastre um Telefone de Alerta válido em Conexões & Alertas antes de testar no WhatsApp.',
        )

    wa_status = await evolution_service.get_connection_state()
    if not wa_status.connected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='WhatsApp de prospecção não está conectado. Pareie via QR Code em Conexões & Alertas.',
        )

    # Ensure Evolution API forwards inbound replies from this test chat to FastAPI
    await evolution_service.ensure_webhook()

    # Sync current editor prompt into BrainSettings so the Worker replies using it
    brain.persona_prompt = payload.persona_prompt
    brain.problem_solved = payload.problem_solved
    brain.common_objections = payload.common_objections
    brain.handoff_triggers = payload.handoff_triggers

    variants = brazil_phone_variants(clean_phone)
    existing_res = await db.execute(select(Lead).where(Lead.phone.in_(variants)))
    lead = existing_res.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if lead is not None:
        await db.execute(delete(Message).where(Message.lead_id == lead.id))
        lead.company_name = payload.company_name
        lead.niche = payload.niche
        lead.city = payload.city
        lead.neighborhood = payload.neighborhood
        lead.diagnostic = payload.diagnostic
        lead.stage = 'abordado'
        lead.ai_active = True
        lead.handoff_summary = None
        lead.last_message_at = now
    else:
        lead = Lead(
            company_name=payload.company_name,
            niche=payload.niche,
            city=payload.city,
            neighborhood=payload.neighborhood,
            phone=clean_phone,
            diagnostic=payload.diagnostic,
            stage='abordado',
            ai_active=True,
            last_message_at=now,
        )
        db.add(lead)
        await db.flush()

    opening = (payload.opening_message or '').strip()
    if not opening:
        opening = choose_first_message(lead, brain.templates, 0)

    await redis_service.mark_outgoing_message(lead.id, opening)
    sent = await evolution_service.send_text_message(clean_phone, opening)
    if not sent:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail='Evolution API não confirmou o envio da mensagem inicial de teste.',
        )

    db.add(Message(lead_id=lead.id, sender='ai', text=opening, created_at=now))
    await db.commit()

    return BrainTestWhatsAppResponse(
        sent=True,
        lead_id=lead.id,
        phone=clean_phone,
        opening_message=opening,
    )


@router.get('/settings/backup')
async def download_database_backup(
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export all ORM tables as a compressed JSON backup archive (.zip)."""
    now = datetime.now(timezone.utc)
    tables_dump: dict[str, list[dict[str, object]]] = {}

    for table in Base.metadata.sorted_tables:
        result = await db.execute(select(table))
        tables_dump[table.name] = [dict(row) for row in result.mappings().all()]

    payload = {
        'exported_at': now.isoformat(),
        'format': 'garimpo-json-backup-v1',
        'tables': tables_dump,
    }
    json_bytes = json.dumps(
        payload, ensure_ascii=False, indent=2, default=str
    ).encode('utf-8')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('garimpo_backup.json', json_bytes)

    filename = f'garimpo_backup_{now.strftime("%Y-%m-%d_%H%M%S")}.zip'
    return Response(
        content=buf.getvalue(),
        media_type='application/zip',
        headers={
            'Content-Disposition': f'attachment; filename="{filename}"',
        },
    )
