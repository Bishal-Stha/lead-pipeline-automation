"""Shared pytest fixtures using isolated temporary SQLite databases."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_test_settings(tmp_path: Path, **overrides) -> Settings:
    defaults = dict(
        database_url=f"sqlite:///{tmp_path / 'test_leads.db'}",
        dedup_window_hours=24,
        default_stale_days=3,
        llm_provider="deterministic",
        llm_base_url="http://localhost:11434",
        llm_model="llama3.2:3b",
        llm_api_key="",
        llm_timeout_seconds=5.0,
        google_sheets_enabled=False,
        google_sheets_id="",
        google_sheets_worksheet="Leads",
        google_sheets_credentials_path="",
        cors_origins=("http://localhost:5173",),
    )
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    cfg = make_test_settings(tmp_path)
    api = create_app(settings=cfg)
    with TestClient(api) as test_client:
        yield test_client
