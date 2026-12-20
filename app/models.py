"""SQLAlchemy 2.x SQLite schema for leads and audit events."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class LeadStage(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    REPLIED = "replied"
    INTERESTED = "interested"
    PROTOTYPE_SENT = "prototype_sent"
    WON = "won"
    LOST = "lost"


class ExtractionStatus(StrEnum):
    OK = "ok"
    FAILED_FALLBACK = "failed_fallback"
    NEEDS_REVIEW = "needs_review"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    EDITED_APPROVED = "edited_approved"
    SKIPPED = "skipped"


ACTIVE_STAGES: tuple[str, ...] = (
    LeadStage.NEW.value,
    LeadStage.CONTACTED.value,
    LeadStage.REPLIED.value,
    LeadStage.INTERESTED.value,
    LeadStage.PROTOTYPE_SENT.value,
)


class Base(DeclarativeBase):
    pass


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    business_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    normalized_phone: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    raw_message: Mapped[str] = mapped_column(Text, nullable=False)

    business_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    need: Mapped[str | None] = mapped_column(String(80), nullable=True)
    budget_signal: Mapped[str | None] = mapped_column(String(40), nullable=True)
    urgency: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_next_step: Mapped[str | None] = mapped_column(Text, nullable=True)

    low_info_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    extraction_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ExtractionStatus.NEEDS_REVIEW.value
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default=LeadStage.NEW.value, index=True)

    draft_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ApprovalStatus.PENDING.value
    )

    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_contact_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    events: Mapped[list[Event]] = relationship(
        back_populates="lead",
        cascade="all, delete-orphan",
        order_by="Event.id.asc()",
    )

    def to_dict(self, include_events: bool = False) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "business_name": self.business_name,
            "phone": self.phone,
            "normalized_phone": self.normalized_phone,
            "raw_message": self.raw_message,
            "business_type": self.business_type,
            "need": self.need,
            "budget_signal": self.budget_signal,
            "urgency": self.urgency,
            "summary": self.summary,
            "suggested_next_step": self.suggested_next_step,
            "low_info_flag": self.low_info_flag,
            "extraction_status": self.extraction_status,
            "stage": self.stage,
            "draft_reply": self.draft_reply,
            "approved_reply": self.approved_reply,
            "approval_status": self.approval_status,
            "duplicate_count": self.duplicate_count,
            "created_at_utc": _iso_utc(self.created_at_utc),
            "last_contact_utc": _iso_utc(self.last_contact_utc) if self.last_contact_utc else None,
            "updated_at_utc": _iso_utc(self.updated_at_utc),
        }
        if include_events:
            data["events"] = [event.to_dict() for event in self.events]
        return data


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    lead: Mapped[Lead] = relationship(back_populates="events")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "lead_id": self.lead_id,
            "event_type": self.event_type,
            "detail": self.detail,
            "created_at_utc": _iso_utc(self.created_at_utc),
        }


def _iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()
