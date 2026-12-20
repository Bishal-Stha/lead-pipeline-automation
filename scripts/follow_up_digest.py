"""CLI follow-up digest listing stale active leads grouped by pipeline stage."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import load_settings
from app.storage import ensure_utc, find_stale_leads, init_db, make_engine


def main() -> int:
    parser = argparse.ArgumentParser(description="Print stale leads grouped by stage for manual follow-up.")
    parser.add_argument("--db-url", default=None, help="Override DATABASE_URL (default from env or sqlite:///./leads.db)")
    parser.add_argument("--stale-days", type=int, default=3, help="Days without contact/update before flagging")
    parser.add_argument("--json", action="store_true", help="Output structured JSON instead of text")
    args = parser.parse_args()

    cfg = load_settings()
    engine = make_engine(args.db_url or cfg.database_url)
    session_factory = init_db(engine)
    now = datetime.now(timezone.utc)

    with session_factory() as session:
        grouped = find_stale_leads(session, stale_days=args.stale_days, now=now)

    if args.json:
        payload = {
            "generated_at_utc": now.isoformat(),
            "stale_days": args.stale_days,
            "total_stale": sum(len(items) for items in grouped.values()),
            "grouped_by_stage": {
                stage: [
                    {
                        "id": lead.id,
                        "name": lead.name,
                        "business_name": lead.business_name,
                        "phone": lead.phone,
                        "days_stale": int(
                            (
                                now
                                - (
                                    ensure_utc(lead.last_contact_utc)
                                    or ensure_utc(lead.updated_at_utc)
                                    or ensure_utc(lead.created_at_utc)
                                    or now
                                )
                            ).total_seconds()
                            // 86400
                        ),
                        "suggested_next_step": lead.suggested_next_step,
                    }
                    for lead in items
                ]
                for stage, items in grouped.items()
            },
        }
        print(json.dumps(payload, indent=2))
        return 0

    total = sum(len(items) for items in grouped.values())
    print(f"Follow-up Digest (stale >= {args.stale_days} days) — {total} lead(s)")
    print("=" * 60)
    if total == 0:
        print("No stale active leads. You are caught up.")
        return 0

    for stage, items in grouped.items():
        print(f"\n[{stage}] ({len(items)})")
        for lead in items:
            anchor = ensure_utc(lead.last_contact_utc) or ensure_utc(lead.updated_at_utc) or now
            days = int((now - anchor).total_seconds() // 86400)
            biz = f" — {lead.business_name}" if lead.business_name else ""
            print(f"  #{lead.id} {lead.name}{biz} ({lead.phone}) | {days}d stale")
            if lead.suggested_next_step:
                print(f"      Next: {lead.suggested_next_step}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
