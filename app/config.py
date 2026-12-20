"""Environment-backed runtime settings with safe offline defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    dedup_window_hours: int
    default_stale_days: int
    llm_provider: str
    llm_base_url: str
    llm_model: str
    llm_api_key: str
    llm_timeout_seconds: float
    google_sheets_enabled: bool
    google_sheets_id: str
    google_sheets_worksheet: str
    google_sheets_credentials_path: str
    cors_origins: tuple[str, ...]


def load_settings() -> Settings:
    raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = tuple(origin.strip() for origin in raw_origins.split(",") if origin.strip())
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./leads.db"),
        dedup_window_hours=int(os.getenv("DEDUP_WINDOW_HOURS", "24")),
        default_stale_days=int(os.getenv("DEFAULT_STALE_DAYS", "3")),
        llm_provider=os.getenv("LLM_PROVIDER", "deterministic").strip().lower(),
        llm_base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434").rstrip("/"),
        llm_model=os.getenv("LLM_MODEL", "llama3.2:3b").strip(),
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "15")),
        google_sheets_enabled=os.getenv("GOOGLE_SHEETS_ENABLED", "false").strip().lower()
        in {"1", "true", "yes"},
        google_sheets_id=os.getenv("GOOGLE_SHEETS_ID", "").strip(),
        google_sheets_worksheet=os.getenv("GOOGLE_SHEETS_WORKSHEET", "Leads").strip(),
        google_sheets_credentials_path=os.getenv("GOOGLE_SHEETS_CREDENTIALS_PATH", "").strip(),
        cors_origins=origins,
    )
