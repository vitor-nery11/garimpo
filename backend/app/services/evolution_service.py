from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import random

import httpx

from app.core.config import get_settings
from app.schemas.settings import WhatsAppStatusOut

logger = logging.getLogger('garimpo.evolution')


class EvolutionService:
    """Async HTTPX client for Evolution API v2 with shared HTTP connection pooling."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        settings = get_settings()
        self.base_url = settings.evolution_api_url.rstrip('/')
        self.api_key = settings.evolution_api_key
        self.instance = settings.evolution_instance_name
        self.webhook_secret = (settings.evolution_webhook_secret or '').strip()
        self._shared_client = http_client

    def _headers(self) -> dict[str, str]:
        return {'apikey': self.api_key, 'Content-Type': 'application/json'}

    @asynccontextmanager
    async def _client(self, timeout: float = 15.0) -> AsyncIterator[httpx.AsyncClient]:
        if self._shared_client is not None:
            yield self._shared_client
            return
        async with httpx.AsyncClient(timeout=timeout) as client:
            yield client

    async def get_connection_state(self) -> WhatsAppStatusOut:
        url = f'{self.base_url}/instance/connectionState/{self.instance}'
        try:
            async with self._client(timeout=8.0) as client:
                resp = await client.get(url, headers=self._headers(), timeout=8.0)
                if resp.status_code == 200:
                    data = resp.json()
                    state = data.get('instance', {}).get('state', 'close')
                    phone: str | None = None
                    if state == 'open':
                        try:
                            info_resp = await client.get(
                                f'{self.base_url}/instance/fetchInstances',
                                headers=self._headers(),
                                params={'instanceName': self.instance},
                                timeout=8.0,
                            )
                            if info_resp.status_code == 200:
                                items = info_resp.json()
                                if isinstance(items, list) and items:
                                    owner_jid = str(items[0].get('ownerJid') or '')
                                    if '@' in owner_jid:
                                        phone = owner_jid.split('@')[0]
                        except Exception:
                            pass
                    return WhatsAppStatusOut(
                        connected=(state == 'open'),
                        state=state,
                        instance_name=self.instance,
                        phone=phone,
                    )
                if resp.status_code == 404:
                    return WhatsAppStatusOut(
                        connected=False,
                        state='not_created',
                        instance_name=self.instance,
                    )
        except Exception as exc:
            logger.warning(
                'Falha ao consultar status do WhatsApp na Evolution API',
                extra={'event': 'evolution_status_error', 'error': str(exc)},
            )
        return WhatsAppStatusOut(
            connected=False,
            state='unreachable',
            instance_name=self.instance,
        )

    async def connect_qr_code(self) -> WhatsAppStatusOut:
        """Create instance if needed and request QR Code pairing payload."""
        create_url = f'{self.base_url}/instance/create'
        connect_url = f'{self.base_url}/instance/connect/{self.instance}'
        try:
            async with self._client(timeout=12.0) as client:
                await client.post(
                    create_url,
                    headers=self._headers(),
                    json={
                        'instanceName': self.instance,
                        'integration': 'WHATSAPP-BAILEYS',
                        'qrcode': True,
                    },
                    timeout=12.0,
                )
                resp = await client.get(connect_url, headers=self._headers(), timeout=12.0)
                resp.raise_for_status()
                data = resp.json()
                return WhatsAppStatusOut(
                    connected=False,
                    state='connecting',
                    instance_name=self.instance,
                    qr_code_base64=data.get('base64') or data.get('code'),
                )
        except Exception as exc:
            logger.warning(
                'Falha ao gerar QR Code na Evolution API',
                extra={'event': 'evolution_qr_error', 'error': str(exc)},
            )
            return WhatsAppStatusOut(
                connected=False,
                state='error',
                instance_name=self.instance,
            )

    async def logout_instance(self) -> bool:
        url = f'{self.base_url}/instance/logout/{self.instance}'
        try:
            async with self._client(timeout=8.0) as client:
                resp = await client.delete(url, headers=self._headers(), timeout=8.0)
                return resp.status_code in (200, 204)
        except Exception:
            return False

    async def check_whatsapp_numbers(self, phones: list[str]) -> dict[str, bool]:
        """Verify which captured numbers have an active WhatsApp account."""
        if not phones:
            return {}
        url = f'{self.base_url}/chat/whatsappNumbers/{self.instance}'
        try:
            async with self._client(timeout=12.0) as client:
                resp = await client.post(
                    url,
                    headers=self._headers(),
                    json={'numbers': phones},
                    timeout=12.0,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    result: dict[str, bool] = {}
                    for item in data:
                        if not isinstance(item, dict):
                            continue
                        exists = bool(item.get('exists'))
                        num = str(item.get('number', '')).split('@')[0].strip()
                        jid = str(item.get('jid', '')).split('@')[0].strip()
                        if num:
                            result[num] = exists
                        if jid:
                            result[jid] = exists
                    return result
        except Exception as exc:
            logger.warning(
                'Falha ao validar números no WhatsApp',
                extra={'event': 'evolution_check_numbers_error', 'error': str(exc)},
            )
        return {phone: True for phone in phones}

    async def send_text_message(self, phone: str, text: str) -> bool:
        """Send a WhatsApp text message through Evolution API with human-like typing delay."""
        url = f'{self.base_url}/message/sendText/{self.instance}'
        # Realistic typing duration proportional to message length (2.5s–12s, never fixed 1.2s)
        typing_ms = min(12000, max(2500, int(len(text or '') * random.uniform(35.0, 55.0))))
        payload = {'number': phone, 'text': text, 'delay': typing_ms}
        try:
            async with self._client(timeout=20.0) as client:
                resp = await client.post(
                    url, headers=self._headers(), json=payload, timeout=20.0
                )
                if resp.status_code in (200, 201):
                    return True
                logger.warning(
                    'Evolution API recusou envio de mensagem',
                    extra={
                        'event': 'evolution_send_rejected',
                        'status_code': resp.status_code,
                        'phone': phone,
                    },
                )
                return False
        except Exception as exc:
            logger.warning(
                'Erro de rede ao enviar mensagem na Evolution API',
                extra={'event': 'evolution_send_error', 'phone': phone, 'error': str(exc)},
            )
            return False

    async def send_hot_lead_alert(
        self,
        *,
        alert_phone: str,
        company_name: str,
        lead_phone: str,
        summary: str,
    ) -> bool:
        """Notify the owner's personal WhatsApp immediately when AI detects a hot lead."""
        if not alert_phone.strip():
            return False
        clean_alert = ''.join(ch for ch in alert_phone if ch.isdigit())
        message = (
            f'🔥 *LEAD QUENTE NO GARIMPO*\n\n'
            f'*Empresa:* {company_name}\n'
            f'*WhatsApp:* https://wa.me/{lead_phone}\n'
            f'*Resumo da IA:* {summary}\n\n'
            f'A IA foi pausada automaticamente para você assumir.'
        )
        return await self.send_text_message(clean_alert, message)

    async def send_wrong_channel_alert(
        self,
        *,
        alert_phone: str,
        company_name: str,
        lead_phone: str,
        summary: str,
        alternative_channel: str | None = None,
    ) -> bool:
        """Notify the owner's personal WhatsApp when a business says this number is not for commercial demands."""
        if not alert_phone.strip():
            return False
        clean_alert = ''.join(ch for ch in alert_phone if ch.isdigit())
        alt_line = (
            f'*Canal alternativo:* {alternative_channel}\n'
            if alternative_channel and alternative_channel.lower() != 'não informado'
            else ''
        )
        message = (
            f'⚠️ *CANAL RESTRITO / RECEPÇÃO — GARIMPO*\n\n'
            f'*Empresa:* {company_name}\n'
            f'*WhatsApp:* https://wa.me/{lead_phone}\n'
            f'*Aviso detectado:* {summary}\n'
            f'{alt_line}\n'
            f'A IA foi pausada automaticamente para não insistir nesse canal.'
        )
        return await self.send_text_message(clean_alert, message)

    async def ensure_webhook(
        self, webhook_url: str = 'http://api:8000/api/v1/webhooks/evolution'
    ) -> bool:
        """Ensure Evolution API instance forwards inbound WhatsApp messages to FastAPI."""
        url = f'{self.base_url}/webhook/set/{self.instance}'
        webhook_cfg: dict[str, object] = {
            'enabled': True,
            'url': webhook_url,
            'webhookByEvents': False,
            'webhookBase64': False,
            'events': ['MESSAGES_UPSERT'],
        }
        if self.webhook_secret:
            webhook_cfg['headers'] = {'x-webhook-secret': self.webhook_secret}
        payload = {'webhook': webhook_cfg}
        try:
            async with self._client(timeout=8.0) as client:
                resp = await client.post(
                    url, headers=self._headers(), json=payload, timeout=8.0
                )
                return resp.status_code in (200, 201)
        except Exception:
            return False

    async def fetch_recent_messages(self, limit: int = 300) -> list[dict]:
        """Fetch recent WhatsApp message records from Evolution API across paginated pages."""
        url = f'{self.base_url}/chat/findMessages/{self.instance}'
        collected: list[dict] = []
        page_size = 50
        max_pages = max(1, (limit + page_size - 1) // page_size)

        try:
            async with self._client(timeout=15.0) as client:
                for page in range(1, max_pages + 1):
                    resp = await client.post(
                        url,
                        headers=self._headers(),
                        json={'limit': page_size, 'page': page},
                        timeout=15.0,
                    )
                    if resp.status_code != 200:
                        break
                    data = resp.json()
                    if isinstance(data, dict):
                        records = data.get('messages', {}).get('records', [])
                    elif isinstance(data, list):
                        records = data
                    else:
                        records = []

                    if not records:
                        break
                    collected.extend(records)
                    if len(records) < page_size or len(collected) >= limit:
                        break
        except Exception:
            pass

        return collected[:limit]
