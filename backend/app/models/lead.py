import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Lead(Base):
    __tablename__ = 'leads'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    niche: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    neighborhood: Mapped[str] = mapped_column(String(120), nullable=False, default='')
    phone: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    instagram_handle: Mapped[str | None] = mapped_column(String(120), nullable=True)
    diagnostic: Mapped[str] = mapped_column(String(32), nullable=False, default='sem_site')
    target_service: Mapped[str] = mapped_column(
        String(40), nullable=False, default='geral', server_default='geral'
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default='na_fila', index=True)
    ai_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    handoff_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    dispatch_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dispatch_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    followup_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_followup_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_followup_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    meeting_scheduled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    meeting_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deal_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deal_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    reviews_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    messages: Mapped[list['Message']] = relationship(
        'Message',
        back_populates='lead',
        cascade='all, delete-orphan',
        order_by='Message.created_at.asc()',
    )


class Message(Base):
    __tablename__ = 'messages'
    __table_args__ = (
        Index('ix_messages_lead_id_created_at', 'lead_id', 'created_at'),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    lead_id: Mapped[str] = mapped_column(
        String(36), ForeignKey('leads.id', ondelete='CASCADE'), nullable=False, index=True
    )
    sender: Mapped[str] = mapped_column(String(16), nullable=False)  # 'lead' | 'ai' | 'user'
    text: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    lead: Mapped['Lead'] = relationship('Lead', back_populates='messages')


class BrainSettings(Base):
    __tablename__ = 'brain_settings'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    persona_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    problem_solved: Mapped[str] = mapped_column(Text, nullable=False)
    common_objections: Mapped[str] = mapped_column(Text, nullable=False)
    handoff_triggers: Mapped[str] = mapped_column(Text, nullable=False)
    templates: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    allowed_start_time: Mapped[str] = mapped_column(String(10), nullable=False, default='08:30')
    allowed_end_time: Mapped[str] = mapped_column(String(10), nullable=False, default='18:00')
    max_daily_messages: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    min_interval_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    max_interval_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=240)
    followup_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    followup_next_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    followup_delay_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    max_followups: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    followup_auto_no_interest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    followup_cadence_days: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=list
    )
    followup_daily_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    followup_window_start: Mapped[str] = mapped_column(String(10), nullable=False, default='')
    followup_window_end: Mapped[str] = mapped_column(String(10), nullable=False, default='')
    followup_ai_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    followup_templates: Mapped[list[dict[str, str]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ConnectionSettings(Base):
    __tablename__ = 'connection_settings'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    alert_phone: Mapped[str] = mapped_column(String(32), nullable=False, default='')
    search_provider: Mapped[str] = mapped_column(String(32), nullable=False, default='google_places')
    search_api_key: Mapped[str] = mapped_column(String(255), nullable=False, default='')
    ai_provider: Mapped[str] = mapped_column(String(32), nullable=False, default='openai')
    ai_api_key: Mapped[str] = mapped_column(String(255), nullable=False, default='')
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class DismissedProspect(Base):
    __tablename__ = 'dismissed_prospects'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str] = mapped_column(String(120), nullable=False, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ProspectingRun(Base):
    __tablename__ = 'prospecting_runs'
    __table_args__ = (
        Index('ix_prospecting_runs_city_niche', 'city_norm', 'niche_norm'),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    niche: Mapped[str] = mapped_column(String(120), nullable=False)
    city_norm: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    niche_norm: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    requested_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    only_hot: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_contacted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exhausted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
