# lead-pipeline-automation

A local-business lead intake and follow-up pipeline built around one firm rule: **AI drafts, a human sends.**

Enquiries are saved raw before any extraction runs, deduplicated by normalized phone number, qualified into structured fields (flagging vague messages instead of guessing), and paired with a stage-aware WhatsApp reply draft. The app **never auto-sends** messages — it only creates a prefilled `wa.me` link after a human reviews, edits if needed, and clicks approve.

## How It Works

```text
Enquiry (POST /intake)
  -> 1. Validate payload (422 saves nothing)
  -> 2. Raw-save-first commit to SQLite + phone dedup (24h window)
  -> 3. Extract structured fields (deterministic default or optional LLM)
        └─ crash? Keep raw row with extraction_status="failed_fallback"
        └─ vague? Set low_info_flag=true instead of guessing budget/urgency
  -> 4. Draft stage-aware WhatsApp reply (checked against banned claims)
  -> 5. Human reviews/edits in React board & approves -> returns wa.me link
  -> 6. Daily follow-up digest flags stale active leads by stage
```

## 24-Enquiry Evaluation

Run offline against 24 invented local-business enquiries (`eval/enquiries.jsonl`), including English, Romanized Nepali, Devanagari Nepali, urgent requests, and vague messages like `"price?"` and `"details pls"`.

| Metric | Result | Notes |
| --- | --- | --- |
| `business_type` accuracy | **23 / 24 (95.8%)** | Missed `E04` (`"haircut slots"` without the word `"salon"`) |
| `need` accuracy | **24 / 24 (100.0%)** | Booking, WhatsApp automation, QR menu, POS, ads, Maps, website |
| `budget_signal` accuracy | **23 / 24 (95.8%)** | `E08` said `"our price list"` (triggered `asking_price`) |
| `urgency` accuracy | **24 / 24 (100.0%)** | High / medium / low / unknown |
| `low_info_flag` | **100.0% P / R / F1** | TP=5, FP=0, FN=0, TN=19 |
| Banned-claim violations | **0** | Checked against invented prices, fake ROI guarantees, and rushed promises |

Reproduce anytime:

```bash
python eval/run_eval.py
```

Raw outputs are written to `eval/results.json` and `eval/results.txt`.

## Honest Notes on Defaults vs. Optional Integrations

- **Storage:** SQLite (`leads.db`) is the working default and source of truth. `OptionalGoogleSheetsAdapter` in `app/storage.py` is an env-gated stub (`GOOGLE_SHEETS_ENABLED=false` by default) that honestly reports `disabled` / `unconfigured` / `missing_credentials` / `driver_missing` instead of pretending to sync. CSV export (`GET /export/csv`) works out of the box with formula-injection neutralization.
- **Extraction:** The default `LLM_PROVIDER=deterministic` uses careful rule-based extraction with strict Pydantic validation so the full pipeline, tests, and eval run deterministically offline. Set `LLM_PROVIDER=ollama` or `openai_compat` (see `.env.example`) to route extraction through a live model with 1 automatic JSON repair retry and deterministic fallback on failure.

## Privacy Note

Every business name, message, and phone number (`9779800000001`–`9779800000099`) in this repository, seed script, test suite, and evaluation dataset is **100% invented placeholder data**. No real owner messages or private numbers are stored here.

## Quickstart

### Backend + tests

```bash
cp .env.example .env
pip install -r requirements.txt
pytest --cov=app --cov-report=term-missing
python scripts/seed_demo.py
uvicorn app.main:app --reload
```

Key endpoints: `GET /health`, `POST /intake`, `GET /leads`, `GET /leads/{id}`, `PATCH /leads/{id}/stage`, `POST /leads/{id}/approve-draft`, `GET /digest/follow-ups?stale_days=3`, `GET /export/csv`.

### Follow-up digest CLI

```bash
python scripts/follow_up_digest.py --stale-days 3
python scripts/follow_up_digest.py --stale-days 3 --json
```

### Frontend approval board

Live UI (Vercel): https://lead-pipeline-automation-ui.vercel.app

When `VITE_API_URL` is not configured on a hosted deployment (or when the local backend is unreachable), the frontend automatically activates **Browser Demo Mode** (`frontend/src/demoBackend.js`), seeding `localStorage` with 6 invented demo leads and supporting enquiry submission, phone deduplication, deterministic qualification, low-info flagging, WhatsApp draft approval (`wa.me` links), follow-up digest, and client-side CSV export.

```bash
cd frontend
pnpm install
pnpm run dev
```

Build check: `pnpm run build` (uses `react`, `react-dom`, `vite`, and `@vitejs/plugin-react` only).

## Deployment

### Frontend (Vercel)

The `frontend/` app uses `frontend/vercel.json` for SPA fallback and reads the backend URL from `VITE_API_URL` (defaulting to `http://127.0.0.1:8000` in local dev):

1. Set `VITE_API_URL` in the Vercel project environment variables to your deployed backend URL (e.g. `https://lead-pipeline-automation-api.onrender.com`).
2. Deploy from `frontend/`:

```bash
cd frontend
vercel --prod --yes --name lead-pipeline-automation-ui
```

### Backend (Render / Railway)

- **Render (`render.yaml`):** Connect this repository as a Render Blueprint or Python Web Service (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check at `/health`).
- **Railway (`railway.toml`):** Connect this repository to Railway; `railway.toml` configures Nixpacks build, `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, and `/health` health check.
- Set `CORS_ORIGINS` on the backend to include your Vercel frontend URL (`https://lead-pipeline-automation-ui.vercel.app`).
- Optional integrations (`LLM_PROVIDER=ollama` / `openai_compat`, `GOOGLE_SHEETS_ENABLED=true`) can be configured via the environment variables listed in `.env.example` and `render.yaml`.
