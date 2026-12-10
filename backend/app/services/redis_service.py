import hashlib
import json
import time
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import redis.asyncio as redis

from app.core.config import get_settings

DISPATCH_QUEUE_KEY = 'garimpo:dispatch_queue'
FOLLOWUP_QUEUE_KEY = 'garimpo:followup_queue'
WORKER_RUNNING_KEY = 'garimpo:worker:running'
FOLLOWUP_WORKER_RUNNING_KEY = 'garimpo:worker:followup_running'
NEXT_DISPATCH_AT_KEY = 'garimpo:worker:next_dispatch_at'
NEXT_FOLLOWUP_AT_KEY = 'garimpo:worker:next_followup_at'
DEBOUNCE_PENDING_SET = 'garimpo:debounce:pending_leads'
DEBOUNCE_BUFFER_PREFIX = 'garimpo:debounce:buffer:'
DEBOUNCE_UNTIL_PREFIX = 'garimpo:debounce:until:'
DEBOUNCE_FIRST_AT_PREFIX = 'garimpo:debounce:first_at:'
LOCK_PREFIX = 'garimpo:lock:lead:'
OUTGOING_MARKER_PREFIX = 'garimpo:outgoing:'
WA_STATUS_CACHE_KEY = 'garimpo:cache:wa_status'
EVENTS_CHANNEL = 'garimpo:events'
PROSPECTING_JOB_PREFIX = 'garimpo:prospecting:job:'
CIRCUIT_FAILURES_KEY = 'garimpo:circuit:evo_failures'
LAST_GLOBAL_SEND_AT_KEY = 'garimpo:anti_ban:last_global_send_at'
BATCH_SENT_COUNT_KEY = 'garimpo:anti_ban:batch_sent_count'

INCOMPLETE_TRAILING_WORDS = (
    'mas',
    'porém',
    'porem',
    'porque',
    'pq',
    'que',
    'e',
    'ou',
    'tipo',
    'então',
    'entao',
    'pra',
    'para',
    'com',
    'de',
    'do',
    'da',
    'no',
    'na',
    'sobre',
    'tipo',
    'assim',
)


def compute_adaptive_debounce(
    text: str,
    *,
    burst_count: int = 1,
    base_seconds: int = 16,
) -> int:
    """Extend debounce slightly when the user is sending fragmented bubbles or mid-thought text."""
    cleaned = (text or '').strip()
    lower = cleaned.lower()
    words = lower.split()
    last_word = words[-1].rstrip('.,;:!?') if words else ''

    looks_incomplete = (
        cleaned.endswith(('...', ',', ':', ';', '-'))
        or last_word in INCOMPLETE_TRAILING_WORDS
        or (len(cleaned) < 28 and not cleaned.endswith(('?', '!', '.')))
    )

    if looks_incomplete:
        return base_seconds + 8
    if burst_count >= 2:
        return base_seconds + 6
    return base_seconds


