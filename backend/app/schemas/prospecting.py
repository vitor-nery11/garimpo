from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.lead import SiteDiagnostic

LeadTemperature = Literal['quente', 'morno', 'frio']
BusinessStatus = Literal['active', 'closed']


class ProspectingSearchRequest(BaseModel):
    city: str = Field(..., min_length=2, max_length=120)
    niche: str = Field(..., min_length=2, max_length=120)
    limit: int = Field(default=15, ge=1, le=60)
    only_hot: bool = False
    audit_websites: bool = False


class ProspectingCandidateOut(BaseModel):
    id: str
    company_name: str
    niche: str
    city: str
    neighborhood: str
    phone: str
    website_url: str | None = None
    instagram_handle: str | None = None
    maps_url: str | None = None
    diagnostic: SiteDiagnostic
    rating: float | None = None
    reviews_count: int | None = None
    has_whatsapp: bool = True
    already_queued: bool = False
    is_mobile_phone: bool = True
    is_free_site: bool = False
    weak_site: bool = False
    site_issues: list[str] = Field(default_factory=list)
    business_status: BusinessStatus = 'active'
    lead_score: int = Field(default=50, ge=0, le=100)
    temperature: LeadTemperature = 'morno'
    score_reasons: list[str] = Field(default_factory=list)


class DismissedProspectCreate(BaseModel):
    phone: str = Field(..., min_length=8, max_length=32)
    company_name: str = Field(..., min_length=1, max_length=255)
    reason: str = Field(default='', max_length=120)


class DismissedProspectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    phone: str
    company_name: str
    reason: str
    created_at: datetime


class BatchQueueCandidate(BaseModel):
    company_name: str = Field(..., min_length=1, max_length=255)
    niche: str = Field(..., min_length=1, max_length=120)
    city: str = Field(..., min_length=1, max_length=120)
    neighborhood: str = Field(default='', max_length=120)
    phone: str = Field(..., min_length=8, max_length=32)
    website_url: str | None = None
    instagram_handle: str | None = None
    diagnostic: SiteDiagnostic
    rating: float | None = None
    reviews_count: int | None = None


class BatchQueueRequest(BaseModel):
    candidates: list[BatchQueueCandidate] = Field(..., min_length=1)


class BatchQueueResponse(BaseModel):
    enqueued_count: int
    skipped_duplicates: int
    lead_ids: list[str]


ProspectingJobStatus = Literal['pending', 'running', 'completed', 'failed']


class ProspectingJobOut(BaseModel):
    job_id: str
    status: ProspectingJobStatus
    progress: int = Field(default=0, ge=0, le=100)
    step: str = ''
    message: str = ''
    total_found: int = 0
    results: list[ProspectingCandidateOut] = Field(default_factory=list)
    error: str | None = None
