import asyncio
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_evolution_service, get_redis_service
from app.db.session import Base, get_db
from app.main import create_app
from app.schemas.prospecting import ProspectingCandidateOut
from app.schemas.settings import WhatsAppStatusOut
from app.services.ai_sdr_service import AiDecision, AiSdrService, merge_conversation_turns
from app.services.prospecting_service import (
    ProspectingService,
    _extract_neighborhood_from_address,
    classify_website,
    is_brazil_mobile_phone,
    is_free_site_url,
    normalize_brazil_phone,
    score_and_rank_candidates,
)
from app.services.redis_service import RedisService, compute_adaptive_debounce
from app.worker.main import process_one_dispatch, process_ready_debounces


@pytest_asyncio.fixture
async def test_env() -> AsyncGenerator[dict, None]:
    engine = create_async_engine('sqlite+aiosqlite:///:memory:', echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    fake_redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    redis_service = RedisService(fake_redis_client)

    evolution_mock = AsyncMock()
    evolution_mock.get_connection_state.return_value = WhatsAppStatusOut(
        connected=True, state='open', instance_name='test_instance'
    )
    evolution_mock.check_whatsapp_numbers.side_effect = lambda phones: {
        p: True for p in phones
    }
    evolution_mock.send_text_message.return_value = True
    evolution_mock.send_hot_lead_alert.return_value = True

    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis_service] = lambda: redis_service
    app.dependency_overrides[get_evolution_service] = lambda: evolution_mock
    app.state.redis_service = redis_service

    yield {
        'app': app,
        'session_factory': session_factory,
        'redis_service': redis_service,
        'evolution_mock': evolution_mock,
    }

    await redis_service.close()
    await engine.dispose()


def test_classify_website_variants():
    diag1, web1, ig1 = classify_website(None)
    assert diag1 == 'sem_site'
    assert web1 is None and ig1 is None

    diag2, web2, ig2 = classify_website('https://www.instagram.com/clinicamodelo/')
    assert diag2 == 'so_instagram'
    assert web2 is None and ig2 == '@clinicamodelo'

    diag3, web3, _ = classify_website('https://linktr.ee/oficinatop')
    assert diag3 == 'so_instagram'
    assert web3 is None

    diag4, web4, ig4 = classify_website('odontopaulista.com.br')
    assert diag4 == 'possui_site'
    assert web4 == 'https://odontopaulista.com.br'
    assert ig4 is None


def test_normalize_brazil_phone():
    assert normalize_brazil_phone('(11) 98842-1094') == '5511988421094'
    assert normalize_brazil_phone('+55 19 99123-4478') == '5519991234478'
    assert (
        _extract_neighborhood_from_address(
            'Av. Paulista, 1000 - Bela Vista, São Paulo - SP, 01310-100'
        )
        == 'Bela Vista'
    )


@pytest.mark.asyncio
async def test_full_prospecting_dispatch_webhook_debounce_and_manual_takeover(
    test_env, monkeypatch
):
    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service: RedisService = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']

    async def fake_playwright_search(self, *, city, niche, limit, existing_phones):
        return self._fallback_candidates(
            city=city, niche=niche, limit=limit, existing_phones=existing_phones
        )

    monkeypatch.setattr(ProspectingService, '_search_playwright', fake_playwright_search)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # 1. Health & Default Connection Settings
        r_health = await client.get('/api/v1/health')
        assert r_health.status_code == 200
        assert r_health.json()['status'] == 'ok'

        r_conn = await client.get('/api/v1/settings/connections')
        assert r_conn.status_code == 200
        conn_data = r_conn.json()
        assert conn_data['search_provider'] == 'playwright'
        assert conn_data['ai_provider'] == 'gemini'
        assert conn_data['alert_phone'] == '5573988323477'

        # 2. Prospecting search via Playwright provider
        r_search = await client.post(
            '/api/v1/prospecting/search',
            json={'city': 'São Paulo', 'niche': 'Clínica Odontológica', 'limit': 3},
        )
        assert r_search.status_code == 200
        candidates = r_search.json()
        assert len(candidates) == 3

        # 3. Enqueue eligible candidate
        eligible = [c for c in candidates if c['diagnostic'] != 'possui_site']
        assert len(eligible) >= 1
        r_queue = await client.post(
            '/api/v1/prospecting/queue',
            json={'candidates': [eligible[0]]},
        )
        assert r_queue.status_code == 200
        q_data = r_queue.json()
        assert q_data['enqueued_count'] == 1
        lead_id = q_data['lead_ids'][0]

        # 4. Worker dispatches first message (force business hours check via brain update)
        r_brain = await client.get('/api/v1/settings/brain')
        brain_payload = r_brain.json()
        brain_payload['allowed_start_time'] = '00:00'
        brain_payload['allowed_end_time'] = '23:59'
        await client.put('/api/v1/settings/brain', json=brain_payload)

        delay = await process_one_dispatch(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
        )
        assert delay >= 60
        evolution_mock.send_text_message.assert_awaited()

        # Verify lead moved to 'abordado'
        r_lead = await client.get(f'/api/v1/leads/{lead_id}')
        assert r_lead.json()['stage'] == 'abordado'
        assert len(r_lead.json()['messages']) == 1

        # 5. Simulate fragmented WhatsApp messages via Evolution Webhook (debounce)
        phone = eligible[0]['phone']
        for idx, txt in enumerate(['Oi!', 'Tudo bem?', 'Quanto custa o orçamento?']):
            r_wh = await client.post(
                '/api/v1/webhooks/evolution',
                json={
                    'event': 'messages.upsert',
                    'instance': 'test_instance',
                    'data': {
                        'key': {
                            'id': f'msg-ext-{idx}',
                            'fromMe': False,
                            'remoteJid': f'{phone}@s.whatsapp.net',
                        },
                        'message': {'conversation': txt},
                    },
                },
            )
            assert r_wh.status_code == 200
            assert r_wh.json()['status'] == 'buffered_for_ai'

        # Force debounce expiry in FakeRedis so worker processes immediately
        await redis_service.client.set(f'garimpo:debounce:until:{lead_id}', '0')

        processed = await process_ready_debounces(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            ai_service=AiSdrService(),
        )
        assert processed == 1

        # Offline heuristic detects "orçamento" -> triggers handoff ('assumir_conversa') + pauses AI
        r_lead_after_ai = await client.get(f'/api/v1/leads/{lead_id}')
        lead_after = r_lead_after_ai.json()
        assert lead_after['stage'] == 'assumir_conversa'
        assert lead_after['ai_active'] is False
        assert lead_after['handoff_summary'] is not None

        # 6. Manual message from human disables AI and records sender='user'
        await client.patch(f'/api/v1/leads/{lead_id}/ai', json={'ai_active': True})
        r_manual = await client.post(
            f'/api/v1/leads/{lead_id}/messages',
            json={'text': 'Olá! Aqui é o Vitor, vou te enviar os valores.'},
        )
        assert r_manual.status_code == 201
        assert r_manual.json()['sender'] == 'user'

        r_lead_final = await client.get(f'/api/v1/leads/{lead_id}')
        assert r_lead_final.json()['ai_active'] is False

        # 7. Dashboard reflects metrics and hot lead
        r_dash = await client.get('/api/v1/dashboard')
        assert r_dash.status_code == 200
        dash = r_dash.json()
        assert dash['metrics']['hot_leads_count'] == 1
        assert dash['metrics']['replies_received_today'] == 3


@pytest.mark.asyncio
async def test_redis_concurrency_lock(test_env):
    redis_service: RedisService = test_env['redis_service']
    token1 = await redis_service.acquire_lead_lock('lead-xyz', ttl_seconds=10)
    assert token1 is not None
    token2 = await redis_service.acquire_lead_lock('lead-xyz', ttl_seconds=10)
    assert token2 is None  # Second concurrent worker is blocked
    await redis_service.release_lead_lock('lead-xyz', token1)
    token3 = await redis_service.acquire_lead_lock('lead-xyz', ttl_seconds=10)
    assert token3 is not None
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_send_test_alert_endpoint(test_env):
    app = test_env['app']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r = await client.post(
            '/api/v1/whatsapp/test-alert',
            json={'phone': '5573988323477'},
        )
        assert r.status_code == 200
        assert r.json() == {'sent': True, 'phone': '5573988323477'}
        evolution_mock.send_text_message.assert_awaited()


@pytest.mark.asyncio
async def test_brain_test_chat_endpoint(test_env):
    app = test_env['app']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # Normal objection reply (heuristic when offline without API key)
        r1 = await client.post(
            '/api/v1/settings/brain/test-chat',
            json={
                'company_name': 'Clínica Sorriso',
                'niche': 'Clínica Odontológica',
                'city': 'Salvador',
                'diagnostic': 'so_instagram',
                'persona_prompt': 'Consultor educado e objetivo.',
                'problem_solved': 'Sites focados em agendamento pelo Google.',
                'common_objections': 'Já tenho Instagram',
                'handoff_triggers': 'preço, orçamento, quanto custa',
                'messages': [
                    {'sender': 'ai', 'text': 'Olá! Vi a Clínica Sorriso em Salvador.'},
                    {'sender': 'lead', 'text': 'Oi, já usamos Instagram aqui.'},
                ],
            },
        )
        assert r1.status_code == 200
        data1 = r1.json()
        assert data1['action'] == 'reply'
        assert data1['reply_text']

        # Handoff trigger test
        r2 = await client.post(
            '/api/v1/settings/brain/test-chat',
            json={
                'company_name': 'Clínica Sorriso',
                'niche': 'Clínica Odontológica',
                'city': 'Salvador',
                'diagnostic': 'so_instagram',
                'persona_prompt': 'Consultor educado e objetivo.',
                'problem_solved': 'Sites focados em agendamento pelo Google.',
                'common_objections': '',
                'handoff_triggers': 'preço, orçamento, quanto custa',
                'messages': [
                    {'sender': 'ai', 'text': 'Olá! Vi a Clínica Sorriso em Salvador.'},
                    {'sender': 'lead', 'text': 'Interessante, quanto custa um orçamento?'},
                ],
            },
        )
        assert r2.status_code == 200
        data2 = r2.json()
        assert data2['action'] == 'handoff'
        assert data2['handoff_summary']

        # Override ai_provider='groq' uses Groq without passing Gemini's stored ai_api_key
        await client.put(
            '/api/v1/settings/connections',
            json={
                'alert_phone': '5573988323477',
                'search_provider': 'playwright',
                'search_api_key': '',
                'ai_provider': 'gemini',
                'ai_api_key': 'gemini-only-key',
            },
        )
        captured: dict[str, str] = {}
        from app.api.routes import settings as settings_route_mod

        orig_eval = settings_route_mod.AiSdrService.evaluate_conversation

        async def spy_eval(self, **kwargs):
            captured['provider'] = kwargs['provider']
            captured['api_key'] = kwargs['api_key']
            return AiDecision(
                action='reply',
                reply_text='Resposta simulada pela Groq!',
                provider_used='groq',
                model_used='openai/gpt-oss-120b',
            )

        settings_route_mod.AiSdrService.evaluate_conversation = spy_eval  # type: ignore[method-assign]
        try:
            r3 = await client.post(
                '/api/v1/settings/brain/test-chat',
                json={
                    'company_name': 'Clínica Sorriso',
                    'niche': 'Clínica Odontológica',
                    'city': 'Salvador',
                    'diagnostic': 'so_instagram',
                    'persona_prompt': 'Consultor educado e objetivo.',
                    'problem_solved': 'Sites focados em agendamento pelo Google.',
                    'common_objections': '',
                    'handoff_triggers': 'preço, orçamento',
                    'ai_provider': 'groq',
                    'messages': [
                        {'sender': 'ai', 'text': 'Olá!'},
                        {'sender': 'lead', 'text': 'Como funciona?'},
                    ],
                },
            )
            assert r3.status_code == 200
            assert r3.json()['provider_used'] == 'groq'
            assert captured == {'provider': 'groq', 'api_key': ''}
        finally:
            settings_route_mod.AiSdrService.evaluate_conversation = orig_eval  # type: ignore[method-assign]


@pytest.mark.asyncio
async def test_gemini_fallback_on_503(monkeypatch):
    from types import SimpleNamespace
    from app.models.lead import Message
    from app.services.sdr import service as sdr_service_mod

    called_models: list[str] = []

    class FakeModels:
        async def generate_content(self, *, model, contents, config):
            called_models.append(model)
            if model == 'gemini-3.5-flash-lite':
                raise RuntimeError('503 UNAVAILABLE: high demand')
            return SimpleNamespace(function_calls=None, text='Resposta pelo fallback!')

    class FakeClient:
        def __init__(self, api_key: str, **kwargs):
            self.aio = SimpleNamespace(models=FakeModels())

    async def fast_sleep(_sec: float):
        return None

    monkeypatch.setattr(sdr_service_mod.genai, 'Client', FakeClient)
    monkeypatch.setattr(sdr_service_mod.asyncio, 'sleep', fast_sleep)

    svc = AiSdrService()
    decision = await svc._call_gemini(
        api_key='fake-key',
        model='gemini-3.5-flash-lite',
        fallback_model='gemini-3.1-flash-lite',
        system_prompt='Prompt',
        history=[Message(id='m1', lead_id='l1', sender='lead', text='Oi')],
    )
    assert decision.action == 'reply'
    assert decision.model_used == 'gemini-3.1-flash-lite'
    assert called_models == [
        'gemini-3.5-flash-lite',
        'gemini-3.5-flash-lite',
        'gemini-3.1-flash-lite',
    ]


@pytest.mark.asyncio
async def test_brain_test_whatsapp_and_9th_digit_webhook(test_env):
    app = test_env['app']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_start = await client.post(
            '/api/v1/settings/brain/test-whatsapp',
            json={
                'company_name': 'Clínica Teste WhatsApp',
                'niche': 'Clínica Odontológica',
                'city': 'Itabuna',
                'diagnostic': 'so_instagram',
                'persona_prompt': 'Consultor educado e objetivo.',
                'problem_solved': 'Sites focados em agendamento pelo Google.',
                'common_objections': '',
                'handoff_triggers': 'preço, orçamento',
            },
        )
        assert r_start.status_code == 200
        start_data = r_start.json()
        assert start_data['sent'] is True
        assert start_data['phone'] == '5573988323477'
        lead_id = start_data['lead_id']
        evolution_mock.ensure_webhook.assert_awaited()
        evolution_mock.send_text_message.assert_awaited()

        # Inbound reply arrives from WhatsApp WITHOUT the 9th digit (Bahia JID format)
        r_wh = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'wa-9digit-msg-1',
                        'fromMe': False,
                        'remoteJid': '557388323477@s.whatsapp.net',
                    },
                    'message': {'conversation': 'Oi! Recebi sua mensagem no meu celular!'},
                },
            },
        )
        assert r_wh.status_code == 200
        assert r_wh.json()['status'] == 'buffered_for_ai'
        assert r_wh.json()['lead_id'] == lead_id

        # Cleanup test lead
        r_del = await client.delete(f'/api/v1/leads/{lead_id}')
        assert r_del.status_code == 200
        assert r_del.json() == {'deleted': True}


@pytest.mark.asyncio
async def test_lid_remote_jid_alt_and_sync_whatsapp(test_env):
    app = test_env['app']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # Enqueue a clinic lead with 13-digit Bahia phone
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Clinodonto Itabuna',
                        'niche': 'Clínica Odontológica',
                        'city': 'Itabuna',
                        'neighborhood': 'Centro',
                        'phone': '5573982081270',
                        'diagnostic': 'so_instagram',
                    }
                ]
            },
        )
        lead_id = r_q.json()['lead_ids'][0]

        # 1. Inbound message arrives with @lid in remoteJid and 12-digit phone in remoteJidAlt
        r_wh = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'lid-msg-1',
                        'fromMe': False,
                        'remoteJid': '272696113950827@lid',
                        'remoteJidAlt': '557382081270@s.whatsapp.net',
                    },
                    'message': {'conversation': 'Olá! Sou Ana da Clinodonto.'},
                },
            },
        )
        assert r_wh.status_code == 200
        assert r_wh.json()['status'] == 'buffered_for_ai'
        assert r_wh.json()['lead_id'] == lead_id

        # 2. Manual message typed on user's physical phone (fromMe=True) pauses AI & is recorded as 'user'
        r_phone = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'lid-msg-2',
                        'fromMe': True,
                        'remoteJid': '272696113950827@lid',
                        'remoteJidAlt': '557382081270@s.whatsapp.net',
                    },
                    'message': {'conversation': 'Qual o melhor horário para falar?'},
                },
            },
        )
        assert r_phone.status_code == 200
        assert r_phone.json()['status'] == 'stored_manual_from_phone'

        # 3. Sync historical missed messages from Evolution API
        import time

        evolution_mock.fetch_recent_messages.return_value = [
            {
                'key': {
                    'id': 'hist-msg-3',
                    'fromMe': False,
                    'remoteJid': '272696113950827@lid',
                    'remoteJidAlt': '557382081270@s.whatsapp.net',
                },
                'message': {'conversation': 'Pode ligar às 15h!'},
                'messageTimestamp': int(time.time()) + 5,
            }
        ]
        r_sync = await client.post('/api/v1/leads/sync-whatsapp')
        assert r_sync.status_code == 200
        assert r_sync.json() == {'synced_messages': 1, 'updated_leads': 1}

        r_lead = await client.get(f'/api/v1/leads/{lead_id}')
        lead = r_lead.json()
        assert lead['ai_active'] is False
        assert len(lead['messages']) == 3
        assert [m['sender'] for m in lead['messages']] == ['lead', 'user', 'lead']


