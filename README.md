# lead-pipeline-automation

A local-business lead intake and follow-up pipeline designed around one simple rule: **AI drafts, a human sends.**

Enquiries are saved raw before any extraction runs, deduplicated by normalized phone number, qualified into structured fields (flagging vague messages instead of guessing), and paired with a stage-aware WhatsApp reply draft. Nothing is ever auto-sent.

## Status

- Models & storage ready: SQLite schema (`leads` + `events`), raw-save-first persistence, normalized-phone deduplication, CSV export, and an optional env-gated Google Sheets adapter stub.
- Extraction & drafting ready: strict Pydantic schema, deterministic offline extractor (English + Nepali/Romanized Nepali) with `low_info_flag`, pluggable Ollama/OpenAI-compatible hook with 1 repair retry, and stage-aware WhatsApp drafter checked against banned price/guarantee claims.
- API & CLI ready: FastAPI endpoints (`/health`, `/intake`, `/leads`, `/leads/{id}`, `/leads/{id}/stage`, `/leads/{id}/approve-draft`, `/digest/follow-ups`, `/export/csv`), plus `scripts/follow_up_digest.py` and `scripts/seed_demo.py`.
- Eval, tests & CI ready: 24-enquiry evaluation set (`eval/enquiries.jsonl`, `eval/run_eval.py`), 14 passing pytest checks (90% coverage), and `.github/workflows/ci.yml`.
- Frontend ready: React + Vite admin approval board (`frontend/`) with leads table, filters, editable WhatsApp draft drawer, manual `wa.me` approval button, follow-up digest tab, and test enquiry form.
- Next up: final README polish with measured evaluation results and setup guide.
