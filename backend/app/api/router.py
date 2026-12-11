from fastapi import APIRouter, Depends

from app.api.routes import (
    auth,
    dashboard,
    events,
    followups,
    knowledge,
    leads,
    prospecting,
    settings,
    webhooks,
)
from app.core.security import require_auth

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(webhooks.router)

protected = [Depends(require_auth)]
api_router.include_router(dashboard.router, dependencies=protected)
api_router.include_router(prospecting.router, dependencies=protected)
api_router.include_router(leads.router, dependencies=protected)
api_router.include_router(followups.router, dependencies=protected)
api_router.include_router(knowledge.router, dependencies=protected)
api_router.include_router(settings.router, dependencies=protected)
api_router.include_router(events.router, dependencies=protected)