@pytest.mark.asyncio
async def test_wrong_channel_alert_worker_and_test_chat(test_env):
    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service: RedisService = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    ana_msg = (
        '*Ana:* Olá! No momento, não consigo atender a esse tipo de mensagem por aqui. '
        'Este canal é destinado ao atendimento odontológico da clínica. 😊'
    )

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # 1. Test via /settings/brain/test-chat
        r_sim = await client.post(
            '/api/v1/settings/brain/test-chat',
            json={
                'company_name': 'Clinodonto',
                'niche': 'Clínica Odontológica',
                'city': 'Itabuna',
                'diagnostic': 'so_instagram',
                'persona_prompt': 'Consultor comercial educado.',
                'problem_solved': 'Sites focados em agendamento pelo Google.',
                'common_objections': '',
                'handoff_triggers': 'preço, orçamento',
                'messages': [
                    {'sender': 'ai', 'text': 'Olá, equipe da Clinodonto!'},
                    {'sender': 'lead', 'text': ana_msg},
                ],
            },
        )
        assert r_sim.status_code == 200
        assert r_sim.json()['action'] == 'wrong_channel'

        # 2. Test full Worker flow -> pauses AI + calls send_wrong_channel_alert
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Clinodonto Alerta',
                        'niche': 'Clínica Odontológica',
                        'city': 'Itabuna',
                        'neighborhood': 'Centro',
                        'phone': '5573982081271',
                        'diagnostic': 'so_instagram',
                    }
                ]
            },
        )
        lead_id = r_q.json()['lead_ids'][0]

        await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'ana-wrong-channel-1',
                        'fromMe': False,
                        'remoteJid': '9999999@lid',
                        'remoteJidAlt': '557382081271@s.whatsapp.net',
                    },
                    'message': {'conversation': ana_msg},
                },
            },
        )
        await redis_service.client.set(f'garimpo:debounce:until:{lead_id}', '0')

        processed = await process_ready_debounces(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            ai_service=AiSdrService(),
        )
        assert processed == 1
        evolution_mock.send_wrong_channel_alert.assert_awaited()

        r_lead = await client.get(f'/api/v1/leads/{lead_id}')
        lead = r_lead.json()
        assert lead['ai_active'] is False
        assert lead['stage'] == 'assumir_conversa'
        assert 'Canal Restrito' in (lead['handoff_summary'] or '')


@pytest.mark.asyncio
async def test_worker_requeues_debounce_on_transient_ai_error(test_env):
    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service: RedisService = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    class FlakyAiService(AiSdrService):
        def __init__(self) -> None:
            self.calls = 0

        async def evaluate_conversation(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError('503 UNAVAILABLE: temporary overload')
            return await super().evaluate_conversation(**kwargs)

    flaky_ai = FlakyAiService()

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Barbearia Altíssimo',
                        'niche': 'Barbearia',
                        'city': 'Itabuna',
                        'neighborhood': 'Centro',
                        'phone': '5573991066467',
                        'diagnostic': 'so_instagram',
                    }
                ]
            },
        )
        lead_id = r_q.json()['lead_ids'][0]

        # Generic WhatsApp Business auto-greeting arrives
        r_wh = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'wa-biz-greeting-1',
                        'fromMe': False,
                        'remoteJid': '198805848875026@lid',
                        'remoteJidAlt': '557391066467@s.whatsapp.net',
                    },
                    'message': {
                        'conversation': '\u200eivobarbeiro1812 agradece seu contato. Como podemos ajudar?'
                    },
                },
            },
        )
        assert r_wh.status_code == 200
        assert r_wh.json()['status'] == 'buffered_for_ai'

        # 1st attempt fails transiently -> worker must re-queue instead of dropping the reply
        await redis_service.client.set(f'garimpo:debounce:until:{lead_id}', '0')
        processed_first = await process_ready_debounces(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            ai_service=flaky_ai,
        )
        assert processed_first == 0
        assert flaky_ai.calls == 1

        # Lead must still be pending in debounce set for automatic retry
        pending = await redis_service.client.smembers('garimpo:debounce:pending_leads')
        assert lead_id in pending

        # 2nd attempt succeeds -> replies normally (does NOT trigger wrong_channel)
        await redis_service.client.set(f'garimpo:debounce:until:{lead_id}', '0')
        processed_second = await process_ready_debounces(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            ai_service=flaky_ai,
        )
        assert processed_second == 1
        assert flaky_ai.calls == 2

        r_lead = await client.get(f'/api/v1/leads/{lead_id}')
        lead = r_lead.json()
        assert lead['ai_active'] is True
        assert lead['stage'] == 'em_conversa_ia'
        assert any(m['sender'] == 'ai' for m in lead['messages'])


@pytest.mark.asyncio
async def test_from_me_echo_race_condition_does_not_disable_ai(test_env):
    app = test_env['app']
    redis_service: RedisService = test_env['redis_service']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Barbearia Race Guard',
                        'niche': 'Barbearia',
                        'city': 'Itabuna',
                        'neighborhood': 'Centro',
                        'phone': '5573991112222',
                        'diagnostic': 'so_instagram',
                    }
                ]
            },
        )
        lead_id = r_q.json()['lead_ids'][0]

        outgoing_text = 'Olá! Vi a Barbearia Race Guard em Itabuna.'
        # Worker marks outgoing message in Redis BEFORE sendText (and before DB commit)
        await redis_service.mark_outgoing_message(lead_id, outgoing_text)

        # Evolution fires fromMe webhook BEFORE the DB row exists
        r_wh = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'race-echo-1',
                        'fromMe': True,
                        'remoteJid': '557391112222@s.whatsapp.net',
                    },
                    'message': {'conversation': outgoing_text},
                },
            },
        )
        assert r_wh.status_code == 200
        assert r_wh.json() == {'status': 'ignored', 'reason': 'already_recorded_outgoing'}

        # AI must remain active!
        r_lead = await client.get(f'/api/v1/leads/{lead_id}')
        assert r_lead.json()['ai_active'] is True


def test_classify_free_site_builders_and_mobile_phone():
    for url in (
        'https://clinicasorriso.wixsite.com/inicio',
        'https://odontotop.my.canva.site/',
        'https://sites.google.com/view/oficinaprime',
        'https://estetica.negocio.site',
    ):
        diag, web, ig = classify_website(url)
        assert diag == 'so_instagram'
        assert web == url
        assert ig is None
        assert is_free_site_url(url) is True

    assert is_free_site_url('https://odontopaulista.com.br') is False
    assert is_brazil_mobile_phone('5511988421094') is True
    assert is_brazil_mobile_phone('551133334444') is False


@pytest.mark.asyncio
async def test_prospecting_search_ranks_hottest_leads_first(test_env, monkeypatch):
    app = test_env['app']
    evolution_mock = test_env['evolution_mock']

    # Mark one candidate as having NO WhatsApp to verify scoring penalty
    evolution_mock.check_whatsapp_numbers.side_effect = lambda phones: {
        p: (p != '5511988880004') for p in phones
    }

    async def fake_playwright_search(self, *, city, niche, limit, existing_phones):
        return [
            ProspectingCandidateOut(
                id='c-site',
                company_name='Clínica Já Tem Site',
                niche=niche,
                city=city,
                neighborhood='Centro',
                phone='5511988880001',
                website_url='https://clinica.com.br',
                diagnostic='possui_site',
                rating=4.9,
                reviews_count=200,
            ),
            ProspectingCandidateOut(
                id='c-morno',
                company_name='Consultório Novo',
                niche=niche,
                city=city,
                neighborhood='Vila',
                phone='551133334444',
                diagnostic='sem_site',
                rating=4.4,
                reviews_count=3,
            ),
            ProspectingCandidateOut(
                id='c-quente-free',
                company_name='Clínica Sorriso Wix',
                niche=niche,
                city=city,
                neighborhood='Moema',
                phone='5511988880003',
                website_url='https://sorriso.wixsite.com/site',
                diagnostic='so_instagram',
                is_free_site=True,
                rating=4.8,
                reviews_count=85,
            ),
            ProspectingCandidateOut(
                id='c-no-wa',
                company_name='Clínica Sem WhatsApp',
                niche=niche,
                city=city,
                neighborhood='Lapa',
                phone='5511988880004',
                diagnostic='sem_site',
                rating=4.9,
                reviews_count=120,
            ),
            ProspectingCandidateOut(
                id='c-closed',
                company_name='Clínica Fechada',
                niche=niche,
                city=city,
                neighborhood='Bela Vista',
                phone='5511988880005',
                diagnostic='sem_site',
                rating=4.8,
                reviews_count=90,
                business_status='closed',
            ),
        ]

    monkeypatch.setattr(ProspectingService, '_search_playwright', fake_playwright_search)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url='http://test') as client:
        resp = await client.post(
            '/api/v1/prospecting/search',
            json={'city': 'São Paulo', 'niche': 'Clínica Odontológica', 'limit': 10},
        )
        assert resp.status_code == 200
        results = resp.json()
        # All 5 results are preserved, ranked strictly hottest -> coldest
        assert len(results) == 5
        assert results[0]['id'] == 'c-quente-free'
        assert results[0]['temperature'] == 'quente'
        assert results[0]['lead_score'] >= 90
        assert any('Site gratuito' in r for r in results[0]['score_reasons'])

        assert results[1]['id'] == 'c-morno'
        assert results[1]['temperature'] == 'morno'

        cold_ids = [r['id'] for r in results[2:]]
        assert set(cold_ids) == {'c-site', 'c-no-wa', 'c-closed'}
        assert all(r['temperature'] == 'frio' for r in results[2:])
        assert results[-1]['id'] == 'c-closed'
        scores = [r['lead_score'] for r in results]
        assert scores == sorted(scores, reverse=True)


def test_adaptive_debounce_and_merge_fragmented_turns():
    from app.models.lead import Message

    # Complete single message -> base 16s
    assert compute_adaptive_debounce(
        'Sim, recebemos bastante gente pelo Google Meu Negócio.', burst_count=1, base_seconds=16
    ) == 16
    # Multi-bubble burst -> extended to 22s
    assert compute_adaptive_debounce(
        'Um site institucional creio que não converteria tanto quanto o Google.', burst_count=3, base_seconds=16
    ) == 22
    # Short / mid-thought fragment -> extended to 24s
    assert compute_adaptive_debounce(
        'Sem tempo pra ler', burst_count=6, base_seconds=16
    ) == 24
    assert compute_adaptive_debounce(
        'Mas em relação a conversão...', burst_count=4, base_seconds=16
    ) == 24

    # 7 fragmented lead messages merge into a single coherent turn
    msgs = [
        Message(id='m0', lead_id='l1', sender='ai', text='Olá! Como captam clientes hoje?'),
        Message(id='m1', lead_id='l1', sender='lead', text='Temos gestor de tráfego'),
        Message(id='m2', lead_id='l1', sender='lead', text='Recebemos pelo Google Meu Negócio'),
        Message(id='m3', lead_id='l1', sender='lead', text='Site institucional não converte tanto'),
        Message(id='m4', lead_id='l1', sender='lead', text='Hoje as pessoas andam sem tempo'),
        Message(id='m5', lead_id='l1', sender='lead', text='Sem tempo pra ler'),
        Message(id='m6', lead_id='l1', sender='lead', text='Querem algo rápido'),
    ]
    turns = merge_conversation_turns(msgs)
    assert len(turns) == 2
    assert turns[0][0] == 'assistant'
    assert turns[1][0] == 'lead'
    assert 'Temos gestor de tráfego' in turns[1][1]
    assert 'Querem algo rápido' in turns[1][1]


@pytest.mark.asyncio
async def test_worker_aborts_stale_reply_when_new_fragment_arrives_mid_generation(test_env):
    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service: RedisService = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Clínica Picotada',
                        'niche': 'Clínica Odontológica',
                        'city': 'São Paulo',
                        'neighborhood': 'Centro',
                        'phone': '5511977776666',
                        'diagnostic': 'so_instagram',
                    }
                ]
            },
        )
        lead_id = r_q.json()['lead_ids'][0]

        await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'frag-1',
                        'fromMe': False,
                        'remoteJid': '5511977776666@s.whatsapp.net',
                    },
                    'message': {'conversation': 'Hoje as pessoas andam sem tempo'},
                },
            },
        )
        await redis_service.client.set(f'garimpo:debounce:until:{lead_id}', '0')

        class SlowAiWithMidBurstArrival:
            async def evaluate_conversation(self, **kwargs):
                # Simulate another fragment arriving in Redis while LLM is still generating
                await redis_service.push_debounce_message(
                    lead_id, 'Sem tempo pra ler e querem algo rápido', debounce_seconds=20
                )
                return AiDecision(action='reply', reply_text='Resposta obsoleta que deve ser abortada')

        await process_ready_debounces(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            ai_service=SlowAiWithMidBurstArrival(),  # type: ignore[arg-type]
        )

        # Must NOT have sent the stale reply, and the new fragment must remain pending!
        evolution_mock.send_text_message.assert_not_awaited()
        assert await redis_service.has_pending_debounce(lead_id) is True


@pytest.mark.asyncio
async def test_blacklist_only_hot_and_weak_site_audit(test_env, monkeypatch):
    from app.services import prospecting_service as ps_mod

    app = test_env['app']
    transport = ASGITransport(app=app)

    async def fake_playwright_search(self, *, city, niche, limit, existing_phones):
        return [
            ProspectingCandidateOut(
                id='c-hot',
                company_name='Clínica Sem Site Top',
                niche=niche,
                city=city,
                neighborhood='Moema',
                phone='5511970001111',
                maps_url='https://www.google.com/maps/place/clinica-top',
                diagnostic='sem_site',
                rating=4.9,
                reviews_count=120,
            ),
            ProspectingCandidateOut(
                id='c-weak',
                company_name='Clínica Site Fora do Ar',
                niche=niche,
                city=city,
                neighborhood='Pinheiros',
                phone='5511970002222',
                website_url='https://sitequebrado.com.br',
                maps_url='https://www.google.com/maps/place/clinica-quebrada',
                diagnostic='possui_site',
                rating=4.8,
                reviews_count=95,
            ),
            ProspectingCandidateOut(
                id='c-good-site',
                company_name='Clínica Site Moderno',
                niche=niche,
                city=city,
                neighborhood='Jardins',
                phone='5511970003333',
                website_url='https://sitemoderno.com.br',
                diagnostic='possui_site',
                rating=4.9,
                reviews_count=150,
            ),
            ProspectingCandidateOut(
                id='c-dismiss',
                company_name='Clínica Descartada',
                niche=niche,
                city=city,
                neighborhood='Centro',
                phone='5511970004444',
                diagnostic='sem_site',
                rating=4.8,
                reviews_count=80,
            ),
        ]

    async def fake_audit_health(url: str, timeout: float = 3.5) -> list[str]:
        if 'sitequebrado' in url:
            return ['Site fora do ar']
        return []

    from app.services.prospecting import site_audit as site_audit_mod

    monkeypatch.setattr(ProspectingService, '_search_playwright', fake_playwright_search)
    monkeypatch.setattr(site_audit_mod, 'audit_website_health', fake_audit_health)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # 1. Add c-dismiss to blacklist
        r_bl = await client.post(
            '/api/v1/prospecting/blacklist',
            json={
                'phone': '5511970004444',
                'company_name': 'Clínica Descartada',
                'reason': 'Irrelevante',
            },
        )
        assert r_bl.status_code == 200
        bl_id = r_bl.json()['id']

        r_list = await client.get('/api/v1/prospecting/blacklist')
        assert r_list.status_code == 200
        assert len(r_list.json()) == 1

        # 2. Search with only_hot=True and audit_websites=True
        r_search = await client.post(
            '/api/v1/prospecting/search',
            json={
                'city': 'São Paulo',
                'niche': 'Clínica Odontológica',
                'limit': 5,
                'only_hot': True,
                'audit_websites': True,
            },
        )
        assert r_search.status_code == 200
        results = r_search.json()
        ids = [r['id'] for r in results]
        # Blacklisted c-dismiss and healthy-site c-good-site must be excluded;
        # c-hot and weak-site c-weak must both be promoted as hot leads!
        assert 'c-dismiss' not in ids
        assert 'c-good-site' not in ids
        assert set(ids) == {'c-hot', 'c-weak'}

        weak_item = next(r for r in results if r['id'] == 'c-weak')
        assert weak_item['weak_site'] is True
        assert weak_item['temperature'] == 'quente'
        assert 'Site fora do ar' in weak_item['site_issues']
        assert weak_item['maps_url'] == 'https://www.google.com/maps/place/clinica-quebrada'

        # 3. Restore from blacklist
        r_del = await client.delete(f'/api/v1/prospecting/blacklist/{bl_id}')
        assert r_del.status_code == 200
        assert r_del.json() == {'deleted': True}


