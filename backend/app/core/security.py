import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from fastapi import HTTPException, Request, status

from app.core.config import Settings, get_settings

MASK_MARKER = '••••'
_EPHEMERAL_FALLBACK_SECRET = secrets.token_urlsafe(32)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _b64url_decode(data: str) -> bytes:
    padding = '=' * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _signing_secret(settings: Settings) -> bytes:
    raw = settings.auth_secret_key or settings.auth_password or _EPHEMERAL_FALLBACK_SECRET
    return hashlib.sha256(f'garimpo-jwt:{raw}'.encode('utf-8')).digest()


def is_auth_enabled(settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    return bool((cfg.auth_password or '').strip())


def mask_secret(value: str | None) -> str:
    """Mask sensitive API keys before returning them to the browser."""
    raw = (value or '').strip()
    if not raw:
        return ''
    if MASK_MARKER in raw:
        return raw
    if len(raw) <= 8:
        return MASK_MARKER
    return f'{raw[:4]}{MASK_MARKER}{raw[-4:]}'


def is_masked_secret(value: str | None) -> bool:
    return MASK_MARKER in (value or '')


def verify_credentials(username: str, password: str, settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    if not is_auth_enabled(cfg):
        return True
    expected_user = (cfg.auth_username or 'admin').strip()
    expected_pass = (cfg.auth_password or '').strip()
    return hmac.compare_digest(username.strip(), expected_user) and hmac.compare_digest(
        password, expected_pass
    )


def create_access_token(
    subject: str,
    *,
    settings: Settings | None = None,
    ttl_hours: int | None = None,
) -> tuple[str, int]:
    cfg = settings or get_settings()
    ttl_sec = max(300, int((ttl_hours or cfg.auth_token_ttl_hours) * 3600))
    now = int(time.time())
    header = {'alg': 'HS256', 'typ': 'JWT'}
    payload = {'sub': subject, 'iat': now, 'exp': now + ttl_sec}
    segments = (
        _b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8')),
        _b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8')),
    )
    signing_input = f'{segments[0]}.{segments[1]}'.encode('ascii')
    sig = hmac.new(_signing_secret(cfg), signing_input, hashlib.sha256).digest()
    token = f'{segments[0]}.{segments[1]}.{_b64url_encode(sig)}'
    return token, ttl_sec


def verify_access_token(token: str, settings: Settings | None = None) -> dict[str, Any] | None:
    cfg = settings or get_settings()
    parts = (token or '').strip().split('.')
    if len(parts) != 3:
        return None
    signing_input = f'{parts[0]}.{parts[1]}'.encode('ascii')
    expected_sig = hmac.new(_signing_secret(cfg), signing_input, hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(parts[2])
        if not hmac.compare_digest(provided_sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(parts[1]).decode('utf-8'))
    except Exception:
        return None

    exp = payload.get('exp')
    if not isinstance(exp, int) or exp < int(time.time()):
        return None
    return payload


def extract_bearer_token(request: Request) -> str | None:
    auth_header = request.headers.get('authorization', '')
    if auth_header.lower().startswith('bearer '):
        return auth_header[7:].strip()
    # EventSource (SSE) cannot send custom Authorization headers
    query_token = request.query_params.get('token', '').strip()
    return query_token or None


async def require_auth(request: Request) -> str:
    """Protect API endpoints when AUTH_PASSWORD is configured."""
    cfg = get_settings()
    if not is_auth_enabled(cfg):
        return 'anonymous'

    token = extract_bearer_token(request)
    payload = verify_access_token(token, cfg) if token else None
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Autenticação necessária.',
            headers={'WWW-Authenticate': 'Bearer'},
        )
    return str(payload.get('sub') or cfg.auth_username)


async def verify_webhook_secret(request: Request) -> None:
    """Validate Evolution API webhook secret when EVOLUTION_WEBHOOK_SECRET is configured."""
    cfg = get_settings()
    expected = (cfg.evolution_webhook_secret or '').strip()
    if not expected:
        return

    provided = (
        request.headers.get('x-webhook-secret')
        or request.headers.get('x-garimpo-webhook-secret')
        or request.headers.get('apikey')
        or request.query_params.get('secret')
        or ''
    ).strip()

    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Assinatura do webhook inválida.',
        )
