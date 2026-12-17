from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.lead import FunnelStage, SiteDiagnostic
from app.schemas.settings import MessageTemplateSchema

SilenceReason = Literal['sem_resposta', 'so_bot', 'sumiu_conversa']
FollowupStatus = Literal['ready', 'waiting', 'queued', 'completed']


class FollowupSettingsSchema(BaseModel):
    followup_enabled: bool = False
    followup_next_day: bool = True
    followup_delay_hours: int = Field(default=24, ge=4, le=168)
    max_followups: int = Field(default=2, ge=1, le=5)
    followup_auto_no_interest: bool = False
    followup_cadence_days: list[int] = Field(default_factory=list)
    followup_daily_quota: int = Field(default=0, ge=0, le=100)
    followup_window_start: str = ''
    followup_window_end: str = ''
    followup_ai_enabled: bool = True
    followup_templates: list[MessageTemplateSchema] = Field(default_factory=list)


class FollowupCandidateOut(BaseModel):
    lead_id: str
    company_name: str
    niche: str
    city: str
    phone: str
    diagnostic: SiteDiagnostic
    stage: FunnelStage
    silence_reason: SilenceReason
    status: FollowupStatus
    followup_count: int
    max_followups: int
    next_step: int
    hours_since_last_outbound: float
    last_outbound_at: datetime
    last_followup_at: datetime | None = None
    next_followup_at: datetime | None = None
    is_scheduled: bool = False
    last_message_text: str
    preview_message: str


class FollowupOverviewOut(BaseModel):
    settings: FollowupSettingsSchema
    ready_count: int
    waiting_count: int
    queued_count: int
    completed_count: int
    scheduled_count: int = 0
    recovered_count: int = 0
    recovery_rate: int = 0
    followups_sent_today: int = 0
    candidates: list[FollowupCandidateOut] = Field(default_factory=list)


class FollowupBatchRequest(BaseModel):
    lead_ids: list[str] = Field(..., min_length=1)


class FollowupBatchResponse(BaseModel):
    enqueued_count: int
    skipped_count: int
    lead_ids: list[str]


class FollowupSendNowRequest(BaseModel):
    custom_text: str | None = Field(default=None, max_length=2000)


class FollowupSendNowResponse(BaseModel):
    sent: bool
    lead_id: str
    followup_count: int
    message_text: str


class FollowupScheduleRequest(BaseModel):
    next_followup_at: datetime | None = None


class FollowupAiDraftResponse(BaseModel):
    lead_id: str
    message_text: str
    provider_used: str
    model_used: str