@pytest.mark.asyncio
async def test_smart_opening_cleanup_bio_domains_and_away_auto_reply_silence(test_env):
    from app.models.lead import Lead, Message
    from app.services.ai_sdr_service import is_away_or_wait_auto_reply
    from app.services.defaults import DEFAULT_TEMPLATES
    from app.worker.main import (
        choose_first_message,
        clean_city_name,
        clean_company_name,
    )

    # 1. Bio/link domains
    assert classify_website('https://damaziocardosoadv.linkzo.site/')[0] == 'so_instagram'
    assert classify_website('https://contate.me/rezende-pereira')[0] == 'so_instagram'

    # 2. Natural name & city cleanup
    assert clean_city_name('Ilhéus, BA') == 'Ilhéus'
    assert clean_company_name('Habib Advocacia Ilhéus', 'Ilhéus, BA') == 'Habib Advocacia'
    assert clean_company_name('PATURY ADVOGADOS', 'Ilhéus, BA') == 'Patury Advogados'
    assert (
        clean_company_name('Clariana Costa e Advogados Associados - Ilhéus', 'Ilhéus, BA')
        == 'Clariana Costa e Advogados Associados'
    )
    assert clean_company_name('Angélica Ávila | Advogada', 'Ilhéus, BA') == 'Angélica Ávila'

    # 3. Diagnostic-aware & rating-aware opening selection
    lead_sem_site_no_rating = Lead(
        company_name='PATURY ADVOGADOS',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573999990001',
        diagnostic='sem_site',
        rating=None,
    )
    for turn in range(6):
        msg = choose_first_message(lead_sem_site_no_rating, DEFAULT_TEMPLATES, turn)
        assert 'instagram/link externo' not in msg.lower()
        assert 'avaliação muito boa' not in msg.lower()
        assert 'nota excelente' not in msg.lower()
        assert ', BA' not in msg
        assert 'Patury Advogados' in msg

    lead_weak_site = Lead(
        company_name='Humberto Melo Advocacia',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573999990002',
        website_url='http://humbertomeloadvocacia.com.br/',
        diagnostic='possui_site',
        rating=5.0,
    )
    msg_weak = choose_first_message(lead_weak_site, DEFAULT_TEMPLATES, 1)
    assert 'instagram/link externo' not in msg_weak.lower()
    assert 'humbertomeloadvocacia.com.br' in msg_weak

    # 4. Away / waiting-queue auto-reply detection stays silent & keeps AI active
    away_history = [
        Message(id='m1', lead_id='l1', sender='ai', text='Olá! Vi vocês no Google...'),
        Message(
            id='m2',
            lead_id='l1',
            sender='lead',
            text='Agradecemos sua mensagem. Favor aguardar que em breve retornaremos o contato. Horário de atendimento: Segunda à Sexta das 08h às 17h.',
        ),
    ]
    assert is_away_or_wait_auto_reply(away_history) is True

    # Real human objection must NOT be ignored
    human_history = [
        Message(id='m1', lead_id='l1', sender='ai', text='Olá! Vi vocês no Google...'),
        Message(id='m2', lead_id='l1', sender='lead', text='Já temos gestor de tráfego aqui'),
    ]
    assert is_away_or_wait_auto_reply(human_history) is False


@pytest.mark.asyncio
async def test_audit_403_dispatch_retry_reconcile_grammar_and_instant_bot(
    test_env, monkeypatch
):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import httpx

    from app.models.lead import Lead, Message
    from app.services import prospecting_service as ps_mod
    from app.services.ai_sdr_service import is_away_or_wait_auto_reply
    from app.services.defaults import DEFAULT_TEMPLATES
    from app.worker.main import (
        choose_first_message,
        clean_company_name,
        reconcile_queued_leads,
    )

    # 1. Website audit must NOT mark 403 WAF or Timeout as "Site fora do ar"
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers=None):
            if 'waf403' in url:
                return SimpleNamespace(status_code=403, url=url, text='Forbidden')
            if 'slowhost' in url:
                raise httpx.ReadTimeout('slow')
            return SimpleNamespace(status_code=500, url=url, text='Error')

    from app.services.prospecting import site_audit as site_audit_mod

    monkeypatch.setattr(site_audit_mod.httpx, 'AsyncClient', FakeClient)
    assert await ps_mod.audit_website_health('https://waf403.com.br') == []
    assert await ps_mod.audit_website_health('https://slowhost.com.br') == ['Site muito lento']
    assert await ps_mod.audit_website_health('https://broken500.com.br') == ['Site fora do ar']

    # 2. Grammar, solo-role cleanup, and honest possui_site opening
    assert clean_company_name('Marcus Portugal Advogado Trabalhista', 'Ilhéus, BA') == 'Marcus Portugal'
    lead_escritorio = Lead(
        company_name='Escritório de Advogados Paulo Smith',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573999000011',
        diagnostic='sem_site',
        rating=3.0,
    )
    msg_esc = choose_first_message(lead_escritorio, DEFAULT_TEMPLATES, 0)
    assert 'Vi o Escritório de Advogados Paulo Smith' in msg_esc
    assert 'Vi a Escritório' not in msg_esc

    lead_solo = Lead(
        company_name='Angélica Ávila | Advogada',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573999000012',
        diagnostic='sem_site',
        rating=None,
    )
    msg_solo = choose_first_message(lead_solo, DEFAULT_TEMPLATES, 0)
    assert msg_solo.startswith('Olá, Angélica Ávila!')

    lead_site = Lead(
        company_name='João Penna Advocacia',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573999000013',
        website_url='https://joaopennaadvocacia.com.br/',
        diagnostic='possui_site',
        rating=5.0,
    )
    msg_site = choose_first_message(lead_site, DEFAULT_TEMPLATES, 0)
    assert 'não está abrindo bem' not in msg_site
    assert 'travando' not in msg_site
    assert 'joaopennaadvocacia.com.br' in msg_site

    # 3. Instant <=10s WhatsApp Business auto-greeting silenced, delayed human reply NOT silenced
    t0 = datetime.now(timezone.utc)
    instant_bot = [
        Message(id='a1', lead_id='l1', sender='ai', text='Olá! Vi vocês no Google...', created_at=t0),
        Message(
            id='a2',
            lead_id='l1',
            sender='lead',
            text='Angélica Ávila |Advogada agradece seu contato. Como podemos ajudar?',
            created_at=t0 + timedelta(seconds=3),
        ),
    ]
    assert is_away_or_wait_auto_reply(instant_bot) is True

    delayed_human = [
        Message(id='b1', lead_id='l1', sender='ai', text='Olá! Vi vocês no Google...', created_at=t0),
        Message(
            id='b2',
            lead_id='l1',
            sender='lead',
            text='Olá, como posso ajudar?',
            created_at=t0 + timedelta(seconds=45),
        ),
    ]
    assert is_away_or_wait_auto_reply(delayed_human) is False

    # 4. Failed 1st dispatch re-enqueues without faking 'abordado', and reconcile restores orphan na_fila
    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service: RedisService = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    evolution_mock.send_text_message.return_value = False
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_brain = await client.get('/api/v1/settings/brain')
        bp = r_brain.json()
        bp['allowed_start_time'] = '00:00'
        bp['allowed_end_time'] = '23:59'
        await client.put('/api/v1/settings/brain', json=bp)

        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Escritório Retry Teste',
                        'niche': 'Escritório de Advocacia',
                        'city': 'Ilhéus',
                        'neighborhood': 'Centro',
                        'phone': '5573998887766',
                        'diagnostic': 'sem_site',
                    }
                ]
            },
        )
        lead_id = r_q.json()['lead_ids'][0]

        delay = await process_one_dispatch(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
        )
        assert delay == 15
        r_lead = await client.get(f'/api/v1/leads/{lead_id}')
        assert r_lead.json()['stage'] == 'na_fila'
        assert len(r_lead.json()['messages']) == 0
        assert lead_id in await redis_service.queued_lead_ids()

        # Simulate orphan na_fila after Redis flush -> reconcile must restore it
        await redis_service.client.delete('garimpo:dispatch_queue')
        assert await redis_service.queue_size() == 0
        restored = await reconcile_queued_leads(
            session_factory=session_factory, redis_service=redis_service
        )
        assert restored == 1
        assert lead_id in await redis_service.queued_lead_ids()


@pytest.mark.asyncio
async def test_security_auth_masked_keys_webhook_dlq_manual_fail_and_async_job(
    test_env, monkeypatch
):
    from datetime import datetime, timedelta, timezone
    from app.core.config import Settings
    from app.core import security as sec_mod
    from app.api.routes import auth as auth_mod
    from app.models.lead import Message
    from app.worker.main import reconcile_queued_leads

    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # 1. Masked API keys on GET and preserved real key when PUT sends masked value
        r_put = await client.put(
            '/api/v1/settings/connections',
            json={
                'alert_phone': '5573999998888',
                'search_provider': 'google_places',
                'search_api_key': 'AIzaSySecretSearchKey1234',
                'ai_provider': 'gemini',
                'ai_api_key': 'AIzaSySecretGeminiKey9876',
            },
        )
        assert r_put.status_code == 200
        assert '••••' in r_put.json()['ai_api_key']
        assert 'SecretGemini' not in r_put.json()['ai_api_key']

        r_put_masked = await client.put(
            '/api/v1/settings/connections',
            json={
                'alert_phone': '5573999997777',
                'search_provider': 'google_places',
                'search_api_key': r_put.json()['search_api_key'],
                'ai_provider': 'gemini',
                'ai_api_key': r_put.json()['ai_api_key'],
            },
        )
        assert r_put_masked.status_code == 200
        async with session_factory() as db:
            from app.services.defaults import get_or_create_connection_settings

            conn = await get_or_create_connection_settings(db)
            assert conn.ai_api_key == 'AIzaSySecretGeminiKey9876'
            assert conn.search_api_key == 'AIzaSySecretSearchKey1234'

        # 2. Manual message returns 502 if Evolution fails (no fake saved message!)
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Escritório DLQ Teste',
                        'niche': 'Advocacia',
                        'city': 'Ilhéus',
                        'neighborhood': 'Centro',
                        'phone': '5573991112233',
                        'diagnostic': 'sem_site',
                    }
                ]
            },
        )
        lead_id = r_q.json()['lead_ids'][0]

        evolution_mock.send_text_message.return_value = False
        r_manual_fail = await client.post(
            f'/api/v1/leads/{lead_id}/messages', json={'text': 'Olá manual'}
        )
        assert r_manual_fail.status_code == 502
        r_lead_check = await client.get(f'/api/v1/leads/{lead_id}')
        assert len(r_lead_check.json()['messages']) == 0

        # 3. 4 failed dispatch attempts -> DLQ dispatch_error set, reconciler skips it, retry-dispatch restores it
        r_brain = await client.get('/api/v1/settings/brain')
        bp = r_brain.json()
        bp['allowed_start_time'] = '00:00'
        bp['allowed_end_time'] = '23:59'
        await client.put('/api/v1/settings/brain', json=bp)

        for _ in range(4):
            await process_one_dispatch(
                session_factory=session_factory,
                redis_service=redis_service,
                evolution_service=evolution_mock,
            )
        r_dlq = await client.get(f'/api/v1/leads/{lead_id}')
        assert r_dlq.json()['dispatch_error'] is not None
        assert r_dlq.json()['dispatch_attempts'] >= 4

        restored_dlq = await reconcile_queued_leads(
            session_factory=session_factory, redis_service=redis_service
        )
        assert restored_dlq == 0

        r_dash = await client.get('/api/v1/dashboard')
        assert r_dash.status_code == 200
        assert r_dash.json()['errors']['failed_dispatches_count'] == 1
        assert r_dash.json()['errors']['evolution_errors_today'] >= 1

        r_retry = await client.post(f'/api/v1/leads/{lead_id}/retry-dispatch')
        assert r_retry.status_code == 200
        assert r_retry.json()['dispatch_error'] is None
        assert lead_id in await redis_service.queued_lead_ids()

        # 4. Temporal dedup: repeated manual message > 3 minutes later is NOT dropped
        old_dt = datetime.now(timezone.utc) - timedelta(minutes=5)
        async with session_factory() as db:
            db.add(Message(lead_id=lead_id, sender='user', text='Perfeito!', created_at=old_dt))
            await db.commit()
        r_wh_rep = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test',
                'data': {
                    'key': {'id': 'ext-repeat-later', 'fromMe': True, 'remoteJid': '5573991112233@s.whatsapp.net'},
                    'message': {'conversation': 'Perfeito!'},
                },
            },
        )
        assert r_wh_rep.status_code == 200
        assert r_wh_rep.json()['status'] == 'stored_manual_from_phone'

        # 5. Async prospecting job with live progress
        async def fake_search(self, **kwargs):
            return [
                ProspectingCandidateOut(
                    id='job-c1',
                    company_name='Clínica Job Async',
                    niche='Odonto',
                    city='Ilhéus',
                    neighborhood='Centro',
                    phone='5573994445566',
                    diagnostic='sem_site',
                    rating=4.8,
                    reviews_count=40,
                )
            ]

        monkeypatch.setattr(ProspectingService, 'search', fake_search)
        r_job = await client.post(
            '/api/v1/prospecting/jobs',
            json={'city': 'Ilhéus', 'niche': 'Odonto', 'limit': 5},
        )
        assert r_job.status_code == 202
        job_id = r_job.json()['job_id']
        for _ in range(25):
            r_poll = await client.get(f'/api/v1/prospecting/jobs/{job_id}')
            assert r_poll.status_code == 200
            if r_poll.json()['status'] == 'completed':
                break
            await asyncio.sleep(0.05)
        assert r_poll.json()['status'] == 'completed'
        assert r_poll.json()['total_found'] == 1

        # 6. Auth + Webhook secret enforcement when configured
        secured_settings = Settings(
            auth_username='vitor',
            auth_password='super-secret-password',
            auth_secret_key='jwt-signing-secret',
            evolution_webhook_secret='wh-secret-123',
        )
        monkeypatch.setattr(sec_mod, 'get_settings', lambda: secured_settings)
        monkeypatch.setattr(auth_mod, 'get_settings', lambda: secured_settings)

        r_unauth = await client.get('/api/v1/dashboard')
        assert r_unauth.status_code == 401

        r_login = await client.post(
            '/api/v1/auth/login',
            json={'username': 'vitor', 'password': 'super-secret-password'},
        )
        assert r_login.status_code == 200
        token = r_login.json()['access_token']

        r_auth_ok = await client.get(
            '/api/v1/dashboard', headers={'Authorization': f'Bearer {token}'}
        )
        assert r_auth_ok.status_code == 200

        r_wh_bad = await client.post(
            '/api/v1/webhooks/evolution',
            json={'event': 'connection.update', 'instance': 't', 'data': {}},
        )
        assert r_wh_bad.status_code == 401

        r_wh_ok = await client.post(
            '/api/v1/webhooks/evolution',
            headers={'x-webhook-secret': 'wh-secret-123'},
            json={'event': 'connection.update', 'instance': 't', 'data': {}},
        )
        assert r_wh_ok.status_code == 200


@pytest.mark.asyncio
async def test_territory_coverage_and_skip_already_contacted(test_env, monkeypatch):
    app = test_env['app']
    transport = ASGITransport(app=app)

    async def fake_playwright(self, *, city, niche, limit, existing_phones):
        return [
            ProspectingCandidateOut(
                id='dup-phone',
                company_name='Escritório Já Abordado',
                niche=niche,
                city=city,
                neighborhood='Centro',
                phone='5573991002000',
                diagnostic='sem_site',
                rating=4.8,
                reviews_count=50,
            ),
            ProspectingCandidateOut(
                id='dup-name',
                company_name='Advocacia Mesmo Nome',
                niche=niche,
                city=city,
                neighborhood='Pontal',
                phone='5573991009999',  # Different phone, same company name in same city
                diagnostic='sem_site',
                rating=4.7,
                reviews_count=30,
            ),
            ProspectingCandidateOut(
                id='brand-new',
                company_name='Escritório 100% Inédito',
                niche=niche,
                city=city,
                neighborhood='Malhado',
                phone='5573991003000',
                diagnostic='sem_site',
                rating=4.9,
                reviews_count=65,
            ),
        ]

    monkeypatch.setattr(ProspectingService, '_search_playwright', fake_playwright)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # Enqueue 2 existing leads using different casing/accents to test territory normalization
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Escritório Já Abordado',
                        'niche': 'Escritório de Advocacia',
                        'city': 'Ilhéus, BA',
                        'neighborhood': 'Centro',
                        'phone': '5573991002000',
                        'diagnostic': 'sem_site',
                    },
                    {
                        'company_name': 'Advocacia Mesmo Nome',
                        'niche': 'escritorio de advocacia',
                        'city': 'ilheus',
                        'neighborhood': 'Pontal',
                        'phone': '5573991002001',
                        'diagnostic': 'sem_site',
                    },
                ]
            },
        )
        assert r_q.status_code == 200
        lead_id = r_q.json()['lead_ids'][0]
        await client.patch(f'/api/v1/leads/{lead_id}/stage', json={'stage': 'abordado'})

        # Search with skip_already_contacted=True -> only 'brand-new' must return
        r_search = await client.post(
            '/api/v1/prospecting/search',
            json={
                'city': 'Ilhéus, BA',
                'niche': 'Escritório de Advocacia',
                'limit': 5,
                'skip_already_contacted': True,
            },
        )
        assert r_search.status_code == 200
        ids = [c['id'] for c in r_search.json()]
        assert ids == ['brand-new']

        # Coverage endpoint merges 'Ilhéus, BA' and 'ilheus' cleanly into 1 territory
        r_cov = await client.get('/api/v1/prospecting/coverage')
        assert r_cov.status_code == 200
        cov = r_cov.json()
        assert cov['total_territories'] == 1
        assert cov['total_unique_leads'] == 2
        assert cov['total_dispatched'] == 1
        terr = cov['territories'][0]
        assert terr['city_norm'] == 'ilheus'
        assert terr['niche_norm'] == 'escritorio de advocacia'
        assert terr['searches_count'] == 1
        assert terr['exhausted'] is True
        assert terr['status'] == 'saturado'
        assert set(terr['neighborhoods']) == {'Centro', 'Pontal'}


