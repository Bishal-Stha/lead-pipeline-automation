"""End-to-end tests for durability, dedup, extraction safety, approval gating, digest, and CSV export."""

from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.drafts import draft_whatsapp_reply, validate_draft_safety
from app.extract import extract_with_llm_and_repair, run_extraction
from app.main import create_app
from app.models import Lead, LeadStage
from app.storage import OptionalGoogleSheetsAdapter, init_db, make_engine, normalize_phone, save_raw_lead
from tests.conftest import make_test_settings


def test_health_confirms_no_auto_send(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["auto_send"] is False
    assert body["google_sheets"]["status"] == "disabled"


def test_raw_save_first_survives_extraction_crash(tmp_path: Path) -> None:
    def exploding_extractor(raw_message: str, business_name: str):
        raise RuntimeError("Simulated LLM outage")

    cfg = make_test_settings(tmp_path)
    api = create_app(settings=cfg, extractor_fn=exploding_extractor)
    with TestClient(api) as c:
        resp = c.post(
            "/intake",
            json={
                "name": "Asha Gurung",
                "business_name": "Sunrise Dental Studio",
                "phone": "9779800000001",
                "raw_message": "Need online appointment booking for our clinic ASAP.",
            },
        )
        assert resp.status_code == 201
        lead = resp.json()["lead"]
        assert lead["extraction_status"] == "failed_fallback"
        assert lead["low_info_flag"] is True
        assert "Need online appointment booking" in lead["raw_message"]
        event_types = [e["event_type"] for e in lead["events"]]
        assert "raw_saved" in event_types
        assert "extraction_failed_fallback" in event_types

        # Confirm the row is truly persisted in SQLite.
        fetched = c.get(f"/leads/{lead['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["extraction_status"] == "failed_fallback"


def test_duplicate_phone_updates_existing_row(client: TestClient) -> None:
    first = client.post(
        "/intake",
        json={
            "name": "Bikram Thapa",
            "business_name": "Corner Steam Cafe",
            "phone": "+977-980-0000002",
            "raw_message": "Hi, looking for a QR menu.",
        },
    )
    assert first.status_code == 201
    lead_id = first.json()["lead"]["id"]
    assert first.json()["is_duplicate"] is False
    assert first.json()["lead"]["normalized_phone"] == "9779800000002"

    second = client.post(
        "/intake",
        json={
            "name": "Bikram Thapa",
            "business_name": "Corner Steam Cafe",
            "phone": "9800000002",
            "raw_message": "Also need online ordering next week.",
        },
    )
    assert second.status_code == 200
    body = second.json()
    assert body["is_duplicate"] is True
    assert body["lead"]["id"] == lead_id
    assert body["lead"]["duplicate_count"] == 1
    assert "QR menu" in body["lead"]["raw_message"]
    assert "online ordering" in body["lead"]["raw_message"]

    listing = client.get("/leads").json()
    assert listing["count"] == 1


def test_same_phone_outside_dedup_window_creates_new_row(tmp_path: Path) -> None:
    db_path = tmp_path / "window.db"
    engine = make_engine(f"sqlite:///{db_path}")
    session_factory = init_db(engine)
    now = datetime.now(timezone.utc)

    with session_factory() as session:
        first, dup1 = save_raw_lead(
            session,
            name="Rohan Karki",
            business_name="Peak Tools Hardware",
            phone="9779800000004",
            raw_message="First enquiry",
            dedup_window_hours=24,
            now=now - timedelta(hours=48),
        )
        second, dup2 = save_raw_lead(
            session,
            name="Rohan Karki",
            business_name="Peak Tools Hardware",
            phone="9779800000004",
            raw_message="Fresh enquiry two days later",
            dedup_window_hours=24,
            now=now,
        )
        assert dup1 is False
        assert dup2 is False
        assert first.id != second.id


def test_malformed_intake_returns_422_and_saves_nothing(client: TestClient) -> None:
    bad_payloads = [
        {"name": "", "phone": "9779800000001", "raw_message": "hi"},
        {"name": "Maya", "phone": "123", "raw_message": "price?"},
        {"name": "Maya", "phone": "9779800000003", "raw_message": ""},
        {"name": "Maya", "phone": "9779800000003", "raw_message": "hi", "unexpected": "field"},
    ]
    for payload in bad_payloads:
        resp = client.post("/intake", json=payload)
        assert resp.status_code == 422

    assert client.get("/leads").json()["count"] == 0


def test_vague_enquiry_flagged_instead_of_hallucinated(client: TestClient) -> None:
    resp = client.post(
        "/intake",
        json={
            "name": "Maya Shrestha",
            "business_name": "",
            "phone": "9779800000003",
            "raw_message": "price?",
        },
    )
    assert resp.status_code == 201
    lead = resp.json()["lead"]
    assert lead["low_info_flag"] is True
    assert lead["extraction_status"] == "needs_review"
    assert lead["business_type"] == "unknown"
    assert lead["need"] == "unknown"
    assert lead["budget_signal"] == "asking_price"
    assert lead["urgency"] == "unknown"
    assert "?" in lead["draft_reply"]
    assert validate_draft_safety(lead["draft_reply"]) == []

    low_only = client.get("/leads?low_info=true").json()
    assert low_only["count"] == 1


def test_all_stage_drafts_and_eval_drafts_have_zero_banned_claims() -> None:
    for stage in LeadStage:
        for low_info in (False, True):
            draft = draft_whatsapp_reply(
                name="Sita Tamang",
                business_name="BrightPath Tuition",
                stage=stage.value,
                need="booking_system",
                business_type="tuition_center",
                low_info_flag=low_info,
                urgency="high",
            )
            assert validate_draft_safety(draft) == [], f"Unsafe draft for {stage.value}: {draft}"

    # Verify the safety checker itself catches banned claims.
    bad_examples = [
        "We can build this for Rs 15,000 flat.",
        "Only $200 to launch.",
        "100% guarantee to double your sales!",
        "We will put you #1 on Google.",
        "Ready in 2 hours.",
    ]
    for bad in bad_examples:
        assert validate_draft_safety(bad), f"Checker missed banned claim: {bad}"


def test_llm_repair_retry_and_fallback() -> None:
    calls = []

    def flaky_llm(messages):
        calls.append(messages)
        if len(calls) == 1:
            return "not json at all"
        return json.dumps(
            {
                "business_type": "clinic",
                "need": "booking_system",
                "budget_signal": "none_mentioned",
                "urgency": "high",
                "summary": "Clinic wants online booking urgently.",
                "suggested_next_step": "Confirm booking slots.",
                "low_info_flag": False,
            }
        )

    extracted = extract_with_llm_and_repair("Need clinic booking ASAP", flaky_llm)
    assert len(calls) == 2
    assert extracted.business_type == "clinic"
    assert extracted.urgency == "high"

    def always_bad_llm(messages):
        return "{broken"

    res = run_extraction("Need clinic booking ASAP", llm_call=always_bad_llm)
    assert res.status.value == "failed_fallback"
    assert res.extraction.business_type == "clinic"


def test_approval_gate_generates_wa_link_and_tracks_edits(client: TestClient) -> None:
    created = client.post(
        "/intake",
        json={
            "name": "Kabita Lama",
            "business_name": "Silk & Shear",
            "phone": "9779800000005",
            "raw_message": "We need booking slots for our salon this week.",
        },
    ).json()["lead"]
    lead_id = created["id"]

    # Approve unmodified draft.
    ok = client.post(f"/leads/{lead_id}/approve-draft", json={"action": "approve"})
    assert ok.status_code == 200
    data = ok.json()
    assert data["auto_send"] is False
    assert data["lead"]["approval_status"] == "approved"
    assert data["wa_link"].startswith("https://wa.me/9779800000005?text=")
    assert "never auto-sends" in data["manual_send_notice"].lower()

    # Edit draft and approve.
    edited = client.post(
        f"/leads/{lead_id}/approve-draft",
        json={"action": "approve", "reply_text": "Hi Kabita, happy to chat tomorrow morning about slots."},
    )
    assert edited.status_code == 200
    assert edited.json()["lead"]["approval_status"] == "edited_approved"
    assert "tomorrow" in edited.json()["wa_link"]

    # Skip draft.
    skipped = client.post(f"/leads/{lead_id}/approve-draft", json={"action": "skip"})
    assert skipped.status_code == 200
    assert skipped.json()["lead"]["approval_status"] == "skipped"
    assert skipped.json()["wa_link"] is None


def test_stage_change_updates_pending_draft(client: TestClient) -> None:
    lead_id = client.post(
        "/intake",
        json={
            "name": "Rohan Karki",
            "business_name": "Peak Tools Hardware",
            "phone": "9779800000006",
            "raw_message": "Need inventory tracking for our hardware shop.",
        },
    ).json()["lead"]["id"]

    updated = client.patch(f"/leads/{lead_id}/stage", json={"stage": "prototype_sent"})
    assert updated.status_code == 200
    body = updated.json()
    assert body["stage"] == "prototype_sent"
    assert "preview" in body["draft_reply"].lower()


def test_stale_follow_up_digest_and_cli(tmp_path: Path) -> None:
    db_path = tmp_path / "digest.db"
    db_url = f"sqlite:///{db_path}"
    cfg = make_test_settings(tmp_path, database_url=db_url)
    api = create_app(settings=cfg)
    now = datetime.now(timezone.utc)

    with api.state.session_factory() as session:
        old_new, _ = save_raw_lead(
            session,
            name="Stale New",
            business_name="Clinic A",
            phone="9779800000010",
            raw_message="Need booking",
            now=now - timedelta(days=5),
        )
        old_contacted, _ = save_raw_lead(
            session,
            name="Stale Contacted",
            business_name="Cafe B",
            phone="9779800000011",
            raw_message="Need menu",
            now=now - timedelta(days=4),
        )
        old_contacted.stage = LeadStage.CONTACTED.value
        old_contacted.last_contact_utc = now - timedelta(days=4)

        fresh_new, _ = save_raw_lead(
            session,
            name="Fresh Lead",
            business_name="Salon C",
            phone="9779800000012",
            raw_message="Need website",
            now=now - timedelta(hours=12),
        )
        old_won, _ = save_raw_lead(
            session,
            name="Won Lead",
            business_name="Gym D",
            phone="9779800000013",
            raw_message="Need ads",
            now=now - timedelta(days=10),
        )
        old_won.stage = LeadStage.WON.value
        session.commit()
        assert old_new.id and fresh_new.id and old_won.id

    with TestClient(api) as c:
        digest = c.get("/digest/follow-ups?stale_days=3").json()
        assert digest["total_stale"] == 2
        assert "new" in digest["grouped_by_stage"]
        assert "contacted" in digest["grouped_by_stage"]
        assert "won" not in digest["grouped_by_stage"]

    proc = subprocess.run(
        [sys.executable, "scripts/follow_up_digest.py", "--db-url", db_url, "--stale-days", "3", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    cli_data = json.loads(proc.stdout)
    assert cli_data["total_stale"] == 2


def test_csv_export_and_formula_safety(client: TestClient) -> None:
    client.post(
        "/intake",
        json={
            "name": "=SUM(1,2)",
            "business_name": "Test Cafe",
            "phone": "9779800000009",
            "raw_message": "Need a QR menu for our cafe.",
        },
    )
    resp = client.get("/export/csv")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert len(rows) == 1
    assert rows[0]["name"] == "'=SUM(1,2)"
    assert rows[0]["normalized_phone"] == "9779800000009"


def test_optional_google_sheets_adapter_honest_status(tmp_path: Path) -> None:
    cfg_disabled = make_test_settings(tmp_path, google_sheets_enabled=False)
    assert OptionalGoogleSheetsAdapter(cfg_disabled).status()["status"] == "disabled"

    cfg_unconfigured = make_test_settings(tmp_path, google_sheets_enabled=True)
    assert OptionalGoogleSheetsAdapter(cfg_unconfigured).status()["status"] == "unconfigured"

    cfg_missing = make_test_settings(
        tmp_path,
        google_sheets_enabled=True,
        google_sheets_id="sheet123",
        google_sheets_credentials_path=str(tmp_path / "missing.json"),
    )
    assert OptionalGoogleSheetsAdapter(cfg_missing).status()["status"] == "missing_credentials"


def test_normalize_phone_variants() -> None:
    assert normalize_phone("+977 980-000-0001") == "9779800000001"
    assert normalize_phone("9800000001") == "9779800000001"
    assert normalize_phone("009779800000001") == "9779800000001"
