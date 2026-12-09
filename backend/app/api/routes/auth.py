from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    extract_bearer_token,
    is_auth_enabled,
    verify_access_token,
    verify_credentials,
)

router = APIRouter(prefix='/auth', tags=['Autenticação'])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=255)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = 'bearer'
    username: str
    expires_in: int


class AuthStatusResponse(BaseModel):
    auth_required: bool
    authenticated: bool
    username: str | None = None


@router.get('/status', response_model=AuthStatusResponse)
async def auth_status(request: Request) -> AuthStatusResponse:
    settings = get_settings()
    required = is_auth_enabled(settings)
    if not required:
        return AuthStatusResponse(
            auth_required=False,
            authenticated=True,
            username=settings.auth_username,
        )

    token = extract_bearer_token(request)
    payload = verify_access_token(token, settings) if token else None
    if payload is None:
        return AuthStatusResponse(auth_required=True, authenticated=False, username=None)
    return AuthStatusResponse(
        auth_required=True,
        authenticated=True,
        username=str(payload.get('sub') or settings.auth_username),
    )


@router.post('/login', response_model=LoginResponse)
async def login(payload: LoginRequest) -> LoginResponse:
    settings = get_settings()
    if not verify_credentials(payload.username, payload.password, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Usuário ou senha inválidos.',
        )
    token, expires_in = create_access_token(payload.username.strip(), settings=settings)
    return LoginResponse(
        access_token=token,
        username=payload.username.strip(),
        expires_in=expires_in,
    )
