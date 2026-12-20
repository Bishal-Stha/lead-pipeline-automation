# lead-pipeline-automation

A local-business lead intake and follow-up pipeline designed around one simple rule: **AI drafts, a human sends.**

Enquiries are saved raw before any extraction runs, deduplicated by normalized phone number, qualified into structured fields (flagging vague messages instead of guessing), and paired with a stage-aware WhatsApp reply draft. Nothing is ever auto-sent.

## Status

- Models & storage ready: SQLite schema (`leads` + `events`), raw-save-first persistence, normalized-phone deduplication, CSV export, and an optional env-gated Google Sheets adapter stub.
- Next up: extraction module, stage-aware WhatsApp drafter, FastAPI endpoints, evaluation harness, and React approval board.
