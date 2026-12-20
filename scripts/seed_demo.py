"""Seed the local SQLite DB with 100% invented placeholder leads for demos."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import load_settings
from app.drafts import draft_whatsapp_reply
from app.extract import run_extraction
from app.models import LeadStage
from app.storage import init_db, make_engine, save_raw_lead

DEMO_LEADS = [
    {
        "name": "Asha Gurung",
        "business_name": "Sunrise Dental Studio",
        "phone": "9779800000001",
        "raw_message": "Hi, we run a dental clinic and need online appointment booking ASAP. Budget is around Rs 30,000.",
        "stage": LeadStage.NEW.value,
        "days_ago": 5,
    },
    {
        "name": "Bikram Thapa",
        "business_name": "Corner Steam Cafe",
        "phone": "9779800000002",
        "raw_message": "Namaste, hamro cafe ko lagi QR menu ra WhatsApp order system chahiyo next week samma.",
        "stage": LeadStage.CONTACTED.value,
        "days_ago": 4,
    },
    {
        "name": "Maya Shrestha",
        "business_name": "",
        "phone": "9779800000003",
        "raw_message": "price?",
        "stage": LeadStage.NEW.value,
        "days_ago": 0,
    },
    {
        "name": "Rohan Karki",
        "business_name": "Peak Tools Hardware",
        "phone": "9779800000004",
        "raw_message": "Need simple inventory and billing tracking for our hardware shop. No rush, just exploring options.",
        "stage": LeadStage.REPLIED.value,
        "days_ago": 6,
    },
    {
        "name": "Sita Tamang",
        "business_name": "BrightPath Tuition Center",
        "phone": "9779800000005",
        "raw_message": "We want Facebook ads plus WhatsApp auto reply for student admissions before next month.",
        "stage": LeadStage.INTERESTED.value,
        "days_ago": 1,
    },
]


def main() -> int:
    cfg = load_settings()
    engine = make_engine(cfg.database_url)
    session_factory = init_db(engine)
    now = datetime.now(timezone.utc)

    with session_factory() as session:
        for item in DEMO_LEADS:
            created = now - timedelta(days=item["days_ago"])
            lead, is_dup = save_raw_lead(
                session,
                name=item["name"],
                business_name=item["business_name"],
                phone=item["phone"],
                raw_message=item["raw_message"],
                dedup_window_hours=cfg.dedup_window_hours,
                now=created,
            )
            result = run_extraction(lead.raw_message, business_name=lead.business_name, settings=cfg)
            ext = result.extraction
            lead.business_type = ext.business_type
            lead.need = ext.need
            lead.budget_signal = ext.budget_signal
            lead.urgency = ext.urgency
            lead.summary = ext.summary
            lead.suggested_next_step = ext.suggested_next_step
            lead.low_info_flag = ext.low_info_flag
            lead.extraction_status = result.status.value
            lead.stage = item["stage"]
            lead.draft_reply = draft_whatsapp_reply(
                name=lead.name,
                business_name=lead.business_name,
                stage=lead.stage,
                need=lead.need,
                business_type=lead.business_type,
                low_info_flag=lead.low_info_flag,
                urgency=lead.urgency,
            )
            lead.updated_at_utc = created
            lead.last_contact_utc = created if item["stage"] != LeadStage.NEW.value else None
            session.commit()
            print(f"{'Updated' if is_dup else 'Seeded'} #{lead.id} {lead.name} ({lead.stage})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