class RedisService:
    """Short-term memory for dispatch queue, message debounce, and distributed locks."""

    def __init__(self, client: redis.Redis):
        self.client = client

    @classmethod
    def from_settings(cls) -> 'RedisService':
        settings = get_settings()
        client = redis.from_url(settings.redis_url, decode_responses=True)
        return cls(client)

    async def close(self) -> None:
        await self.client.aclose()

    # ------------------------------------------------------------------
    # 1. Fila de disparos (FIFO via LPUSH / RPOP)
    # ------------------------------------------------------------------
    async def enqueue_lead(self, lead_id: str) -> None:
        await self.client.lpush(DISPATCH_QUEUE_KEY, lead_id)

    async def dequeue_lead(self) -> str | None:
        return await self.client.rpop(DISPATCH_QUEUE_KEY)

    async def queue_size(self) -> int:
        return int(await self.client.llen(DISPATCH_QUEUE_KEY))

    async def queued_lead_ids(self) -> set[str]:
        items = await self.client.lrange(DISPATCH_QUEUE_KEY, 0, -1)
        return set(items or [])

    # ------------------------------------------------------------------
    # 1b. Fila de Follow-up / Reenvio (FIFO via LPUSH / RPOP)
    # ------------------------------------------------------------------
    async def enqueue_followup(self, lead_id: str) -> None:
        existing = await self.followup_queue_ids()
        if lead_id not in existing:
            await self.client.lpush(FOLLOWUP_QUEUE_KEY, lead_id)

    async def dequeue_followup(self) -> str | None:
        return await self.client.rpop(FOLLOWUP_QUEUE_KEY)

    async def followup_queue_ids(self) -> set[str]:
        items = await self.client.lrange(FOLLOWUP_QUEUE_KEY, 0, -1)
        return set(items or [])

    async def followup_queue_size(self) -> int:
        return int(await self.client.llen(FOLLOWUP_QUEUE_KEY))

    # ------------------------------------------------------------------
    # Worker state & countdown
    # ------------------------------------------------------------------
    async def is_worker_running(self) -> bool:
        val = await self.client.get(WORKER_RUNNING_KEY)
        if val is None:
            return True
        return val == '1'

    async def set_worker_running(self, running: bool) -> None:
        await self.client.set(WORKER_RUNNING_KEY, '1' if running else '0')

    async def is_followup_worker_running(self) -> bool:
        val = await self.client.get(FOLLOWUP_WORKER_RUNNING_KEY)
        if val is None:
            return await self.is_worker_running()
        return val == '1'

    async def set_followup_worker_running(self, running: bool) -> None:
        await self.client.set(FOLLOWUP_WORKER_RUNNING_KEY, '1' if running else '0')

    async def set_next_dispatch_at(self, epoch_seconds: float) -> None:
        await self.client.set(NEXT_DISPATCH_AT_KEY, str(epoch_seconds))

    async def get_next_dispatch_seconds(self) -> int:
        val = await self.client.get(NEXT_DISPATCH_AT_KEY)
        if not val:
            return 0
        remaining = int(float(val) - time.time())
        return max(0, remaining)

    async def set_next_followup_at(self, epoch_seconds: float) -> None:
        await self.client.set(NEXT_FOLLOWUP_AT_KEY, str(epoch_seconds))

    async def get_next_followup_seconds(self) -> int:
        val = await self.client.get(NEXT_FOLLOWUP_AT_KEY)
        if not val:
            return 0
        remaining = int(float(val) - time.time())
        return max(0, remaining)

    # ------------------------------------------------------------------
    # Daily stats counters
    # ------------------------------------------------------------------
    def _today_key(self, metric: str, tz_name: str = 'America/Sao_Paulo') -> str:
        today = datetime.now(ZoneInfo(tz_name)).strftime('%Y-%m-%d')
        return f'garimpo:stats:{metric}:{today}'

    async def increment_daily_stat(self, metric: str, amount: int = 1) -> int:
        key = self._today_key(metric)
        val = await self.client.incrby(key, amount)
        await self.client.expire(key, 60 * 60 * 48)
        return int(val)

    async def get_daily_stat(self, metric: str) -> int:
        val = await self.client.get(self._today_key(metric))
        return int(val) if val else 0

    # ------------------------------------------------------------------
    # 2. Adaptive Debounce (grouping fragmented WhatsApp bursts)
    # ------------------------------------------------------------------
    async def push_debounce_message(
        self,
        lead_id: str,
        text: str,
        debounce_seconds: int = 16,
        max_wait_seconds: int = 60,
        adaptive: bool = True,
    ) -> int:
        now = time.time()
        buffer_key = f'{DEBOUNCE_BUFFER_PREFIX}{lead_id}'
        until_key = f'{DEBOUNCE_UNTIL_PREFIX}{lead_id}'
        first_at_key = f'{DEBOUNCE_FIRST_AT_PREFIX}{lead_id}'

        existing_count = int(await self.client.llen(buffer_key))
        burst_count = existing_count + 1
        effective_wait = (
            compute_adaptive_debounce(
                text, burst_count=burst_count, base_seconds=debounce_seconds
            )
            if adaptive
            else debounce_seconds
        )

        first_at_raw = await self.client.get(first_at_key)
        first_at = float(first_at_raw) if first_at_raw is not None else now
        until = min(now + effective_wait, first_at + max(effective_wait, max_wait_seconds))

        pipe = self.client.pipeline()
        pipe.rpush(buffer_key, text)
        if first_at_raw is None:
            pipe.set(first_at_key, str(first_at), ex=max_wait_seconds + 120)
        pipe.set(until_key, str(until))
        pipe.sadd(DEBOUNCE_PENDING_SET, lead_id)
        await pipe.execute()
        return max(1, int(round(until - now)))

    async def has_pending_debounce(self, lead_id: str) -> bool:
        return int(await self.client.llen(f'{DEBOUNCE_BUFFER_PREFIX}{lead_id}')) > 0

    async def get_ready_debounce_lead_ids(self) -> list[str]:
        lead_ids = await self.client.smembers(DEBOUNCE_PENDING_SET)
        if not lead_ids:
            return []

        now = time.time()
        ready: list[str] = []
        for lead_id in lead_ids:
            until_raw = await self.client.get(f'{DEBOUNCE_UNTIL_PREFIX}{lead_id}')
            if until_raw is None or float(until_raw) <= now:
                ready.append(lead_id)
        return ready

    async def pop_debounce_messages(self, lead_id: str) -> list[str]:
        buffer_key = f'{DEBOUNCE_BUFFER_PREFIX}{lead_id}'
        until_key = f'{DEBOUNCE_UNTIL_PREFIX}{lead_id}'
        first_at_key = f'{DEBOUNCE_FIRST_AT_PREFIX}{lead_id}'
        pipe = self.client.pipeline()
        pipe.lrange(buffer_key, 0, -1)
        pipe.delete(buffer_key, until_key, first_at_key)
        pipe.srem(DEBOUNCE_PENDING_SET, lead_id)
        results = await pipe.execute()
        messages: list[str] = results[0] or []
        return messages

    # ------------------------------------------------------------------
    # 3. Trava de concorrência (Distributed Lock per lead)
    # ------------------------------------------------------------------
    async def acquire_lead_lock(self, lead_id: str, ttl_seconds: int = 30) -> str | None:
        token = str(uuid.uuid4())
        acquired = await self.client.set(
            f'{LOCK_PREFIX}{lead_id}', token, nx=True, ex=ttl_seconds
        )
        return token if acquired else None

    async def release_lead_lock(self, lead_id: str, token: str) -> None:
        key = f'{LOCK_PREFIX}{lead_id}'
        current = await self.client.get(key)
        if current == token:
            await self.client.delete(key)

    # ------------------------------------------------------------------
    # 4. Marcador de mensagens enviadas pela plataforma (evita race condition com webhook fromMe)
    # ------------------------------------------------------------------
    def _outgoing_key(self, lead_id: str, text: str) -> str:
        digest = hashlib.sha256(f'{lead_id}:{text.strip()}'.encode('utf-8')).hexdigest()[:24]
        return f'{OUTGOING_MARKER_PREFIX}{digest}'

    async def mark_outgoing_message(
        self, lead_id: str, text: str, ttl_seconds: int = 120
    ) -> None:
        await self.client.set(self._outgoing_key(lead_id, text), '1', ex=ttl_seconds)

    async def is_marked_outgoing(self, lead_id: str, text: str) -> bool:
        return bool(await self.client.exists(self._outgoing_key(lead_id, text)))

    # ------------------------------------------------------------------
    # 5. Cache de status WhatsApp (evita martelar Evolution API no polling)
    # ------------------------------------------------------------------
    async def get_cached_wa_status(self) -> dict[str, Any] | None:
        raw = await self.client.get(WA_STATUS_CACHE_KEY)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    async def set_cached_wa_status(self, data: dict[str, Any], ttl_seconds: int = 15) -> None:
        await self.client.set(
            WA_STATUS_CACHE_KEY, json.dumps(data, ensure_ascii=False), ex=ttl_seconds
        )

    async def invalidate_wa_status_cache(self) -> None:
        await self.client.delete(WA_STATUS_CACHE_KEY)

    # ------------------------------------------------------------------
    # 6. Eventos em tempo real (Redis Pub/Sub -> SSE)
    # ------------------------------------------------------------------
    async def publish_event(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        message = json.dumps(
            {
                'type': event_type,
                'ts': time.time(),
                'data': payload or {},
            },
            ensure_ascii=False,
        )
        try:
            await self.client.publish(EVENTS_CHANNEL, message)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 7. Jobs assíncronos de prospecção (estado e progresso)
    # ------------------------------------------------------------------
    async def set_prospecting_job(
        self, job_id: str, data: dict[str, Any], ttl_seconds: int = 3600
    ) -> None:
        await self.client.set(
            f'{PROSPECTING_JOB_PREFIX}{job_id}',
            json.dumps(data, ensure_ascii=False, default=str),
            ex=ttl_seconds,
        )

    async def get_prospecting_job(self, job_id: str) -> dict[str, Any] | None:
        raw = await self.client.get(f'{PROSPECTING_JOB_PREFIX}{job_id}')
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    # ------------------------------------------------------------------
    # 8. Blindagem Anti-Ban (Circuit Breaker, espaçamento global e cooldown)
    # ------------------------------------------------------------------
    async def record_circuit_failure(self, ttl_seconds: int = 600) -> int:
        val = int(await self.client.incr(CIRCUIT_FAILURES_KEY))
        await self.client.expire(CIRCUIT_FAILURES_KEY, ttl_seconds)
        return val

    async def reset_circuit_failures(self) -> None:
        await self.client.delete(CIRCUIT_FAILURES_KEY)

    async def record_global_send(self) -> None:
        await self.client.set(LAST_GLOBAL_SEND_AT_KEY, str(time.time()), ex=3600)

    async def seconds_until_global_send_allowed(self, min_gap_seconds: int = 45) -> int:
        raw = await self.client.get(LAST_GLOBAL_SEND_AT_KEY)
        if not raw:
            return 0
        try:
            elapsed = time.time() - float(raw)
            remaining = int(min_gap_seconds - elapsed)
            return max(0, remaining)
        except Exception:
            return 0

    async def increment_batch_send_count(self) -> int:
        val = int(await self.client.incr(BATCH_SENT_COUNT_KEY))
        await self.client.expire(BATCH_SENT_COUNT_KEY, 60 * 60 * 6)
        return val

    async def reset_batch_send_count(self) -> None:
        await self.client.delete(BATCH_SENT_COUNT_KEY)

