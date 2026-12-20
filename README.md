# lead-pipeline-automation

A local-business lead intake and follow-up pipeline designed around one simple rule: **AI drafts, a human sends.**

Enquiries are saved raw before any extraction runs, deduplicated by normalized phone number, qualified into structured fields (flagging vague messages instead of guessing), and paired with a stage-aware WhatsApp reply draft. Nothing is ever auto-sent.

## Status

Initial scaffold committed. Next up: SQLAlchemy models, raw-save-first storage, deduplication, extraction, drafting, FastAPI API, evaluation harness, and the React approval board.
