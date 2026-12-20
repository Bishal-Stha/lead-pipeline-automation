"""FastAPI backend for local-business lead intake, qualification, and human-approved WhatsApp drafts."""

from __future__ import annotations

from collections.abc import Callable, Generator
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.config import Settings, load_settings
from app.drafts import build_whatsapp_link, draft_whatsapp_reply, validate_draft_safety
from app.extract import ExtractionResult, LeadExtraction, run_extraction
from app.models import (
    ApprovalStatus,
    ExtractionStatus,
    Lead,
    LeadStage,
    utcnow,
)
from app.storage import (
    OptionalGoogleSheetsAdapter,
    ensure_utc,
    export_leads_csv,
    find_stale_leads,
    init_db,
    list_leads,
    make_engine,
    normalize_phone,
    record_event,
    save_raw_lead,
)

ExtractorCallable = Callable[[str, str], ExtractionResult]


class IntakePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    business_name: str = Field(default="", max_length=160)
    phone: str = Field(min_length=7, max_length=40)
    raw_message: str = Field(min_length=1, max_length=4000)

    @field_validator("phone")
    @classmethod
    def validate_phone_digits(cls, value: str) -> str:
        digits = normalize_phone(value)
        if not (7 <= len(digits) <= 15):
            raise ValueError("Phone number must contain between 7 and 15 digits.")
        return value


class StageUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: LeadStage


class ApproveDraftPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["approve", "skip"] = "approve"
    reply_text: str | None = Field(default=None, max_length=2000)