@pytest.mark.asyncio
async def test_latest_batch_fixes_ura_solo_grammar_ig_variations_and_rating_guard():
    from datetime import datetime, timedelta, timezone
    from app.models.lead import BrainSettings, Lead, Message
    from app.services.ai_sdr_service import (
        AiSdrService,
        detect_ivr_commercial_option,
        is_away_or_wait_auto_reply,
    )
    from app.services.defaults import DEFAULT_TEMPLATES
    from app.services.prospecting_service import classify_website, is_free_site_url
    from app.worker.templates import (
        choose_first_message,
        clean_company_name,
        is_personal_professional_name,
    )

    # 1. jurisoft.site classified as free site / so_instagram
    diag, web, _ = classify_website('https://lucas-sena.jurisoft.site/')
    assert diag == 'so_instagram'
    assert is_free_site_url('https://lucas-sena.jurisoft.site/') is True
    assert web == 'https://lucas-sena.jurisoft.site/'

    # 2. Clean leading 'Advogado Dr.' and solo practitioner detection + singular phrasing
    assert clean_company_name('Advogado Dr. João Penna - Especialista em Seguros') == 'Dr. João Penna'
    assert is_personal_professional_name('Julian Andrade | Advocacia Previdenciária') is True
    assert is_personal_professional_name('Caliana Portugal - Advocacia e Consultoria') is True
    assert is_personal_professional_name('Renata Mendonça | Advogada Imobiliarista') is True

    lead_renata = Lead(
        company_name='Renata Mendonça | Advogada Imobiliarista',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573999112465',
        diagnostic='so_instagram',
        rating=5.0,
        reviews_count=2,
    )
    ig_msgs = {choose_first_message(lead_renata, DEFAULT_TEMPLATES, i) for i in range(3)}
    assert len(ig_msgs) == 3  # 3 distinct anti-spam variations
    for m in ig_msgs:
        assert 'vocês' not in m.lower()
        assert 'pessoal da' not in m.lower()

    # 3. Never praise rating when reviews_count < 8 and never claim "abri o site"
    lead_zero_rev = Lead(
        company_name='JRM Advocacia - José Reinaldo Muniz',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573988131346',
        diagnostic='sem_site',
        rating=5.0,
        reviews_count=0,
    )
    msg_zero = choose_first_message(lead_zero_rev, DEFAULT_TEMPLATES, 0)
    assert 'avaliaç' not in msg_zero.lower()
    assert 'nota excelente' not in msg_zero.lower()

    lead_dead_site = Lead(
        company_name='Nascimento e Barreto Advogados',
        niche='Escritório de Advocacia',
        city='Ilhéus, BA',
        phone='5573998660673',
        website_url='http://nascimentoebarreto.com.br/',
        diagnostic='possui_site',
        rating=5.0,
        reviews_count=0,
    )
    for idx in range(2):
        msg_site = choose_first_message(lead_dead_site, DEFAULT_TEMPLATES, idx)
        assert 'abri o site' not in msg_site.lower()
        assert 'dei uma olhada no site' not in msg_site.lower()
        assert 'nascimentoebarreto.com.br' in msg_site

    # 4. Expanded away/queue bot silence (#2 Julian & #19 Portela)
    now = datetime.now(timezone.utc)
    hist_julian = [
        Message(id='a1', lead_id='l1', sender='ai', text='Olá!', created_at=now),
        Message(
            id='u1',
            lead_id='l1',
            sender='lead',
            text='Bem-vindo(a) ao escritório do Dr. Julian Andrade. Em breve, nossa equipe irá atendê-lo(a).',
            created_at=now,
        ),
    ]
    assert is_away_or_wait_auto_reply(hist_julian) is True

    hist_portela = [
        Message(id='a2', lead_id='l2', sender='ai', text='Olá!', created_at=now),
        Message(
            id='u2',
            lead_id='l2',
            sender='lead',
            text='Sua mensagem será avaliada pela nossa equipe. Já conectei você para que possam responder quando disponível.',
            created_at=now,
        ),
    ]
    assert is_away_or_wait_auto_reply(hist_portela) is True

    # 5. Numbered IVR URA menu -> deterministic reply with ONLY the digit ("5")
    hist_ura = [
        Message(id='a3', lead_id='l3', sender='ai', text='Olá!', created_at=now),
        Message(
            id='u3',
            lead_id='l3',
            sender='lead',
            text=(
                'Por favor, digite o número da opção desejada:\n'
                '1 - Sou cliente novo\n'
                '2 - Já sou cliente\n'
                '3 - Agendar consulta\n'
                '4 - Proposta de acordo\n'
                '5 - Quero apresentar meu serviço'
            ),
            created_at=now,
        ),
    ]
    assert detect_ivr_commercial_option(hist_ura) == '5'
    svc = AiSdrService()
    brain = BrainSettings(
        persona_prompt='SDR',
        problem_solved='Sites',
        common_objections='Obj',
        handoff_triggers='preço, reunião',
        templates=[],
    )
    decision = await svc.evaluate_conversation(
        lead=lead_dead_site, history=hist_ura, brain=brain, provider='gemini', api_key=''
    )
    assert decision.action == 'reply'
    assert decision.reply_text == '5'
    assert decision.provider_used == 'ivr_router'


@pytest.mark.asyncio
async def test_followup_next_day_cadence_bot_silence_worker_and_dismiss(test_env):
    from datetime import datetime, timedelta, timezone
    from app.models.lead import Lead, Message
    from app.worker.main import process_one_followup

    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(hours=18)
    # Guarantee yesterday is on the previous calendar day in America/Sao_Paulo
    if yesterday.astimezone(timezone(timedelta(hours=-3))).date() == now.astimezone(
        timezone(timedelta(hours=-3))
    ).date():
        yesterday = now - timedelta(hours=25)

    async with session_factory() as db:
        lead_no_reply = Lead(
            company_name='Escritório Sem Resposta Ontem',
            niche='Advocacia',
            city='Ilhéus, BA',
            phone='5573992001001',
            diagnostic='sem_site',
            stage='abordado',
            ai_active=True,
            last_message_at=yesterday,
        )
        lead_bot_only = Lead(
            company_name='Escritório Só Bot Ontem',
            niche='Advocacia',
            city='Ilhéus, BA',
            phone='5573992001002',
            diagnostic='sem_site',
            stage='em_conversa_ia',
            ai_active=True,
            last_message_at=yesterday + timedelta(seconds=3),
        )
        lead_today = Lead(
            company_name='Escritório Abordado Hoje',
            niche='Advocacia',
            city='Ilhéus, BA',
            phone='5573992001003',
            diagnostic='sem_site',
            stage='abordado',
            ai_active=True,
            last_message_at=now,
        )
        db.add_all([lead_no_reply, lead_bot_only, lead_today])
        await db.flush()
        db.add_all(
            [
                Message(
                    lead_id=lead_no_reply.id,
                    sender='ai',
                    text='Olá! Vi o escritório no Google.',
                    created_at=yesterday,
                ),
                Message(
                    lead_id=lead_bot_only.id,
                    sender='ai',
                    text='Olá! Vi o escritório no Google.',
                    created_at=yesterday,
                ),
                Message(
                    lead_id=lead_bot_only.id,
                    sender='lead',
                    text='Agradecemos o seu contato. Em breve, nossa equipe irá atendê-lo(a).',
                    created_at=yesterday + timedelta(seconds=3),
                ),
                Message(
                    lead_id=lead_today.id,
                    sender='ai',
                    text='Olá! Abordagem de hoje.',
                    created_at=now,
                ),
            ]
        )
        await db.commit()
        id_no_reply = lead_no_reply.id
        id_bot_only = lead_bot_only.id
        id_today = lead_today.id

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # 1. Overview detects next-day ready leads (both pure silent and bot-only) while keeping today's waiting
        r_ov = await client.get('/api/v1/followups')
        assert r_ov.status_code == 200
        ov = r_ov.json()
        assert ov['ready_count'] == 2
        assert ov['waiting_count'] == 1
        by_id = {c['lead_id']: c for c in ov['candidates']}
        assert by_id[id_no_reply]['status'] == 'ready'
        assert by_id[id_no_reply]['silence_reason'] == 'sem_resposta'
        assert by_id[id_bot_only]['status'] == 'ready'
        assert by_id[id_bot_only]['silence_reason'] == 'so_bot'
        assert by_id[id_today]['status'] == 'waiting'

        # 2. Enable automatic follow-up + open business hours 24h for deterministic test
        r_brain = await client.get('/api/v1/settings/brain')
        bp = r_brain.json()
        bp['allowed_start_time'] = '00:00'
        bp['allowed_end_time'] = '23:59'
        await client.put('/api/v1/settings/brain', json=bp)

        r_set = await client.put(
            '/api/v1/followups/settings',
            json={
                'followup_enabled': True,
                'followup_next_day': True,
                'followup_delay_hours': 24,
                'max_followups': 2,
                'followup_auto_no_interest': False,
                'followup_templates': ov['settings']['followup_templates'],
            },
        )
        assert r_set.status_code == 200
        assert r_set.json()['followup_enabled'] is True

        # 3. Worker sends 1 automatic next-day follow-up
        delay = await process_one_followup(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            now=now,
        )
        assert delay > 0
        r_l1 = await client.get(f'/api/v1/leads/{id_no_reply}')
        assert r_l1.json()['followup_count'] == 1
        assert len(r_l1.json()['messages']) == 2

        # 4. Manual send-now for bot-only lead
        r_now = await client.post(f'/api/v1/followups/{id_bot_only}/send-now')
        assert r_now.status_code == 200
        assert r_now.json()['followup_count'] == 1

        # 5. Dismiss lead -> moves to sem_interesse, disables AI, leaves follow-up pipeline
        r_dis = await client.post(f'/api/v1/followups/{id_no_reply}/dismiss')
        assert r_dis.status_code == 200
        r_l1_after = await client.get(f'/api/v1/leads/{id_no_reply}')
        assert r_l1_after.json()['stage'] == 'sem_interesse'
        assert r_l1_after.json()['ai_active'] is False

        r_ov_after = await client.get('/api/v1/followups')
        ids_after = {c['lead_id'] for c in r_ov_after.json()['candidates']}
        assert id_no_reply not in ids_after


@pytest.mark.asyncio
async def test_antiban_v2_shields_and_batch_dlq_recovery(test_env, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.models.lead import BrainSettings, Lead, Message
    from app.services.followup_service import is_followup_due
    from app.services.sdr import detect_polite_rejection, is_bot_loop_or_deadend_ivr
    from app.worker.main import (
        BATCH_COOLDOWN_EVERY_N_SENDS,
        BATCH_COOLDOWN_MIN_SECONDS,
        _compute_next_send_delay,
    )

    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service: RedisService = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)
    now = datetime.now(timezone.utc)

    # 1. Exact Médico Center dead-end 2-option IVR + bot error loop -> silence + AI paused
    lead_ivr = Lead(
        id='lead-ivr-1',
        company_name='Médico Center',
        niche='Clínica Médica',
        city='Ilhéus',
        phone='5573999110001',
        diagnostic='sem_site',
    )
    hist_ivr = [
        Message(id='m1', lead_id='lead-ivr-1', sender='ai', text='Olá! Vi vocês no Google.', created_at=now),
        Message(
            id='m2',
            lead_id='lead-ivr-1',
            sender='lead',
            text='Olá! Escolha uma opção:\n1 - Clínica\n2 - Laboratório',
            created_at=now + timedelta(seconds=2),
        ),
    ]
    assert is_bot_loop_or_deadend_ivr(hist_ivr) is True

    hist_bot_err = [
        Message(id='e1', lead_id='lead-ivr-1', sender='ai', text='Olá!', created_at=now),
        Message(
            id='e2',
            lead_id='lead-ivr-1',
            sender='lead',
            text='Desculpe, não entendi sua resposta. Digite apenas o número da opção.',
            created_at=now + timedelta(seconds=5),
        ),
    ]
    assert is_bot_loop_or_deadend_ivr(hist_bot_err) is True

    svc = AiSdrService()
    brain = BrainSettings(
        persona_prompt='SDR',
        problem_solved='Sites',
        common_objections='',
        handoff_triggers='preço, reunião',
        templates=[],
        min_interval_sec=60,
        max_interval_sec=240,
    )
    dec_ivr = await svc.evaluate_conversation(
        lead=lead_ivr, history=hist_ivr, brain=brain, provider='gemini', api_key=''
    )
    assert dec_ivr.action == 'ignore'
    assert dec_ivr.reason == 'bot_loop_or_deadend_ivr'

    # 2. Polite rejection (Odontoface / Clínica AMA) -> close_polite with 1 short goodbye
    hist_reject = [
        Message(id='r1', lead_id='lead-rej', sender='ai', text='Olá! Tudo bem?', created_at=now),
        Message(
            id='r2',
            lead_id='lead-rej',
            sender='lead',
            text='Olá, no momento já temos uma empresa responsável pelo marketing, agradeço o contato.',
            created_at=now + timedelta(seconds=30),
        ),
    ]
    is_rej, goodbye_txt, rej_reason = detect_polite_rejection(hist_reject, seed=1)
    assert is_rej is True
    assert rej_reason == 'polite_rejection'
    assert goodbye_txt is not None and len(goodbye_txt) < 140

    # 3. Hard opt-out -> silent close_polite (reply_text=None)
    hist_optout = [
        Message(id='o1', lead_id='lead-opt', sender='ai', text='Olá!', created_at=now),
        Message(
            id='o2',
            lead_id='lead-opt',
            sender='lead',
            text='Por favor, não mande mais mensagem e remova meu número.',
            created_at=now + timedelta(seconds=20),
        ),
    ]
    is_opt, opt_txt, opt_reason = detect_polite_rejection(hist_optout, seed=2)
    assert (is_opt, opt_txt, opt_reason) == (True, None, 'hard_optout')

    # 4. 7-day max age guard blocks auto follow-up on 20-day-old stale lead
    stale_lead = Lead(
        id='lead-stale',
        company_name='Clínica Antiga',
        niche='Odonto',
        city='Ilhéus',
        phone='5573999110002',
        diagnostic='sem_site',
        followup_count=0,
    )
    assert (
        is_followup_due(
            lead=stale_lead,
            last_outbound_dt=now - timedelta(days=20),
            brain=brain,
            now=now,
            enforce_max_age=True,
        )
        is False
    )

    # 5. Batch cooldown triggers 12-18 min pause after BATCH_COOLDOWN_EVERY_N_SENDS sends
    for _ in range(BATCH_COOLDOWN_EVERY_N_SENDS - 1):
        d = await _compute_next_send_delay(redis_service, brain)
        assert d <= max(brain.min_interval_sec, brain.max_interval_sec)
    cooldown_delay = await _compute_next_send_delay(redis_service, brain)
    assert cooldown_delay >= BATCH_COOLDOWN_MIN_SECONDS

    # 6. Full API + Worker checks: verify_whatsapp=False, close_polite in worker, Circuit Breaker, Batch DLQ Recovery
    async def fake_playwright_search(self, *, city, niche, limit, existing_phones):
        return self._fallback_candidates(
            city=city, niche=niche, limit=limit, existing_phones=existing_phones
        )

    monkeypatch.setattr(ProspectingService, '_search_playwright', fake_playwright_search)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # 6a. verify_whatsapp=False skips bulk check_whatsapp_numbers during prospecting
        evolution_mock.check_whatsapp_numbers.reset_mock()
        r_search = await client.post(
            '/api/v1/prospecting/search',
            json={
                'city': 'Ilhéus',
                'niche': 'Clínica Odontológica',
                'limit': 5,
                'verify_whatsapp': False,
            },
        )
        assert r_search.status_code == 200
        assert len(r_search.json()) > 0
        evolution_mock.check_whatsapp_numbers.assert_not_awaited()

        # Verify persisted prospecting runs endpoint returns the search run
        r_runs = await client.get('/api/v1/prospecting/runs')
        assert r_runs.status_code == 200
        runs_data = r_runs.json()
        assert len(runs_data) >= 1
        assert runs_data[0]['city'] == 'Ilhéus'
        assert runs_data[0]['niche'] == 'Clínica Odontológica'

        # Open 24h business window for deterministic worker tests
        r_brain = await client.get('/api/v1/settings/brain')
        bp = r_brain.json()
        bp['allowed_start_time'] = '00:00'
        bp['allowed_end_time'] = '23:59'
        await client.put('/api/v1/settings/brain', json=bp)

        # 6b. Worker executes close_polite -> sends 1 goodbye, sets sem_interesse + ai_active=False
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Clínica Recusa Educada',
                        'niche': 'Odontologia',
                        'city': 'Ilhéus',
                        'neighborhood': 'Centro',
                        'phone': '5573999220011',
                        'diagnostic': 'sem_site',
                    },
                    {
                        'company_name': 'Clínica Circuito Quebrado',
                        'niche': 'Odontologia',
                        'city': 'Ilhéus',
                        'neighborhood': 'Centro',
                        'phone': '5573999220012',
                        'diagnostic': 'sem_site',
                    },
                ]
            },
        )
        lead_rej_id, lead_cb_id = r_q.json()['lead_ids']

        # Seed initial outbound AI message so lead_rej_id is an active approached conversation
        async with session_factory() as db:
            db.add(
                Message(
                    lead_id=lead_rej_id,
                    sender='ai',
                    text='Olá! Vi a clínica de vocês no Google e notei que estão sem site oficial.',
                    created_at=now - timedelta(minutes=2),
                )
            )
            await db.commit()

        await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'rej-msg-1',
                        'fromMe': False,
                        'remoteJid': '5573999220011@s.whatsapp.net',
                    },
                    'message': {
                        'conversation': 'Obrigado, mas já temos equipe responsável pelo site.'
                    },
                },
            },
        )
        await redis_service.client.set(f'garimpo:debounce:until:{lead_rej_id}', '0')
        processed = await process_ready_debounces(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            ai_service=AiSdrService(),
        )
        assert processed == 1
        r_rej = await client.get(f'/api/v1/leads/{lead_rej_id}')
        assert r_rej.json()['stage'] == 'sem_interesse'
        assert r_rej.json()['ai_active'] is False

        # 6c. Global spacing blocks immediate dispatch right after AI reply
        gap_delay = await process_one_dispatch(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
        )
        assert gap_delay > 0
        # 6d. Circuit Breaker pauses Worker immediately when WhatsApp disconnects, WITHOUT polluting DLQ
        await redis_service.invalidate_wa_status_cache()
        evolution_mock.get_connection_state.return_value = WhatsAppStatusOut(
            connected=False, state='close', instance_name='test_instance'
        )
        cb_delay = await process_one_dispatch(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            min_global_gap_sec=0,
        )
        assert cb_delay == 30
        assert await redis_service.is_worker_running() is False
        r_cb = await client.get(f'/api/v1/leads/{lead_cb_id}')
        assert r_cb.json()['dispatch_error'] is None
        assert r_cb.json()['stage'] == 'na_fila'

        # 6e. Batch DLQ Recovery endpoint restores all failed leads back to na_fila
        async with session_factory() as db:
            from sqlalchemy import select as sa_select

            res = await db.execute(sa_select(Lead).where(Lead.id == lead_cb_id))
            l_fail = res.scalar_one()
            l_fail.dispatch_error = 'Falha simulada Evolution API'
            l_fail.dispatch_attempts = 4
            await db.commit()

        r_rec = await client.post('/api/v1/leads/retry-all-dlq')
        assert r_rec.status_code == 200
        assert r_rec.json()['recovered_count'] == 1
        assert lead_cb_id in r_rec.json()['lead_ids']

        r_cb_after = await client.get(f'/api/v1/leads/{lead_cb_id}')
        assert r_cb_after.json()['dispatch_error'] is None
        assert r_cb_after.json()['dispatch_attempts'] == 0
        assert r_cb_after.json()['stage'] == 'na_fila'
        assert lead_cb_id in await redis_service.queued_lead_ids()

        # 6f. Independent Dispatch vs Follow-up worker toggles
        assert await redis_service.is_worker_running() is False
        assert await redis_service.is_followup_worker_running() is False

        r_fu_on = await client.post('/api/v1/worker/followup/toggle')
        assert r_fu_on.status_code == 200
        assert r_fu_on.json() == {'followup_running': True}

        r_dash = await client.get('/api/v1/dashboard')
        assert r_dash.status_code == 200
        w = r_dash.json()['worker']
        assert w['running'] is False
        assert w['followup_running'] is True

        r_fu_off = await client.post('/api/v1/worker/followup/toggle')
        assert r_fu_off.status_code == 200
        assert r_fu_off.json() == {'followup_running': False}

        # 6g. Cancel an in-flight async prospecting job cleanly
        async def slow_playwright_search(self, *, city, niche, limit, existing_phones):
            await asyncio.sleep(5)
            return []

        monkeypatch.setattr(ProspectingService, '_search_playwright', slow_playwright_search)
        r_job = await client.post(
            '/api/v1/prospecting/jobs',
            json={'city': 'Ilhéus', 'niche': 'Clínica', 'limit': 5, 'verify_whatsapp': False},
        )
        assert r_job.status_code == 202
        job_id = r_job.json()['job_id']

        r_cancel = await client.post(f'/api/v1/prospecting/jobs/{job_id}/cancel')
        assert r_cancel.status_code == 200
        assert r_cancel.json()['status'] == 'cancelled'

        r_job_status = await client.get(f'/api/v1/prospecting/jobs/{job_id}')
        assert r_job_status.status_code == 200
        assert r_job_status.json()['status'] == 'cancelled'


