"""Storage layer: SQLite default store, raw-save-first dedup, CSV export, and optional Google Sheets hook."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.models import (
    ACTIVE_STAGES,
    Base,
    Event,
    ExtractionStatus,
    Lead,
    LeadStage,
    utcnow,
)

PHONE_DIGITS_RE = re.compile(r"\D+")
SAFE_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

CSV_COLUMNS: tuple[str, ...] = (
    "id",
    "name",
    "business_name",
    "phone",
    "normalized_phone",
    "business_type",
    "need",
    "budget_signal",
    "urgency",
    "summary",
    "suggested_next_step",
    "low_info_flag",
    "extraction_status",
    "stage",
    "approval_status",
    "duplicate_count",
    "created_at_utc",
    "last_contact_utc",
    "updated_at_utc",
    "raw_message",
    "draft_reply",
    "approved_reply",
)


def make_engine(database_url: str) -> Engine:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


def init_db(engine: Engine) -> sessionmaker[Session]:
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalize_phone(raw_phone: str) -> str:
    """Strip formatting and normalize Nepal 10-digit mobiles to 977-prefixed digits."""
    digits = PHONE_DIGITS_RE.sub("", raw_phone or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10 and digits.startswith(("97", "98")):
        return f"977{digits}"
    return digits


def record_event(
    session: Session,
    lead_id: int,
    event_type: str,
    detail: str,
    when: datetime | None = None,
) -> Event:
    event = Event(
        lead_id=lead_id,
        event_type=event_type,
        detail=detail,
        created_at_utc=ensure_utc(when) or utcnow(),
    )
    session.add(event)
    return event


def save_raw_lead(
    session: Session,
    *,
    name: str,
    business_name: str,
    phone: str,
    raw_message: str,
    dedup_window_hours: int = 24,
    now: datetime | None = None,
) -> tuple[Lead, bool]:
    """Durably persist raw lead BEFORE any extraction runs.

    Returns ``(lead, is_duplicate)``. If a lead with the same normalized phone
    was updated within ``dedup_window_hours``, updates that row and increments
    ``duplicate_count`` instead of creating a duplicate.
    """
    current_time = ensure_utc(now) or utcnow()
    normalized = normalize_phone(phone)
    cutoff = current_time - timedelta(hours=dedup_window_hours)

    stmt = (
        select(Lead)
        .where(Lead.normalized_phone == normalized)
        .order_by(Lead.updated_at_utc.desc(), Lead.id.desc())
        .limit(1)
    )
    existing = session.scalars(stmt).first()

    if existing is not None:
        last_seen = ensure_utc(existing.updated_at_utc) or ensure_utc(existing.created_at_utc)
        if last_seen is not None and last_seen >= cutoff:
            existing.duplicate_count += 1
            if name.strip():
                existing.name = name.strip()
            if business_name.strip():
                existing.business_name = business_name.strip()
            cleaned_msg = raw_message.strip()
            if cleaned_msg and cleaned_msg != existing.raw_message.strip():
                existing.raw_message = f"{existing.raw_message}\n---\n{cleaned_msg}"
            existing.updated_at_utc = current_time
            record_event(
                session,
                existing.id,
                "duplicate_merged",
                f"Merged repeat enquiry (#{existing.duplicate_count}) within {dedup_window_hours}h window. Message: {cleaned_msg}",
                when=current_time,
            )
            session.commit()
            session.refresh(existing)
            return existing, True

    lead = Lead(
        name=name.strip(),
        business_name=business_name.strip(),
        phone=phone.strip(),
        normalized_phone=normalized,
        raw_message=raw_message.strip(),
        low_info_flag=False,
        extraction_status=ExtractionStatus.NEEDS_REVIEW.value,
        stage=LeadStage.NEW.value,
        duplicate_count=0,
        created_at_utc=current_time,
        updated_at_utc=current_time,
    )
    session.add(lead)
    session.flush()
    record_event(
        session,
        lead.id,
        "raw_saved",
        "Raw enquiry saved durably prior to extraction.",
        when=current_time,
    )
    session.commit()
    session.refresh(lead)
    return lead, False


def list_leads(
    session: Session,
    *,
    stage: str | None = None,
    search: str | None = None,
    low_info: bool | None = None,
) -> list[Lead]:
    stmt = select(Lead).order_by(Lead.updated_at_utc.desc(), Lead.id.desc())
    if stage:
        stmt = stmt.where(Lead.stage == stage)
    if low_info is not None:
        stmt = stmt.where(Lead.low_info_flag.is_(low_info))
    rows = list(session.scalars(stmt).all())
    if search:
        needle = search.strip().lower()
        rows = [
            row
            for row in rows
            if needle in (row.name or "").lower()
            or needle in (row.business_name or "").lower()
            or needle in (row.phone or "").lower()
            or needle in (row.normalized_phone or "").lower()
            or needle in (row.raw_message or "").lower()
            or needle in (row.business_type or "").lower()
            or needle in (row.need or "").lower()
        ]
    return rows


def find_stale_leads(
    session: Session,
    *,
    stale_days: int = 3,
    now: datetime | None = None,
) -> dict[str, list[Lead]]:
    """Return active (non-won, non-lost) leads untouched for at least ``stale_days``, grouped by stage."""
    current_time = ensure_utc(now) or utcnow()
    cutoff = current_time - timedelta(days=stale_days)
    stmt = (
        select(Lead)
        .where(Lead.stage.in_(ACTIVE_STAGES))
        .order_by(Lead.updated_at_utc.asc(), Lead.id.asc())
    )
    grouped: dict[str, list[Lead]] = {}
    for lead in session.scalars(stmt).all():
        anchor = ensure_utc(lead.last_contact_utc) or ensure_utc(lead.updated_at_utc) or ensure_utc(lead.created_at_utc)
        if anchor is not None and anchor <= cutoff:
            grouped.setdefault(lead.stage, []).append(lead)
    return grouped


def _sanitize_csv_cell(value: object, *, is_phone: bool = False) -> str:
    if value is None:
        return ""
    text = str(value)
    if not is_phone and text.startswith(SAFE_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def export_leads_csv(leads: Iterable[Lead]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for lead in leads:
        payload = lead.to_dict(include_events=False)
        writer.writerow(
            [
                _sanitize_csv_cell(payload.get(col), is_phone=col in {"phone", "normalized_phone"})
                for col in CSV_COLUMNS
            ]
        )
    return buffer.getvalue()


class SheetsSyncAdapter(Protocol):
    def sync_lead(self, lead: Lead) -> dict[str, str]: ...


class OptionalGoogleSheetsAdapter:
    """Optional Google Sheets mirror adapter gated on env vars.

    SQLite is always the source of truth. This stub deliberately reports its real
    status instead of faking a remote write when credentials or ``gspread`` are absent.
    """

    def __init__(self, settings: Settings) -> None:
        self.enabled = settings.google_sheets_enabled
        self.sheet_id = settings.google_sheets_id
        self.worksheet = settings.google_sheets_worksheet
        self.credentials_path = settings.google_sheets_credentials_path

    def status(self) -> dict[str, str]:
        if not self.enabled:
            return {"status": "disabled", "detail": "GOOGLE_SHEETS_ENABLED is false; using SQLite only."}
        if not self.sheet_id or not self.credentials_path:
            return {
                "status": "unconfigured",
                "detail": "Set GOOGLE_SHEETS_ID and GOOGLE_SHEETS_CREDENTIALS_PATH to enable sync.",
            }
        if not Path(self.credentials_path).exists():
            return {
                "status": "missing_credentials",
                "detail": f"Credentials file not found: {self.credentials_path}",
            }
        return {"status": "configured", "detail": f"Ready to mirror to sheet {self.sheet_id} ({self.worksheet})."}

    def sync_lead(self, lead: Lead) -> dict[str, str]:
        current = self.status()
        if current["status"] != "configured":
            return current
        try:
            import gspread  # type: ignore[import-not-found]
        except ImportError:
            return {
                "status": "driver_missing",
                "detail": "Install optional dependency `gspread` to mirror rows to Google Sheets.",
            }
        client = gspread.service_account(filename=self.credentials_path)
        sheet = client.open_by_key(self.sheet_id).worksheet(self.worksheet)
        row = [str(lead.to_dict().get(col) or "") for col in CSV_COLUMNS]
        sheet.append_row(row, value_input_option="RAW")
        return {"status": "synced", "detail": f"Mirrored lead #{lead.id} to {self.worksheet}."}
