# lead-pipeline-automation

A local-business lead intake and follow-up pipeline designed around one simple rule: **AI drafts, a human sends.**

Enquiries are saved raw before any extraction runs, deduplicated by normalized phone number, qualified into structured fields (flagging vague messages instead of guessing), and paired with a stage-aware WhatsApp reply draft. Nothing is ever auto-sent.

## Status

- Models & storage ready: SQLite schema (`leads` + `events`), raw-save-first persistence, normalized-phone deduplication, CSV export, and an optional env-gated Google Sheets adapter stub.
- Extraction & drafting ready: strict Pydantic schema, deterministic offline extractor (English + Nepali/Romanized Nepali) with `low_info_flag`, pluggable Ollama/OpenAI-compatible hook with 1 repair retry, and stage-aware WhatsApp drafter checked against banned price/guarantee claims.
- API & CLI ready: FastAPI endpoints (`/health`, `/intake`, `/leads`, `/leads/{id}`, `/leads/{id}/stage`, `/leads/{id}/approve-draft`, `/digest/follow-ups`, `/export/csv`), plus `scripts/follow_up_digest.py` and `scripts/seed_demo.py`.
- Next up: 24-enquiry evaluation harness, pytest suite, CI workflow, and React approval board.