def create_app(
    settings: Settings | None = None,
    extractor_fn: ExtractorCallable | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    engine = make_engine(cfg.database_url)
    session_factory = init_db(engine)
    sheets_adapter = OptionalGoogleSheetsAdapter(cfg)

    def get_session() -> Generator[Session, None, None]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    def default_extractor(raw_message: str, business_name: str) -> ExtractionResult:
        return run_extraction(raw_message, business_name=business_name, settings=cfg)

    active_extractor = extractor_fn or default_extractor

    api = FastAPI(
        title="lead-pipeline-automation",
        version="0.1.0",
        description="Durability-first local-business lead intake with human-approved WhatsApp drafts (never auto-sends).",
    )
    api.state.settings = cfg
    api.state.engine = engine
    api.state.session_factory = session_factory

    api.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "auto_send": False,
            "llm_provider": cfg.llm_provider,
            "dedup_window_hours": cfg.dedup_window_hours,
            "google_sheets": sheets_adapter.status(),
        }

    @api.post("/intake")
    def intake_lead(
        payload: IntakePayload,
        response: Response,
        session: Session = Depends(get_session),
    ) -> dict:
        # 1) Durability first: ALWAYS commit raw enquiry BEFORE any extraction runs.
        lead, is_duplicate = save_raw_lead(
            session,
            name=payload.name,
            business_name=payload.business_name,
            phone=payload.phone,
            raw_message=payload.raw_message,
            dedup_window_hours=cfg.dedup_window_hours,
        )

        # 2) Run extraction safely; crashes degrade to failed_fallback without losing the lead.
        try:
            result = active_extractor(lead.raw_message, lead.business_name)
        except Exception as exc:
            fallback = LeadExtraction(
                business_type="unknown",
                need="unknown",
                budget_signal="none_mentioned",
                urgency="unknown",
                summary="Extraction crashed; raw enquiry preserved for manual review.",
                suggested_next_step="Read the raw message manually before drafting a reply.",
                low_info_flag=True,
            )
            result = ExtractionResult(
                extraction=fallback,
                status=ExtractionStatus.FAILED_FALLBACK,
                provider="exception_fallback",
                error=str(exc),
            )

        ext = result.extraction
        now = utcnow()
        lead.business_type = ext.business_type
        lead.need = ext.need
        lead.budget_signal = ext.budget_signal
        lead.urgency = ext.urgency
        lead.summary = ext.summary
        lead.suggested_next_step = ext.suggested_next_step
        lead.low_info_flag = ext.low_info_flag
        lead.extraction_status = result.status.value

        # 3) Generate stage-aware draft reply (human must approve before opening wa.me).
        draft = draft_whatsapp_reply(
            name=lead.name,
            business_name=lead.business_name,
            stage=lead.stage,
            need=lead.need,
            business_type=lead.business_type,
            low_info_flag=lead.low_info_flag,
            urgency=lead.urgency,
        )
        lead.draft_reply = draft
        lead.approval_status = ApprovalStatus.PENDING.value
        lead.updated_at_utc = now

        event_type = (
            "extraction_failed_fallback"
            if result.status == ExtractionStatus.FAILED_FALLBACK
            else "extraction_completed"
        )
        detail = f"provider={result.provider}, status={result.status.value}, low_info={ext.low_info_flag}"
        if result.error:
            detail += f", error={result.error[:240]}"
        record_event(session, lead.id, event_type, detail, when=now)

        safety_hits = validate_draft_safety(draft)
        if safety_hits:
            record_event(
                session,
                lead.id,
                "draft_safety_warning",
                f"Flagged patterns: {', '.join(safety_hits)}",
                when=now,
            )

        session.commit()
        session.refresh(lead)

        # 4) Optional Google Sheets mirror (disabled by default; never blocks SQLite durability).
        sheets_sync = sheets_adapter.sync_lead(lead)
        response.status_code = 200 if is_duplicate else 201

        return {
            "is_duplicate": is_duplicate,
            "lead": lead.to_dict(include_events=True),
            "sheets_sync": sheets_sync,
            "draft_safety_warnings": safety_hits,
            "auto_send": False,
        }

    @api.get("/leads")
    def get_leads(
        stage: LeadStage | None = Query(default=None),
        search: str | None = Query(default=None),
        low_info: bool | None = Query(default=None),
        session: Session = Depends(get_session),
    ) -> dict:
        rows = list_leads(
            session,
            stage=stage.value if stage else None,
            search=search,
            low_info=low_info,
        )
        return {
            "count": len(rows),
            "leads": [row.to_dict(include_events=False) for row in rows],
        }

    @api.get("/leads/{lead_id}")
    def get_lead(lead_id: int, session: Session = Depends(get_session)) -> dict:
        lead = session.get(Lead, lead_id)
        if lead is None:
            raise HTTPException(status_code=404, detail=f"Lead {lead_id} not found.")
        return lead.to_dict(include_events=True)

    @api.patch("/leads/{lead_id}/stage")
    def update_stage(
        lead_id: int,
        payload: StageUpdatePayload,
        session: Session = Depends(get_session),
    ) -> dict:
        lead = session.get(Lead, lead_id)
        if lead is None:
            raise HTTPException(status_code=404, detail=f"Lead {lead_id} not found.")

        old_stage = lead.stage
        now = utcnow()
        lead.stage = payload.stage.value
        lead.updated_at_utc = now

        if lead.approval_status == ApprovalStatus.PENDING.value:
            lead.draft_reply = draft_whatsapp_reply(
                name=lead.name,
                business_name=lead.business_name,
                stage=lead.stage,
                need=lead.need,
                business_type=lead.business_type,
                low_info_flag=lead.low_info_flag,
                urgency=lead.urgency,
            )

        record_event(
            session,
            lead.id,
            "stage_changed",
            f"Stage changed from {old_stage} to {lead.stage}.",
            when=now,
        )
        session.commit()
        session.refresh(lead)
        return lead.to_dict(include_events=True)

    @api.post("/leads/{lead_id}/approve-draft")
    def approve_draft(
        lead_id: int,
        payload: ApproveDraftPayload,
        session: Session = Depends(get_session),
    ) -> dict:
        lead = session.get(Lead, lead_id)
        if lead is None:
            raise HTTPException(status_code=404, detail=f"Lead {lead_id} not found.")

        now = utcnow()
        if payload.action == "skip":
            lead.approval_status = ApprovalStatus.SKIPPED.value
            lead.approved_reply = None
            lead.updated_at_utc = now
            record_event(session, lead.id, "draft_skipped", "Human skipped sending a reply.", when=now)
            session.commit()
            session.refresh(lead)
            return {
                "lead": lead.to_dict(include_events=True),
                "wa_link": None,
                "safety_warnings": [],
                "auto_send": False,
                "manual_send_notice": "Draft skipped. No WhatsApp message opened or sent.",
            }

        chosen_text = (payload.reply_text if payload.reply_text is not None else (lead.draft_reply or "")).strip()
        if not chosen_text:
            raise HTTPException(status_code=422, detail="Reply text cannot be empty when approving.")

        original_draft = (lead.draft_reply or "").strip()
        if chosen_text == original_draft:
            lead.approval_status = ApprovalStatus.APPROVED.value
            event_type = "draft_approved"
        else:
            lead.approval_status = ApprovalStatus.EDITED_APPROVED.value
            event_type = "draft_edited_approved"

        lead.approved_reply = chosen_text
        lead.last_contact_utc = now
        lead.updated_at_utc = now

        wa_link = build_whatsapp_link(lead.normalized_phone, chosen_text)
        warnings = validate_draft_safety(chosen_text)

        record_event(
            session,
            lead.id,
            event_type,
            f"Human approved reply ({len(chosen_text)} chars). wa.me link generated; manual send required.",
            when=now,
        )
        session.commit()
        session.refresh(lead)

        return {
            "lead": lead.to_dict(include_events=True),
            "wa_link": wa_link,
            "safety_warnings": warnings,
            "auto_send": False,
            "manual_send_notice": "Draft approved. Open the wa.me link and send manually — this system never auto-sends.",
        }

    @api.get("/digest/follow-ups")
    def follow_up_digest(
        stale_days: int = Query(default=cfg.default_stale_days, ge=0, le=365),
        session: Session = Depends(get_session),
    ) -> dict:
        now = datetime.now(timezone.utc)
        grouped = find_stale_leads(session, stale_days=stale_days, now=now)
        serialized: dict[str, list[dict]] = {}
        total = 0
        for stage_name, leads_in_stage in grouped.items():
            items = []
            for lead in leads_in_stage:
                anchor = ensure_utc(lead.last_contact_utc) or ensure_utc(lead.updated_at_utc) or ensure_utc(lead.created_at_utc)
                days_stale = int((now - anchor).total_seconds() // 86400) if anchor else stale_days
                items.append(
                    {
                        "id": lead.id,
                        "name": lead.name,
                        "business_name": lead.business_name,
                        "phone": lead.phone,
                        "normalized_phone": lead.normalized_phone,
                        "stage": lead.stage,
                        "days_stale": days_stale,
                        "low_info_flag": lead.low_info_flag,
                        "approval_status": lead.approval_status,
                        "suggested_next_step": lead.suggested_next_step,
                        "summary": lead.summary,
                    }
                )
            serialized[stage_name] = items
            total += len(items)
        return {
            "generated_at_utc": now.isoformat(),
            "stale_days": stale_days,
            "total_stale": total,
            "grouped_by_stage": serialized,
        }

    @api.get("/export/csv")
    def export_csv(session: Session = Depends(get_session)) -> Response:
        rows = list_leads(session)
        csv_body = export_leads_csv(rows)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="leads.csv"'},
        )

    return api


app = create_app()