@pytest.mark.asyncio
async def test_rag_knowledge_base_crud_retrieval_niche_isolation_and_brain_simulator(
    test_env,
):
    from datetime import datetime, timedelta, timezone
    from app.models.lead import BrainSettings, Lead, Message
    from app.services.rag_service import retrieve_relevant_chunks
    from app.services.sdr.prompts import build_system_prompt

    app = test_env['app']
    session_factory = test_env['session_factory']
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # 1. Seed starter knowledge cards (idempotent on second call)
        r_seed = await client.post('/api/v1/knowledge/seed-defaults')
        assert r_seed.status_code == 200
        assert r_seed.json()['created_count'] == 12
        assert r_seed.json()['skipped_count'] == 0

        r_seed_again = await client.post('/api/v1/knowledge/seed-defaults')
        assert r_seed_again.status_code == 200
        assert r_seed_again.json()['created_count'] == 0
        assert r_seed_again.json()['skipped_count'] == 12

        r_list = await client.get('/api/v1/knowledge')
        assert r_list.status_code == 200
        assert len(r_list.json()) == 12

        r_oferta1 = await client.post(
            '/api/v1/knowledge/search',
            json={
                'query': 'agendamento online lembrete automatico whatsapp faltas implantacao mensalidade',
                'niche': 'Clínica de Estética',
                'top_k': 3,
            },
        )
        assert r_oferta1.status_code == 200
        assert any('Oferta 1' in h['title'] for h in r_oferta1.json())

        r_who = await client.post(
            '/api/v1/knowledge/search',
            json={
                'query': 'o que vocês fazem desenvolvimento de software sistemas sites ia automacoes',
                'niche': 'Clínica Odontológica',
                'top_k': 3,
            },
        )
        assert r_who.status_code == 200
        who_hits = r_who.json()
        assert len(who_hits) >= 1
        assert any('Virtus Solutions' in h['title'] for h in who_hits)

        # 2. Niche isolation & hybrid retrieval ranking
        r_odonto = await client.post(
            '/api/v1/knowledge/search',
            json={
                'query': 'paciente pesquisa implante e lente no google e cai no whatsapp',
                'niche': 'Clínica Odontológica',
                'top_k': 3,
            },
        )
        assert r_odonto.status_code == 200
        odonto_hits = r_odonto.json()
        assert len(odonto_hits) >= 1
        assert 'Odontológicas' in odonto_hits[0]['title']
        assert all('OAB' not in h['title'] for h in odonto_hits)

        r_adv = await client.post(
            '/api/v1/knowledge/search',
            json={
                'query': 'provimento oab sobriedade escritorios juridicos',
                'niche': 'Advocacia',
                'top_k': 3,
            },
        )
        assert r_adv.status_code == 200
        adv_hits = r_adv.json()
        assert len(adv_hits) >= 1
        assert 'Advocacia' in adv_hits[0]['title']

        # 3. Create custom doc, verify retrieval, toggle OFF -> excluded from retrieval, then delete
        r_create = await client.post(
            '/api/v1/knowledge',
            json={
                'title': 'Case Oficina Mecânica Express',
                'category': 'case',
                'niche_tag': 'Oficina Mecânica',
                'content': (
                    'Oficinas mecânicas perdem clientes de revisão automotiva e troca de óleo '
                    'quando não têm página rápida no Google com botão direto de orçamento.'
                ),
            },
        )
        assert r_create.status_code == 201
        custom_id = r_create.json()['id']
        assert r_create.json()['chunk_count'] == 1

        r_mech = await client.post(
            '/api/v1/knowledge/search',
            json={'query': 'revisao automotiva troca de oleo', 'niche': 'Oficina Mecânica'},
        )
        assert any(h['document_id'] == custom_id for h in r_mech.json())

        r_tog = await client.patch(f'/api/v1/knowledge/{custom_id}/toggle')
        assert r_tog.status_code == 200
        assert r_tog.json()['enabled'] is False

        r_mech_off = await client.post(
            '/api/v1/knowledge/search',
            json={'query': 'revisao automotiva troca de oleo', 'niche': 'Oficina Mecânica'},
        )
        assert all(h['document_id'] != custom_id for h in r_mech_off.json())

        r_del = await client.delete(f'/api/v1/knowledge/{custom_id}')
        assert r_del.status_code == 200
        assert r_del.json() == {'deleted': True}

        # 4. System prompt injects retrieved RAG context & Brain test-chat returns rag_sources
        async with session_factory() as db:
            chunks = await retrieve_relevant_chunks(
                db,
                query='já temos instagram e google meu negocio, site nao converte',
                niche='Clínica Odontológica',
            )
            assert len(chunks) >= 1
            prompt = build_system_prompt(
                Lead(
                    id='l-rag',
                    company_name='Sorriso Vivo',
                    niche='Clínica Odontológica',
                    city='Ilhéus',
                    neighborhood='Centro',
                    phone='5573999000001',
                    diagnostic='so_instagram',
                ),
                BrainSettings(
                    persona_prompt='SDR consultivo',
                    problem_solved='Sites de alta conversão',
                    common_objections='',
                    handoff_triggers='preço, reunião',
                    templates=[],
                ),
                retrieved_chunks=chunks,
            )
            assert 'BASE DE CONHECIMENTO RECUPERADA (RAG' in prompt

        r_sim = await client.post(
            '/api/v1/settings/brain/test-chat',
            json={
                'company_name': 'Sorriso Vivo',
                'niche': 'Clínica Odontológica',
                'city': 'Ilhéus',
                'diagnostic': 'so_instagram',
                'persona_prompt': 'Consultor comercial educado.',
                'problem_solved': 'Sites focados em agendamento pelo Google.',
                'common_objections': '',
                'handoff_triggers': 'preço, orçamento',
                'messages': [
                    {'sender': 'ai', 'text': 'Olá! Vi vocês no Google.'},
                    {
                        'sender': 'lead',
                        'text': 'Já recebemos pacientes pelo Google Meu Negócio e Instagram, site não converte.',
                    },
                ],
            },
        )
        assert r_sim.status_code == 200
        assert len(r_sim.json()['rag_sources']) >= 1

        # 5. Promote winning lead conversation into RAG (anonymizing phone numbers)
        r_q = await client.post(
            '/api/v1/prospecting/queue',
            json={
                'candidates': [
                    {
                        'company_name': 'Clínica Vencedora',
                        'niche': 'Clínica Odontológica',
                        'city': 'Ilhéus',
                        'neighborhood': 'Centro',
                        'phone': '5573999554433',
                        'diagnostic': 'sem_site',
                    }
                ]
            },
        )
        win_lead_id = r_q.json()['lead_ids'][0]
        now = datetime.now(timezone.utc)
        async with session_factory() as db:
            db.add_all(
                [
                    Message(
                        lead_id=win_lead_id,
                        sender='lead',
                        text='Gostei! Me liga no 73 99955-4433 para vermos a prévia.',
                        created_at=now,
                    ),
                    Message(
                        lead_id=win_lead_id,
                        sender='user',
                        text='Perfeito, vou montar a prévia sem compromisso e te chamo.',
                        created_at=now,
                    ),
                ]
            )
            await db.commit()

        r_prom = await client.post(f'/api/v1/knowledge/from-lead/{win_lead_id}')
        assert r_prom.status_code == 200
        promoted = r_prom.json()
        assert promoted['category'] == 'conversa_vencedora'
        assert promoted['source_lead_id'] == win_lead_id
        assert '99955-4433' not in promoted['content']
        assert '[telefone]' in promoted['content']

        # 6. Regression guards for lunch away auto-replies, emoji IVR (1️⃣-6️⃣), and SEO/Dra. name cleanup
        from app.services.sdr.guards import (
            detect_ivr_commercial_option,
            is_away_or_wait_auto_reply,
        )
        from app.worker.templates import (
            choose_first_message,
            clean_company_name,
            is_personal_professional_name,
        )

        # 6d. Clinic brands like "Oral Clin" / "Norteclin Ilhéus" must NOT be flagged as solo humans
        assert is_personal_professional_name('Oral Clin', 'Ilhéus, BA') is False
        assert is_personal_professional_name('Norteclin Ilhéus', 'Ilhéus, BA') is False
        assert (
            is_personal_professional_name('Dra. Nilla Cavalcanti', 'Ilhéus, BA')
            is True
        )

        lead_oral_clin = Lead(
            id='oc-1',
            company_name='Oral Clin',
            niche='Clínica Odontológica',
            city='Ilhéus, BA',
            phone='5573981846587',
            diagnostic='so_instagram',
        )
        msg_oc = choose_first_message(lead_oral_clin, [], 4)
        assert 'seu cadastro' not in msg_oc
        assert 'encontrei a oral clin' in msg_oc.lower()
        assert 'olá, oral clin!' not in msg_oc.lower()

        # 6a. OralFace & Werner lunch away auto-replies are silenced
        oralface_hist = [
            Message(id='of1', lead_id='l-of', sender='ai', text='Olá! Vi a OralFace...', created_at=now),
            Message(
                id='of2',
                lead_id='l-of',
                sender='lead',
                text='No momento não estamos disponível, nossos horários de atendimento são: 8h às 12h e 14h às 18h.',
                created_at=now,
            ),
        ]
        assert is_away_or_wait_auto_reply(oralface_hist) is True

        werner_hist = [
            Message(id='w1', lead_id='l-w', sender='ai', text='Olá! Vi a Werner...', created_at=now),
            Message(
                id='w2',
                lead_id='l-w',
                sender='lead',
                text='Werner Odontologia agradece seu contato. Não estamos disponíveis no momento. Deixe sua mensagem que assim que possível entraremos em contato.',
                created_at=now,
            ),
        ]
        assert is_away_or_wait_auto_reply(werner_hist) is True

        # 6b. Emoji IVR menu (Dra. Claudia Gregori 1️⃣..6️⃣ Outros assuntos) returns '6'
        emoji_ivr_hist = [
            Message(id='iv1', lead_id='l-iv', sender='ai', text='Olá, Dra. Claudia!', created_at=now),
            Message(
                id='iv2',
                lead_id='l-iv',
                sender='lead',
                text=(
                    'Escolha uma das opções abaixo:\n'
                    '1️⃣ Agendamento de consulta inicial\n'
                    '2️⃣ Avaliação\n'
                    '6️⃣ Outros assuntos'
                ),
                created_at=now,
            ),
        ]
        assert detect_ivr_commercial_option(emoji_ivr_hist) == '6'

        # 6c. SEO prefix + glued Dra. name cleanup + lowercase natural niche
        assert (
            clean_company_name('Dentista Ilhéus- Bio Clean Clínica Odontológica', 'Ilhéus, BA')
            == 'Bio Clean Clínica Odontológica'
        )
        assert (
            clean_company_name(
                'Dra.Caroline Nassri | Consultório Odontológico Endodontia', 'Ilhéus, BA'
            )
            == 'Dra. Caroline Nassri'
        )
        lead_bio = Lead(
            id='bio-1',
            company_name='Dentista Ilhéus- Bio Clean Clínica Odontológica',
            niche='Clínica Odontológica',
            city='Ilhéus, BA',
            phone='5573991106752',
            diagnostic='so_instagram',
        )
        msg_bio = choose_first_message(lead_bio, [], 1)
        assert 'Dentista Ilhéus' not in msg_bio
        assert 'Bio Clean Clínica Odontológica' in msg_bio
        assert 'Clínica Odontológica em Ilhéus' not in msg_bio

        # 7. Anti-thought-leak sanitizer, new clinic auto-replies, repeated IVR loop, & webhook messageTimestamp
        from app.services.sdr.guards import is_bot_loop_or_deadend_ivr, sanitize_ai_reply

        leaked = (
            '*(Esta é uma mensagem automática de recepção do WhatsApp Business. '
            'Vou reenviar a pergunta de forma leve.)*\n\n'
            'Oi, Dra. Isabela! Tudo bem?'
        )
        assert sanitize_ai_reply(leaked) == 'Oi, Dra. Isabela! Tudo bem?'

        isabela_hist = [
            Message(id='is1', lead_id='l-is', sender='ai', text='Oi, Dra Isabela!', created_at=now),
            Message(
                id='is2',
                lead_id='l-is',
                sender='lead',
                text='Recebemos sua mensagem e, em breve, nossa equipe dará continuidade ao seu atendimento.',
                created_at=now + timedelta(minutes=120),
            ),
        ]
        assert is_away_or_wait_auto_reply(isabela_hist) is True

        odontosul_hist = [
            Message(id='os1', lead_id='l-os', sender='ai', text='Oi, Odontosul!', created_at=now),
            Message(
                id='os2',
                lead_id='l-os',
                sender='lead',
                text='Para agilizar seu atendimento, envie seu nome e o serviço desejado. Em breve responderemos.',
                created_at=now + timedelta(minutes=90),
            ),
        ]
        assert is_away_or_wait_auto_reply(odontosul_hist) is True

        # Repeated IVR menu after AI already answered '3' -> stop sending '3' and pause AI
        repeated_ivr = [
            Message(id='ru1', lead_id='l-ru', sender='ai', text='Olá!', created_at=now),
            Message(
                id='ru2',
                lead_id='l-ru',
                sender='lead',
                text='1️⃣ Agendar consulta\n2️⃣ Remarcar consulta\n3️⃣ Outro assunto',
                created_at=now + timedelta(seconds=3),
            ),
            Message(id='ru3', lead_id='l-ru', sender='ai', text='3', created_at=now + timedelta(seconds=10)),
            Message(
                id='ru4',
                lead_id='l-ru',
                sender='lead',
                text='1️⃣ Agendar consulta\n2️⃣ Remarcar consulta\n3️⃣ Outro assunto',
                created_at=now + timedelta(seconds=15),
            ),
        ]
        assert detect_ivr_commercial_option(repeated_ivr) is None
        assert is_bot_loop_or_deadend_ivr(repeated_ivr) is True

        # Webhook preserves messageTimestamp when within 24h so delayed webhooks still trigger <=10s auto-greeting guard
        ts_recent = int((now - timedelta(seconds=30)).timestamp())
        r_wh_ts = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'instance': 'test_instance',
                'data': {
                    'key': {
                        'id': 'ts-check-1',
                        'fromMe': False,
                        'remoteJid': '5573999554433@s.whatsapp.net',
                    },
                    'message': {'conversation': 'Mensagem com timestamp real'},
                    'messageTimestamp': ts_recent,
                },
            },
        )
        assert r_wh_ts.status_code == 200


