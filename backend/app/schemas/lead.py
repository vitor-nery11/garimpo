from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SiteDiagnostic = Literal['sem_site', 'so_instagram', 'possui_site']
FunnelStage = Literal[
    'na_fila',
    'abordado',
    'em_conversa_ia',
    'assumir_conversa',
    'proposta_fechado',
    'sem_interesse',
]
MessageSender = Literal['lead', 'ai', 'user']


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sender: MessageSender
    text: str
    created_at: datetime


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    company_name: str
    niche: str
    city: str
    neighborhood: str
    phone: str
    website_url: str | None = None
    instagram_handle: str | None = None
    diagnostic: SiteDiagnostic
    stage: FunnelStage
    ai_active: bool
    handoff_summary: str | None = None
    dispatch_error: str | None = None
    dispatch_attempts: int = 0
    followup_count: int = 0
    last_followup_at: datetime | None = None
    next_followup_at: datetime | None = None
    meeting_scheduled: bool = False
    meeting_at: datetime | None = None
    deal_closed: bool = False
    deal_value: float | None = None
    rating: float | None = None
    reviews_count: int | None = None
    last_message_at: datetime | None = None
    created_at: datetime
    messages: list[MessageOut] = Field(default_factory=list)


class LeadStageUpdate(BaseModel):
    stage: FunnelStage


class LeadAiToggle(BaseModel):
    ai_active: bool


class LeadCommercialUpdate(BaseModel):
    meeting_scheduled: bool | None = None
    meeting_at: datetime | None = None
    deal_closed: bool | None = None
    deal_value: float | None = Field(default=None, ge=0)
    next_followup_at: datetime | None = None


class ManualMessageCreate(BaseModel):
    text: str = Field(..., min_length=1, max_length=4096)


class WorkerStatusOut(BaseModel):
    running: bool
    within_business_hours: bool
    whatsapp_connected: bool
    next_dispatch_seconds: int
    queue_size: int
    followup_running: bool = False
    next_followup_seconds: int = 0
    followup_queue_size: int = 0


class DailyMetricsOut(BaseModel):
    leads_extracted_today: int
    leads_captured_today: int = 0
    total_leads: int = 0
    contacted_leads_count: int = 0
    uncontacted_leads_count: int = 0
    messages_sent_today: int
    replies_received_today: int
    replied_leads_count: int = 0
    human_replied_leads_count: int = 0
    bot_only_leads_count: int = 0
    response_rate: int
    overall_response_rate: int = 0
    human_response_rate: int = 0
    hot_leads_count: int
    transferred_to_human_count: int = 0
    qualified_leads_count: int = 0
    proposal_leads_count: int = 0
    meetings_scheduled_count: int = 0
    closed_deals_count: int = 0
    total_revenue: float = 0.0


class IntegrationErrorsOut(BaseModel):
    ai_errors_today: int = 0
    evolution_errors_today: int = 0
    failed_dispatches_count: int = 0


class DashboardOut(BaseModel):
    worker: WorkerStatusOut
    metrics: DailyMetricsOut
    hot_leads: list[LeadOut]
    stage_counts: dict[str, int]
    errors: IntegrationErrorsOut = Field(default_factory=IntegrationErrorsOut)
