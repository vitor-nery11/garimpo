import asyncio
import json
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.api.deps import get_redis_service
from app.services.redis_service import EVENTS_CHANNEL, RedisService

router = APIRouter(prefix='/events', tags=['Tempo Real (SSE)'])


@router.get('/stream')
async def stream_events(
    request: Request,
    redis_service: RedisService = Depends(get_redis_service),
) -> StreamingResponse:
    """Server-Sent Events stream backed by Redis Pub/Sub."""

    async def event_generator():
        pubsub = redis_service.client.pubsub()
        await pubsub.subscribe(EVENTS_CHANNEL)
        last_heartbeat = time.monotonic()
        try:
            hello = json.dumps({'type': 'connected', 'ts': time.time(), 'data': {}})
            yield f'data: {hello}\n\n'

            while True:
                if await request.is_disconnected():
                    break

                try:
                    msg = await pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=1.0
                    )
                except Exception:
                    await asyncio.sleep(1.0)
                    continue

                if msg and msg.get('type') == 'message':
                    raw_data = msg.get('data')
                    if isinstance(raw_data, bytes):
                        raw_data = raw_data.decode('utf-8', errors='ignore')
                    if raw_data:
                        yield f'data: {raw_data}\n\n'
                        last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 20.0:
                    yield ': heartbeat\n\n'
                    last_heartbeat = time.monotonic()
        finally:
            try:
                await pubsub.unsubscribe(EVENTS_CHANNEL)
                await pubsub.aclose()
            except Exception:
                pass

    return StreamingResponse(
        event_generator(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no',
        },
    )