@pytest.mark.asyncio
async def test_gemini_failover_to_groq_and_direct_groq_provider(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from app.core.config import get_settings
    from app.models.lead import BrainSettings, Lead, Message
    from app.services.rag_service import embed_texts
    from app.services.sdr import service as sdr_service_mod

    gemini_calls: list[str] = []
    groq_calls: list[dict] = []

    class AlwaysQuotaGeminiModels:
        async def generate_content(self, *, model, contents, config):
            gemini_calls.append(model)
            raise RuntimeError('429 RESOURCE_EXHAUSTED: quota exceeded')

    class FakeGeminiClient:
        def __init__(self, api_key: str, **kwargs):
            self.aio = SimpleNamespace(models=AlwaysQuotaGeminiModels())

    class FakeOpenAICompletions:
        def __init__(self, base_url: str | None):
            self.base_url = base_url

        async def create(self, *, model, messages, **kwargs):
            groq_calls.append(
                {
                    'base_url': self.base_url,
                    'model': model,
                    'has_tools': 'tools' in kwargs,
                    'reasoning_effort': kwargs.get('reasoning_effort'),
                }
            )
            if model == 'openai/gpt-oss-120b' and len(groq_calls) == 1:
                raise RuntimeError('429 rate_limit_exceeded')
            if len(groq_calls) >= 3:
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        function=SimpleNamespace(
                                            name='transferir_para_humano',
                                            arguments='{"resumo_contexto": "Clínica pediu proposta.", "motivo": "interesse_confirmado"}',
                                        )
                                    )
                                ],
                            )
                        )
                    ]
                )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content='*(Nota interna removida)*\n\nOlá! Posso te enviar a prévia hoje?',
                            tool_calls=None,
                        )
                    )
                ]
            )

    class FakeAsyncOpenAI:
        def __init__(self, *, api_key: str, base_url: str | None = None, **kwargs):
            self.api_key = api_key
            self.chat = SimpleNamespace(completions=FakeOpenAICompletions(base_url))

    monkeypatch.setattr(sdr_service_mod.genai, 'Client', FakeGeminiClient)
    monkeypatch.setattr(sdr_service_mod, 'AsyncOpenAI', FakeAsyncOpenAI)
    monkeypatch.setenv('GEMINI_API_KEY', 'fake-gemini-key')
    monkeypatch.setenv('GROQ_API_KEY', 'fake-groq-key')
    get_settings.cache_clear()

    try:
        svc = AiSdrService()
        now = datetime.now(timezone.utc)
        lead = Lead(
            id='groq-test-1',
            company_name='Clínica Sorriso Real',
            niche='Clínica Odontológica',
            city='Itabuna, BA',
            phone='5573999112233',
            diagnostic='so_instagram',
        )
        brain = BrainSettings(
            id=1,
            persona_prompt='Consultor B2B cordial',
            problem_solved='Sites para clínicas',
            common_objections='Já temos Instagram',
            handoff_triggers='orçamento, prévia',
            templates=[],
        )
        history = [
            Message(id='g1', lead_id='groq-test-1', sender='ai', text='Oi!', created_at=now),
            Message(
                id='g2',
                lead_id='groq-test-1',
                sender='lead',
                text='Como funciona essa prévia?',
                created_at=now + timedelta(minutes=5),
            ),
        ]

        # 1) Gemini hits 429 on every candidate -> automatically fails over to Groq (and cascades gpt-oss-120b -> qwen3.8-27b on 429)
        decision = await svc.evaluate_conversation(
            lead=lead,
            history=history,
            brain=brain,
            provider='gemini',
            api_key='fake-gemini-key',
        )
        assert len(gemini_calls) >= 2
        assert groq_calls[0]['base_url'] == 'https://api.groq.com/openai/v1'
        assert groq_calls[0]['reasoning_effort'] == 'low'
        assert groq_calls[1]['reasoning_effort'] == 'none'
        assert decision.action == 'reply'
        assert decision.provider_used == 'groq'
        assert decision.model_used == 'qwen/qwen3.8-27b'
        assert decision.reply_text == 'Olá! Posso te enviar a prévia hoje?'

        # 2) Direct provider='groq' supports Function Calling handoff
        decision_handoff = await svc.evaluate_conversation(
            lead=lead,
            history=history,
            brain=brain,
            provider='groq',
            api_key='',
        )
        assert decision_handoff.action == 'handoff'
        assert decision_handoff.provider_used == 'groq'
        assert decision_handoff.model_used == 'openai/gpt-oss-120b'

        # 3) RAG embed_texts skips external embedding API when provider='groq'
        vecs, emb_mode = await embed_texts(['texto teste'], provider='groq', api_key='fake-groq-key')
        assert vecs is None
        assert emb_mode == 'lexical'

        # 4) Bot away burst followed 12m later by a real human reply must NOT be silenced
        from app.services.sdr.guards import is_away_or_wait_auto_reply
        from app.worker.templates import clean_company_name

        camilla_bot_only = [
            Message(id='c1', lead_id='l-cam', sender='ai', text='Oi!', created_at=now),
            Message(
                id='c2',
                lead_id='l-cam',
                sender='lead',
                text='Assim que possível, retornaremos sua mensagem para dar continuidade ao seu atendimento.',
                created_at=now + timedelta(seconds=4),
            ),
        ]
        assert is_away_or_wait_auto_reply(camilla_bot_only) is True

        camilla_human_followup = camilla_bot_only + [
            Message(
                id='c3',
                lead_id='l-cam',
                sender='lead',
                text='Bom dia\nDepende',
                created_at=now + timedelta(minutes=12),
            ),
        ]
        assert is_away_or_wait_auto_reply(camilla_human_followup) is False

        assert is_away_or_wait_auto_reply([
            Message(id='v1', lead_id='l-v', sender='ai', text='Aguardo!', created_at=now),
            Message(id='v2', lead_id='l-v', sender='lead', text='Aguarde, já te atendemos! 💙', created_at=now + timedelta(seconds=19)),
        ]) is True
        assert is_away_or_wait_auto_reply([
            Message(id='cg1', lead_id='l-cg', sender='ai', text='Oi!', created_at=now),
            Message(id='cg2', lead_id='l-cg', sender='lead', text='Em poucos instantes já entraremos em contato para darmos continuidade.', created_at=now + timedelta(seconds=2)),
        ]) is True
        assert clean_company_name('Dentista Dra Camilla Santana', 'Itabuna, BA') == 'Dra Camilla Santana'
    finally:
        monkeypatch.delenv('GEMINI_API_KEY', raising=False)
        monkeypatch.delenv('GROQ_API_KEY', raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_stalled_conversation_followup_priority_deadend_bot_and_year_end_seasonality(
    test_env,
):
    from datetime import datetime, timedelta, timezone
    from app.models.lead import BrainSettings, Lead, Message
    from app.services.followup_service import choose_followup_message, classify_lead_silence
    from app.services.sdr.prompts import build_system_prompt
    from app.worker.templates import choose_first_message

    app = test_env['app']
    session_factory = test_env['session_factory']
    transport = ASGITransport(app=app)

    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(hours=26)

    # 1. Dead-end IVR loop ("Desculpe, não entendi sua resposta") must classify as 'so_bot', NOT 'sumiu_conversa'
    deadend_lead = Lead(
        id='deadend-1',
        company_name='Médico Center',
        niche='Clínica Odontológica',
        city='Ilhéus, BA',
        phone='5573999000011',
        diagnostic='sem_site',
        stage='em_conversa_ia',
        ai_active=True,
        messages=[
            Message(id='d1', lead_id='deadend-1', sender='ai', text='Olá!', created_at=yesterday),
            Message(
                id='d2',
                lead_id='deadend-1',
                sender='lead',
                text='1- Clínica\n2- Laboratório',
                created_at=yesterday + timedelta(seconds=10),
            ),
            Message(
                id='d3',
                lead_id='deadend-1',
                sender='lead',
                text='*Desculpe, não entendi sua resposta.* 😅\nPor favor, digite apenas o *número* da opção desejada.',
                created_at=yesterday + timedelta(seconds=20),
            ),
        ],
    )
    deadend_class = classify_lead_silence(deadend_lead)
    assert deadend_class is not None
    assert deadend_class[0] == 'so_bot'

    # 2. Stalled active conversation where AI offered a 'prévia' -> contextual preview follow-up copy
    stalled_preview = Lead(
        id='stalled-prev-1',
        company_name='Odonto Clean Itabuna',
        niche='Clínica Odontológica',
        city='Itabuna, BA',
        phone='5573999000022',
        diagnostic='so_instagram',
        stage='em_conversa_ia',
        ai_active=True,
        messages=[
            Message(id='sp1', lead_id='stalled-prev-1', sender='ai', text='Olá!', created_at=yesterday),
            Message(
                id='sp2',
                lead_id='stalled-prev-1',
                sender='lead',
                text='Depende, muitos vêm pela curiosidade mas conseguimos converter!',
                created_at=yesterday + timedelta(minutes=3),
            ),
            Message(
                id='sp3',
                lead_id='stalled-prev-1',
                sender='ai',
                text='Se fizer sentido, posso montar uma prévia sem compromisso da Odonto Clean.',
                created_at=yesterday + timedelta(minutes=4),
            ),
        ],
    )
    brain = BrainSettings(
        id=1,
        persona_prompt='Consultor',
        problem_solved='Sites',
        common_objections='',
        handoff_triggers='orçamento',
        templates=[],
    )
    msg_prev = choose_followup_message(stalled_preview, brain, silence_reason='sumiu_conversa')
    assert 'prévia' in msg_prev.lower()

    # 3. Build overview prioritizes 'sumiu_conversa' ahead of 'sem_resposta'
    async with session_factory() as db:
        lead_cold = Lead(
            company_name='Clínica Sem Resposta',
            niche='Clínica Odontológica',
            city='Ilhéus, BA',
            phone='5573999000033',
            diagnostic='sem_site',
            stage='abordado',
            ai_active=True,
            last_message_at=yesterday - timedelta(hours=10),
        )
        lead_warm = Lead(
            company_name='Clínica Conversa Parada',
            niche='Clínica Odontológica',
            city='Itabuna, BA',
            phone='5573999000044',
            diagnostic='so_instagram',
            stage='em_conversa_ia',
            ai_active=True,
            last_message_at=yesterday,
        )
        db.add_all([lead_cold, lead_warm])
        await db.flush()
        db.add_all(
            [
                Message(
                    id='cold-1',
                    lead_id=lead_cold.id,
                    sender='ai',
                    text='Olá! Vi a clínica no Maps.',
                    created_at=yesterday - timedelta(hours=10),
                ),
                Message(
                    id='warm-1',
                    lead_id=lead_warm.id,
                    sender='ai',
                    text='Olá! Vi o Instagram.',
                    created_at=yesterday - timedelta(minutes=5),
                ),
                Message(
                    id='warm-2',
                    lead_id=lead_warm.id,
                    sender='lead',
                    text='Boa tarde, depende bastante dos anúncios',
                    created_at=yesterday - timedelta(minutes=3),
                ),
                Message(
                    id='warm-3',
                    lead_id=lead_warm.id,
                    sender='ai',
                    text='Entendi! E quem chega pelo Google já chama pronto?',
                    created_at=yesterday,
                ),
            ]
        )
        await db.commit()
        warm_id = lead_warm.id

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_ov = await client.get('/api/v1/followups')
        assert r_ov.status_code == 200
        ready_cands = [c for c in r_ov.json()['candidates'] if c['status'] == 'ready']
        assert len(ready_cands) >= 2
        assert ready_cands[0]['lead_id'] == warm_id
        assert ready_cands[0]['silence_reason'] == 'sumiu_conversa'

    # 4. Evergreen/year-end timing: no 'neste mês' in opening templates; December prompt mentions turn-of-year
    for rot in range(10):
        opening = choose_first_message(
            Lead(
                id=f's-{rot}',
                company_name='Clínica Teste Dezembro',
                niche='Clínica Odontológica',
                city='Itabuna, BA',
                phone='5573999000055',
                diagnostic='sem_site',
            ),
            [],
            rot,
        )
        assert 'neste mês' not in opening.lower()

    sys_prompt = build_system_prompt(stalled_preview, brain)
    if datetime.now(timezone(timedelta(hours=-3))).month == 12:
        assert 'SAZONALIDADE ATUAL (DEZEMBRO / VIRADA DE ANO)' in sys_prompt
    assert 'Provimento 205/2021 OAB' in sys_prompt

    # 5. Pain-driven openings for expanded niches (no false video/ready-draft claims)
    niche_samples = [
        ('Estética Bela Pele', 'Clínica de Estética', 'so_instagram', ('noite', 'horário', 'falta')),
        ('Dra. Ana Souza', 'Psicóloga', 'sem_site', ('tempo', 'agendamento', 'whatsapp')),
        ('FrioSul Refrigeração', 'Ar-condicionado', 'so_instagram', ('orçamento', 'fotos', 'google')),
        ('Studio Linha Arquitetura', 'Arquitetura', 'so_instagram', ('portfólio', 'instagram', 'projetos')),
        ('Clínica Sorriso Itabuna', 'Clínica Odontológica', 'sem_site', ('faltar sem avisar', 'agendamento', 'horário')),
        ('Patury Advogados', 'Escritório de Advocacia', 'so_instagram', ('pesquisa', 'áreas de atuação', 'oab')),
        ('Contábil Sul', 'Escritório Contábil', 'sem_site', ('abertura de empresa', 'pesquisa', 'encontra')),
    ]
    for cname, niche_name, diag_val, keywords in niche_samples:
        msgs_for_niche = [
            choose_first_message(
                Lead(
                    id=f'n-{niche_name[:4]}',
                    company_name=cname,
                    niche=niche_name,
                    city='Feira de Santana, BA',
                    phone='5575999000099',
                    diagnostic=diag_val,
                ),
                [],
                rot,
            )
            for rot in range(4)
        ]
        joined = ' '.join(msgs_for_niche).lower()
        assert 'vídeo de 1 minuto' not in joined
        assert 'sem site oficial' not in joined
        assert all('rebeca' in m.lower() and 'virtus solutions' in m.lower() for m in msgs_for_niche)
        assert any(k in joined for k in keywords)
        if 'advoc' in niche_name.lower():
            assert 'mais clientes' not in joined
            assert 'mais pedidos' not in joined

    assert 'Horário local agora:' in sys_prompt
    assert 'preenchimentos genéricos vazios' in sys_prompt
    assert 'NUNCA termine com pergunta fraca como "Faz sentido?"' in sys_prompt
    assert 'sabia onde buscar' in sys_prompt

    odonto_site_msg = choose_first_message(
        Lead(
            id='od-site-1',
            company_name='Consultório Dra. Nathally',
            niche='Clínica Odontológica',
            city='Itabuna, BA',
            phone='557333018311',
            website_url='https://dranathallyrios.com/',
            diagnostic='possui_site',
        ),
        [],
        0,
    )
    assert 'lembrete automático' in odonto_site_msg.lower()
    assert 'dranathallyrios.com' in odonto_site_msg


@pytest.mark.asyncio
async def test_rebeca_audio_handoff_phone_source_optout_blacklist_and_new_rag_cards(
    test_env, monkeypatch
):
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    from sqlalchemy import select

    from app.api.routes.webhooks import extract_message_text
    from app.models.lead import DismissedProspect, Lead, Message
    from app.services.evolution_service import EvolutionService
    from app.services.sdr.guards import (
        AUDIO_MESSAGE_MARKER,
        detect_audio_message,
        detect_polite_rejection,
    )
    from app.worker.main import process_ready_debounces
    from app.worker.templates import choose_first_message

    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service = test_env['redis_service']
    transport = ASGITransport(app=app)

    # 1. Webhook audio extraction (audioMessage and pttMessage)
    assert extract_message_text({'message': {'audioMessage': {'ptt': True, 'seconds': 14}}}) == AUDIO_MESSAGE_MARKER
    assert extract_message_text({'message': {'pttMessage': {'seconds': 8}}}) == AUDIO_MESSAGE_MARKER

    # 2. detect_audio_message respects business hours vs after-hours
    hist_audio = [
        Message(lead_id='a1', sender='ai', text='Olá! Aqui é a Rebeca, assistente virtual da Virtus Solutions.'),
        Message(lead_id='a1', sender='lead', text=AUDIO_MESSAGE_MARKER),
    ]
    brt = ZoneInfo('America/Sao_Paulo')
    ok_day, reply_day, summary_day = detect_audio_message(
        hist_audio,
        allowed_start_time='08:30',
        allowed_end_time='18:00',
        now=datetime(2026, 12, 15, 14, 0, tzinfo=brt),
    )
    assert ok_day is True
    assert reply_day is not None and 'ainda hoje' in reply_day
    assert 'áudio' in summary_day.lower()

    ok_night, reply_night, _ = detect_audio_message(
        hist_audio,
        allowed_start_time='08:30',
        allowed_end_time='18:00',
        now=datetime(2026, 12, 15, 20, 30, tzinfo=brt),
    )
    assert ok_night is True
    assert reply_night is not None and 'amanhã a partir das 08:30' in reply_night

    # 3. "Já tenho agência" is NOT prematurely closed so Rebeca can ask the complementary scope question
    hist_agency = [
        Message(lead_id='a2', sender='ai', text='Olá! Aqui é a Rebeca.'),
        Message(lead_id='a2', sender='lead', text='Já tenho agência cuidando do marketing'),
    ]
    rej_agency, _, _ = detect_polite_rejection(hist_agency)
    assert rej_agency is False

    # 4. "Como conseguiu meu número?" returns honest Google-profile apology & phone_source_optout
    hist_source = [
        Message(lead_id='a3', sender='ai', text='Olá! Aqui é a Rebeca.'),
        Message(lead_id='a3', sender='lead', text='Como conseguiu meu número?'),
    ]
    rej_src, reply_src, reason_src = detect_polite_rejection(hist_source)
    assert rej_src is True
    assert reason_src == 'phone_source_optout'
    assert reply_src is not None and 'perfil público no google' in reply_src.lower()

    # 5. Rebeca rating praise ONLY appears when rating >= 4.5 and reviews_count >= 8
    lead_good_rating = Lead(
        id='od-good',
        company_name='Clínica Odonto Sorriso Vivo',
        niche='Clínica Odontológica',
        city='São Paulo, SP',
        phone='5511999990001',
        diagnostic='sem_site',
        rating=4.9,
        reviews_count=42,
    )
    lead_no_reviews = Lead(
        id='od-none',
        company_name='Clínica Odonto Sorriso Vivo',
        niche='Clínica Odontológica',
        city='São Paulo, SP',
        phone='5511999990002',
        diagnostic='sem_site',
        rating=5.0,
        reviews_count=0,
    )
    msg_good = choose_first_message(lead_good_rating, [], 0)
    msg_none = choose_first_message(lead_no_reviews, [], 0)
    assert 'rebeca' in msg_good.lower()
    assert '😊' not in msg_good
    assert '😊' not in (reply_day or '')
    assert '😊' not in (reply_night or '')
    assert 'com nota 4,9 (42 avaliações no google)' in msg_good.lower()
    assert 'avaliações no google' not in msg_none.lower()

    from app.services.sdr.guards import sanitize_ai_reply
    assert sanitize_ai_reply('Olá! Aqui é a Rebeca 😊 Tudo bem? 😅') == 'Olá! Aqui é a Rebeca Tudo bem?'

    # 5b. Preview closing model in system prompt & RAG uses 30 minutinhos + Posso preparar?
    from app.models.lead import BrainSettings
    from app.services.sdr.prompts import build_system_prompt

    prompt_preview = build_system_prompt(
        lead_good_rating,
        BrainSettings(
            persona_prompt='Rebeca',
            problem_solved='Sites e automações',
            common_objections='Sem objeções',
            handoff_triggers='pode preparar',
        ),
    )
    assert '30 minutinhos pra eu te mostrar como funciona. Posso preparar?' in prompt_preview
    assert '10 min amanhã' not in prompt_preview

    # 5c. Every niche (including generic niches) & diagnostic MUST introduce Rebeca first
    for diag in ('sem_site', 'so_instagram', 'possui_site'):
        for cname, niche_name in (
            ('Pet Shop AuAu', 'Pet Shop'),
            ('Dra. Marina Silva | Psicóloga', 'Psicologia'),
            ('Restaurante Sabor do Sul', 'Restaurante'),
        ):
            for rot in range(5):
                m_open = choose_first_message(
                    Lead(
                        id=f'intro-{diag}-{niche_name[:3]}-{rot}',
                        company_name=cname,
                        niche=niche_name,
                        city='Ilhéus, BA',
                        phone='5573999990099',
                        diagnostic=diag,
                        website_url='https://exemplo.com.br' if diag == 'possui_site' else None,
                    ),
                    [],
                    rot,
                )
                assert 'aqui é a rebeca, assistente virtual da virtus solutions' in m_open.lower(), (
                    f'Missing Rebeca intro in {diag}/{niche_name}/{rot}: {m_open}'
                )
                assert m_open.lower().find('rebeca') < 90

    # 6. End-to-end audio handoff & phone_source_optout blacklist via worker
    sent_texts: list[tuple[str, str]] = []
    sent_alerts: list[dict[str, str]] = []

    async def fake_send_text(self, phone: str, text: str) -> bool:
        sent_texts.append((phone, text))
        return True

    async def fake_send_alert(
        self,
        *,
        alert_phone: str,
        company_name: str,
        lead_phone: str,
        summary: str,
    ) -> bool:
        sent_alerts.append(
            {
                'alert_phone': alert_phone,
                'company_name': company_name,
                'lead_phone': lead_phone,
                'summary': summary,
            }
        )
        return True

    monkeypatch.setattr(EvolutionService, 'send_text_message', fake_send_text)
    monkeypatch.setattr(EvolutionService, 'send_hot_lead_alert', fake_send_alert)

    async with session_factory() as db:
        lead_audio = Lead(
            company_name='Clínica Áudio Teste',
            niche='Clínica Odontológica',
            city='Ilhéus, BA',
            phone='5573991112233',
            diagnostic='sem_site',
            stage='em_conversa_ia',
            ai_active=True,
        )
        lead_optout = Lead(
            company_name='Clínica OptOut Teste',
            niche='Clínica Odontológica',
            city='Ilhéus, BA',
            phone='5573991112244',
            diagnostic='sem_site',
            stage='em_conversa_ia',
            ai_active=True,
        )
        db.add_all([lead_audio, lead_optout])
        await db.flush()
        db.add_all(
            [
                Message(lead_id=lead_audio.id, sender='ai', text='Olá! Aqui é a Rebeca, assistente virtual da Virtus Solutions.'),
                Message(lead_id=lead_optout.id, sender='ai', text='Olá! Aqui é a Rebeca, assistente virtual da Virtus Solutions.'),
                Message(lead_id=lead_optout.id, sender='lead', text='Como conseguiu meu número?'),
            ]
        )
        await db.commit()
        audio_lead_id = lead_audio.id
        optout_lead_id = lead_optout.id

    # Simulate Evolution API webhook delivering an audio note
    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_opening = await client.post(
            '/api/v1/settings/brain/test-opening',
            json={
                'company_name': 'Clínica Odonto Sorriso Vivo',
                'niche': 'Clínica Odontológica',
                'city': 'São Paulo',
                'diagnostic': 'so_instagram',
            },
        )
        assert r_opening.status_code == 200
        opening_txt = r_opening.json()['opening_message']
        assert 'rebeca' in opening_txt.lower()
        assert 'virtus solutions' in opening_txt.lower()
        assert '😊' not in opening_txt

        r_wh = await client.post(
            '/api/v1/webhooks/evolution',
            json={
                'event': 'messages.upsert',
                'data': {
                    'key': {
                        'remoteJid': '5573991112233@s.whatsapp.net',
                        'fromMe': False,
                        'id': 'audio-msg-1',
                    },
                    'message': {'audioMessage': {'ptt': True, 'seconds': 11}},
                },
            },
        )
        assert r_wh.status_code == 200
        assert r_wh.json()['status'] == 'buffered_for_ai'

        # Seed and verify the 3 new RAG cards are retrievable
        await client.post('/api/v1/knowledge/seed-defaults')
        for query_txt, expected_title_part in [
            ('você é robô ou pessoa de verdade bot ia', 'Você é robô'),
            ('já tenho agência social media agora não mês que vem', 'Já tenho agência'),
            ('quanto custa qual o valor preço orçamento', 'Preço, Orçamento'),
        ]:
            r_rag = await client.post(
                '/api/v1/knowledge/search',
                json={'query': query_txt, 'niche': 'Clínica Odontológica', 'top_k': 3},
            )
            assert r_rag.status_code == 200
            assert any(expected_title_part in h['title'] for h in r_rag.json())

    # Force both debounces ready immediately and run process_ready_debounces
    from app.services.ai_sdr_service import AiSdrService

    await redis_service.push_debounce_message(
        audio_lead_id, AUDIO_MESSAGE_MARKER, debounce_seconds=0, max_wait_seconds=0, adaptive=False
    )
    await redis_service.push_debounce_message(
        optout_lead_id, 'Como conseguiu meu número?', debounce_seconds=0, max_wait_seconds=0, adaptive=False
    )
    await process_ready_debounces(
        session_factory=session_factory,
        redis_service=redis_service,
        evolution_service=EvolutionService(),
        ai_service=AiSdrService(),
        min_reply_gap_sec=0,
    )

    async with session_factory() as db:
        refreshed_audio = await db.get(Lead, audio_lead_id)
        refreshed_optout = await db.get(Lead, optout_lead_id)
        dismissed_row = (
            await db.execute(
                select(DismissedProspect).where(DismissedProspect.phone == '5573991112244')
            )
        ).scalar_one_or_none()

        assert refreshed_audio is not None
        assert refreshed_audio.stage == 'assumir_conversa'
        assert refreshed_audio.ai_active is False
        assert 'áudio' in (refreshed_audio.handoff_summary or '').lower()

        assert refreshed_optout is not None
        assert refreshed_optout.stage == 'sem_interesse'
        assert refreshed_optout.ai_active is False
        assert dismissed_row is not None
        assert dismissed_row.reason == 'opt_out_whatsapp'

    assert any(p == '5573991112233' and 'recebi seu áudio' in t.lower() for p, t in sent_texts)
    assert any(p == '5573991112244' and 'perfil público no google' in t.lower() for p, t in sent_texts)
    assert any(a['lead_phone'] == '5573991112233' for a in sent_alerts)


@pytest.mark.asyncio
async def test_dashboard_kpis_and_commercial_outcomes_endpoint(test_env):
    from datetime import datetime, timedelta, timezone
    from app.models.lead import Lead, Message

    app = test_env['app']
    session_factory = test_env['session_factory']
    transport = ASGITransport(app=app)
    now = datetime.now(timezone.utc)

    async with session_factory() as db:
        l_queue = Lead(
            company_name='Lead Na Fila',
            niche='Clínica de Estética',
            city='Feira de Santana, BA',
            phone='5575999000001',
            stage='na_fila',
            created_at=now,
        )
        l_old_abordado = Lead(
            company_name='Lead Antigo Sem Resposta',
            niche='Clínica de Estética',
            city='Feira de Santana, BA',
            phone='5575999000002',
            stage='abordado',
            created_at=now - timedelta(days=3),
        )
        l_handoff = Lead(
            company_name='Lead Transferido Reunião',
            niche='Clínica de Estética',
            city='Feira de Santana, BA',
            phone='5575999000003',
            stage='assumir_conversa',
            ai_active=False,
            handoff_summary='Pediu orçamento e marcou reunião.',
            created_at=now,
        )
        l_closed = Lead(
            company_name='Lead Fechado Contrato',
            niche='Clínica Odontológica',
            city='Ilhéus, BA',
            phone='5573999000004',
            stage='proposta_fechado',
            ai_active=False,
            handoff_summary='Aceitou prévia e fechou contrato.',
            created_at=now - timedelta(days=2),
        )
        db.add_all([l_queue, l_old_abordado, l_handoff, l_closed])
        await db.flush()
        db.add_all(
            [
                Message(lead_id=l_handoff.id, sender='lead', text='Quero marcar uma call!'),
                Message(lead_id=l_closed.id, sender='lead', text='Fechado!'),
            ]
        )
        await db.commit()
        handoff_id = l_handoff.id
        closed_id = l_closed.id

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # Mark meeting on l_handoff and closed revenue on l_closed
        r_m = await client.patch(
            f'/api/v1/leads/{handoff_id}/commercial',
            json={
                'meeting_scheduled': True,
                'meeting_at': (now + timedelta(days=1)).isoformat(),
            },
        )
        assert r_m.status_code == 200
        assert r_m.json()['meeting_scheduled'] is True

        r_c = await client.patch(
            f'/api/v1/leads/{closed_id}/commercial',
            json={'deal_closed': True, 'deal_value': 2450.5},
        )
        assert r_c.status_code == 200
        assert r_c.json()['deal_closed'] is True
        assert r_c.json()['deal_value'] == 2450.5

        r_dash = await client.get('/api/v1/dashboard')
        assert r_dash.status_code == 200
        metrics = r_dash.json()['metrics']

        assert metrics['total_leads'] == 4
        assert metrics['leads_captured_today'] == 2
        assert metrics['contacted_leads_count'] == 3
        assert metrics['uncontacted_leads_count'] == 1
        assert metrics['replied_leads_count'] == 2
        assert metrics['overall_response_rate'] == 67
        assert metrics['transferred_to_human_count'] == 2
        assert metrics['qualified_leads_count'] == 2
        assert metrics['proposal_leads_count'] == 1
        assert metrics['meetings_scheduled_count'] == 1
        assert metrics['closed_deals_count'] == 1
        assert metrics['total_revenue'] == 2450.5


def test_dec17_audit_thought_leak_polite_team_rejection_away_bots_and_ac_grammar():
    from app.models.lead import Lead, Message
    from app.services.sdr.guards import (
        detect_polite_rejection,
        is_away_or_wait_auto_reply,
        sanitize_ai_reply,
    )
    from app.worker.templates import choose_first_message, is_personal_professional_name

    # 1. Thinking Process + Checked. leak (CL Ar Condicionado) & <think> tag stripped cleanly
    leaked_reply = (
        'Thinking Process:\n\n'
        '1. **Analyze the User Input:**\n * User input: "Olá!"\n\n'
        '4. **Review against all rules:**\n * No emojis? Checked.\n * Checked.Ah, entendi! '
        'Na verdade eu sou a Rebeca, assistente virtual da Virtus Solutions.'
    )
    cleaned = sanitize_ai_reply(leaked_reply)
    assert cleaned == 'Ah, entendi! Na verdade eu sou a Rebeca, assistente virtual da Virtus Solutions.'
    assert sanitize_ai_reply('<think>raciocínio interno</think> Olá! Aqui é a Rebeca.') == 'Olá! Aqui é a Rebeca.'

    # 2. Polite rejection ("Dra. Haylla tem uma equipe cuidando disso") moves to polite_rejection
    hist_haylla = [
        Message(lead_id='h1', sender='ai', text='Olá! Aqui é a Rebeca.'),
        Message(lead_id='h1', sender='lead', text='Muito obrigada pelo contato ta?\nMas a Dra. Haylla tem uma equipe cuidando disso\nDesejamos sucesso!'),
    ]
    is_rej, goodbye, reason = detect_polite_rejection(hist_haylla)
    assert is_rej is True
    assert reason == 'polite_rejection'
    assert goodbye is not None

    # 3. Auto-reply phrases from Iago & CL Ar Condicionado stay silent
    for auto_txt in (
        'No momento não posso lhe dar um retorno imediato. Dentro de 15 minutos iremos te responder.',
        'Olá! Já conectei você com nossa equipe aqui mesmo neste chat. Eles vão continuar o atendimento por aqui.',
    ):
        hist_auto = [
            Message(lead_id='a1', sender='ai', text='Oi! Aqui é a Rebeca.'),
            Message(lead_id='a1', sender='lead', text=auto_txt),
        ]
        assert is_away_or_wait_auto_reply(hist_auto) is True

    # 4. A/C company names must NOT be classified as solo people ("pessoal da ...", not "pessoal de ...")
    for cname in ('Puro Ar', 'Lira Ar', 'Eletrocenter Refrigeração', 'Áquila Ar Condicionado'):
        assert is_personal_professional_name(cname, 'Vitória da Conquista, BA') is False
        msgs = [
            choose_first_message(
                Lead(
                    id='ac-1',
                    company_name=cname,
                    niche='Ar-condicionado',
                    city='Vitória da Conquista, BA',
                    phone='5577999000001',
                    diagnostic='sem_site',
                ),
                [],
                rot,
            )
            for rot in range(3)
        ]
        assert any(f'pessoal da {cname}' in m for m in msgs), msgs
        assert all(f'pessoal de {cname}' not in m for m in msgs), msgs

    # Ensure genuine solo name still stays solo
    assert is_personal_professional_name('Julian Andrade | Advocacia Previdenciária', 'Ilhéus, BA') is True


@pytest.mark.asyncio
async def test_followup_v2_spaced_cadence_niche_copy_welcome_bot_schedule_quota_and_recovery(
    test_env,
):
    from datetime import datetime, timedelta, timezone
    from app.models.lead import BrainSettings, Lead, Message
    from app.services.followup_service import (
        choose_followup_message,
        classify_lead_silence,
        is_followup_due,
    )
    from app.worker.main import process_one_dispatch, process_one_followup

    app = test_env['app']
    session_factory = test_env['session_factory']
    redis_service = test_env['redis_service']
    evolution_mock = test_env['evolution_mock']
    transport = ASGITransport(app=app)

    now = datetime.now(timezone.utc)
    brain_v2 = BrainSettings(
        id=1,
        persona_prompt='Rebeca',
        problem_solved='Sites e IA',
        common_objections='',
        handoff_triggers='preço, orçamento',
        templates=[],
        max_followups=3,
        followup_cadence_days=[2, 5, 8],
        followup_daily_quota=2,
        followup_ai_enabled=True,
    )

    # 1. Spaced cadence [2, 5, 8]: D+1 waiting, D+2 ready; after step 1, +2d waiting, +3d (D+5) ready
    cadence_lead = Lead(
        id='cad-1',
        company_name='Clínica Sorriso Novo',
        niche='Clínica Odontológica',
        city='Itabuna, BA',
        phone='5573998110001',
        diagnostic='sem_site',
        followup_count=0,
    )
    assert is_followup_due(
        lead=cadence_lead,
        last_outbound_dt=now - timedelta(days=1),
        brain=brain_v2,
        now=now,
    ) is False
    assert is_followup_due(
        lead=cadence_lead,
        last_outbound_dt=now - timedelta(days=2, hours=1),
        brain=brain_v2,
        now=now,
    ) is True
    cadence_lead.followup_count = 1
    assert is_followup_due(
        lead=cadence_lead,
        last_outbound_dt=now - timedelta(days=2),
        brain=brain_v2,
        now=now,
    ) is False
    assert is_followup_due(
        lead=cadence_lead,
        last_outbound_dt=now - timedelta(days=3, hours=1),
        brain=brain_v2,
        now=now,
    ) is True

    # 2. Scheduled return date overrides 7-day auto-age cap & holds lead until due date
    sched_lead = Lead(
        id='sched-1',
        company_name='Werner Odontologia',
        niche='Clínica Odontológica',
        city='Vitória da Conquista, BA',
        phone='5577998110002',
        diagnostic='so_instagram',
        followup_count=0,
        next_followup_at=now + timedelta(days=30),
    )
    assert is_followup_due(
        lead=sched_lead,
        last_outbound_dt=now - timedelta(days=5),
        brain=brain_v2,
        now=now,
    ) is False
    sched_lead.next_followup_at = now - timedelta(hours=1)
    assert is_followup_due(
        lead=sched_lead,
        last_outbound_dt=now - timedelta(days=35),
        brain=brain_v2,
        now=now,
        enforce_max_age=True,
    ) is True

    # 3. Niche-aware value copy (no "subir minha mensagem", masculine prepositions applied)
    ac_lead = Lead(
        id='ac-fu-1',
        company_name='Centro do Ar Condicionado',
        niche='Ar-condicionado',
        city='Vitória da Conquista, BA',
        phone='5577998110003',
        diagnostic='sem_site',
    )
    for step in (1, 2, 3):
        msg = choose_followup_message(ac_lead, brain_v2, step_number=step, seed=step)
        assert 'subir minha mensagem' not in msg.lower()
        assert 'da Centro do Ar' not in msg
        assert 'na Centro do Ar' not in msg

    # 4. Welcome-bot tightening: PRO PELE greeting bot must classify as 'so_bot', NOT 'sumiu_conversa'
    welcome_bot_lead = Lead(
        id='wbot-1',
        company_name='PRO PELE Clínica de Estética',
        niche='Clínica de Estética',
        city='Vitória da Conquista, BA',
        phone='5577998110004',
        diagnostic='so_instagram',
        stage='em_conversa_ia',
        ai_active=True,
        messages=[
            Message(id='wb1', lead_id='wbot-1', sender='ai', text='Olá! Vi a clínica no Google.', created_at=now - timedelta(days=3)),
            Message(
                id='wb2',
                lead_id='wbot-1',
                sender='lead',
                text='Bem-vindo à Pro Pele! É um prazer recebê-lo em nossa clínica. Nossa equipe de especialistas está pronta para ajudar.',
                created_at=now - timedelta(days=3) + timedelta(seconds=25),
            ),
        ],
    )
    wb_class = classify_lead_silence(welcome_bot_lead)
    assert wb_class is not None and wb_class[0] == 'so_bot'

    # 5. Full API & worker integration: schedule endpoint, ai-draft endpoint, quota reservation, recovery rate
    three_days_ago = now - timedelta(days=3)
    async with session_factory() as db:
        lead_sched = Lead(
            company_name='Werner Odontologia',
            niche='Clínica Odontológica',
            city='Vitória da Conquista, BA',
            phone='5577998110010',
            diagnostic='so_instagram',
            stage='em_conversa_ia',
            ai_active=True,
            last_message_at=three_days_ago,
        )
        lead_recovered = Lead(
            company_name='Clínica Recuperada',
            niche='Clínica Odontológica',
            city='Itabuna, BA',
            phone='5573998110011',
            diagnostic='sem_site',
            stage='assumir_conversa',
            ai_active=False,
            followup_count=1,
            last_followup_at=three_days_ago,
            last_message_at=now - timedelta(hours=2),
        )
        lead_new_1 = Lead(
            company_name='Empresa Fila 1',
            niche='Ar-condicionado',
            city='Ilhéus, BA',
            phone='5573998110012',
            diagnostic='sem_site',
            stage='na_fila',
            ai_active=True,
        )
        lead_new_2 = Lead(
            company_name='Empresa Fila 2',
            niche='Ar-condicionado',
            city='Ilhéus, BA',
            phone='5573998110013',
            diagnostic='sem_site',
            stage='na_fila',
            ai_active=True,
        )
        db.add_all([lead_sched, lead_recovered, lead_new_1, lead_new_2])
        await db.flush()
        db.add_all(
            [
                Message(lead_id=lead_sched.id, sender='ai', text='Olá!', created_at=three_days_ago - timedelta(minutes=10)),
                Message(lead_id=lead_sched.id, sender='lead', text='Investimento só em fevereiro', created_at=three_days_ago - timedelta(minutes=5)),
                Message(lead_id=lead_sched.id, sender='ai', text='Combinado! Te chamo em fevereiro.', created_at=three_days_ago),
                Message(lead_id=lead_recovered.id, sender='ai', text='Follow-up enviado', created_at=three_days_ago),
                Message(lead_id=lead_recovered.id, sender='lead', text='Oi! Pode mandar a prévia sim.', created_at=now - timedelta(hours=2)),
            ]
        )
        await db.commit()
        sched_id = lead_sched.id
        new1_id = lead_new_1.id
        new2_id = lead_new_2.id

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        # Configure 24h hours, max_daily=3, reserved followup_daily_quota=2 -> initial cap = 1!
        r_b = await client.get('/api/v1/settings/brain')
        bp = r_b.json()
        bp['allowed_start_time'] = '00:00'
        bp['allowed_end_time'] = '23:59'
        bp['max_daily_messages'] = 3
        await client.put('/api/v1/settings/brain', json=bp)

        r_fs = await client.put(
            '/api/v1/followups/settings',
            json={
                'followup_enabled': True,
                'followup_next_day': True,
                'followup_delay_hours': 24,
                'max_followups': 3,
                'followup_auto_no_interest': False,
                'followup_cadence_days': [2, 5, 8],
                'followup_daily_quota': 2,
                'followup_window_start': '00:00',
                'followup_window_end': '23:59',
                'followup_ai_enabled': True,
                'followup_templates': [],
            },
        )
        assert r_fs.status_code == 200
        assert r_fs.json()['followup_cadence_days'] == [2, 5, 8]
        assert r_fs.json()['followup_daily_quota'] == 2

        # Schedule Werner for future -> moves to waiting & scheduled_count == 1
        future_iso = (now + timedelta(days=45)).isoformat()
        r_sch = await client.patch(
            f'/api/v1/followups/{sched_id}/schedule',
            json={'next_followup_at': future_iso},
        )
        assert r_sch.status_code == 200
        r_ov = await client.get('/api/v1/followups')
        ov = r_ov.json()
        assert ov['scheduled_count'] == 1
        assert ov['recovered_count'] == 1
        assert ov['recovery_rate'] == 100
        cand_sched = next(c for c in ov['candidates'] if c['lead_id'] == sched_id)
        assert cand_sched['status'] == 'waiting'
        assert cand_sched['is_scheduled'] is True

        # AI draft endpoint returns clean fallback when offline (no API key)
        r_draft = await client.post(f'/api/v1/followups/{sched_id}/ai-draft')
        assert r_draft.status_code == 200
        assert len(r_draft.json()['message_text']) > 20

        # Quota split: enqueue 2 initial leads -> only 1 sends (cap = 3 - 2 = 1), 2nd stays in queue!
        await redis_service.set_worker_running(True)
        await redis_service.enqueue_lead(new1_id)
        await redis_service.enqueue_lead(new2_id)
        d1 = await process_one_dispatch(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            min_global_gap_sec=0,
        )
        assert d1 > 0
        await process_one_dispatch(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            min_global_gap_sec=0,
        )
        r_n2 = await client.get(f'/api/v1/leads/{new2_id}')
        assert r_n2.json()['stage'] == 'na_fila'

        # Reschedule Werner to due (past) -> process_one_followup sends using reserved quota & clears next_followup_at!
        past_iso = (now - timedelta(minutes=5)).isoformat()
        await client.patch(
            f'/api/v1/followups/{sched_id}/schedule',
            json={'next_followup_at': past_iso},
        )
        fu_delay = await process_one_followup(
            session_factory=session_factory,
            redis_service=redis_service,
            evolution_service=evolution_mock,
            now=now,
            min_global_gap_sec=0,
        )
        assert fu_delay > 0
        r_w = await client.get(f'/api/v1/leads/{sched_id}')
        assert r_w.json()['followup_count'] == 1
        assert r_w.json()['next_followup_at'] is None
        r_ov2 = await client.get('/api/v1/followups')
        assert r_ov2.json()['followups_sent_today'] == 1


@pytest.mark.asyncio
async def test_anti_gatekeeper_human_reply_rate_owner_direct_scoring_rag_and_social_proof(
    test_env,
):
    from datetime import datetime, timedelta, timezone
    from app.models.lead import BrainSettings, Lead, Message
    from app.schemas.prospecting import ProspectingCandidateOut
    from app.services.prospecting.scoring import score_and_rank_candidates
    from app.services.rag_service import DEFAULT_KNOWLEDGE_SEEDS
    from app.services.sdr.prompts import build_system_prompt
    from app.worker.templates import choose_first_message

    app = test_env['app']
    session_factory = test_env['session_factory']
    transport = ASGITransport(app=app)
    now = datetime.now(timezone.utc)

    # 1. Dashboard separates real human replies from pure bot/URA auto-replies
    async with session_factory() as db:
        l_human = Lead(
            company_name='Clínica Resposta Humana',
            niche='Clínica Odontológica',
            city='Ilhéus, BA',
            phone='5573997000001',
            stage='em_conversa_ia',
            ai_active=True,
            created_at=now,
        )
        l_bot = Lead(
            company_name='Clínica Só Bot Welcome',
            niche='Clínica de Estética',
            city='Ilhéus, BA',
            phone='5573997000002',
            stage='em_conversa_ia',
            ai_active=True,
            created_at=now,
        )
        l_silent = Lead(
            company_name='Clínica Silenciosa',
            niche='Clínica de Estética',
            city='Ilhéus, BA',
            phone='5573997000003',
            stage='abordado',
            ai_active=True,
            created_at=now,
        )
        db.add_all([l_human, l_bot, l_silent])
        await db.flush()
        db.add_all(
            [
                Message(lead_id=l_human.id, sender='ai', text='Olá!', created_at=now - timedelta(minutes=5)),
                Message(lead_id=l_human.id, sender='lead', text='Oi, pode me explicar como funciona?', created_at=now - timedelta(minutes=2)),
                Message(lead_id=l_bot.id, sender='ai', text='Olá!', created_at=now - timedelta(minutes=5)),
                Message(
                    lead_id=l_bot.id,
                    sender='lead',
                    text='Bem-vindo à Clínica! É um prazer recebê-lo. Nossa equipe de especialistas está pronta para ajudar.',
                    created_at=now - timedelta(minutes=4),
                ),
            ]
        )
        await db.commit()

    async with AsyncClient(transport=transport, base_url='http://test') as client:
        r_dash = await client.get('/api/v1/dashboard')
        assert r_dash.status_code == 200
        m = r_dash.json()['metrics']
        assert m['contacted_leads_count'] == 3
        assert m['replied_leads_count'] == 2
        assert m['human_replied_leads_count'] == 1
        assert m['bot_only_leads_count'] == 1
        assert m['human_response_rate'] == 33

    # 2. Direct-to-Owner scoring ranks small solo/mobile owners above high-gatekeeper hospitals/big clinics
    big_clinic = ProspectingCandidateOut(
        id='big-1',
        company_name='Centro Médico Integrado Conquista',
        niche='Clínica Odontológica',
        city='Vitória da Conquista, BA',
        neighborhood='Centro',
        phone='557734210001',
        diagnostic='sem_site',
        rating=4.8,
        reviews_count=380,
        has_whatsapp=True,
    )
    solo_owner = ProspectingCandidateOut(
        id='solo-1',
        company_name='Dra. Marina Lopes Odontologia',
        niche='Clínica Odontológica',
        city='Vitória da Conquista, BA',
        neighborhood='Candeias',
        phone='5577999112233',
        diagnostic='sem_site',
        rating=4.9,
        reviews_count=42,
        has_whatsapp=True,
    )
    ranked = score_and_rank_candidates([big_clinic, solo_owner], prioritize_owner_direct=True)
    assert ranked[0].id == 'solo-1'
    assert ranked[0].likely_owner_direct is True
    assert ranked[0].gatekeeper_risk == 'baixo'
    assert ranked[1].gatekeeper_risk == 'alto'
    assert ranked[1].likely_owner_direct is False

    # 3. Gatekeeper bypass protocol in system prompt & default RAG seeds
    brain = BrainSettings(
        id=1,
        persona_prompt='Rebeca',
        problem_solved='Sites e IA',
        common_objections='',
        handoff_triggers='preço, reunião',
        templates=[],
    )
    sys_prompt = build_system_prompt(
        Lead(
            id='gk-1',
            company_name='Clínica Modelo',
            niche='Clínica Odontológica',
            city='Itabuna, BA',
            phone='5573999000099',
            diagnostic='sem_site',
            rating=4.9,
            reviews_count=74,
        ),
        brain,
    )
    assert 'PROTOCOLO RECEPCIONISTA / ATENDENTE (GATEKEEPER' in sys_prompt
    assert any('Recepcionista' in seed['title'] for seed in DEFAULT_KNOWLEDGE_SEEDS)

    # 4. Verified Google Maps rating & reviews proof injected in opening when >= 4.5 and >= 8 reviews
    rated_lead = Lead(
        id='proof-1',
        company_name='Clínica Prova Real',
        niche='Clínica Odontológica',
        city='Vitória da Conquista, BA',
        phone='5577999000088',
        diagnostic='so_instagram',
        rating=4.9,
        reviews_count=74,
    )
    openings = [choose_first_message(rated_lead, [], rot) for rot in range(3)]
    assert any('4,9' in msg and '74 avaliações' in msg for msg in openings), openings






















