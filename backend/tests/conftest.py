"""Shared isolated offline fixtures for AlwaysOnTime v3 backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        AOT_ENV="test",
        AOT_SECRET_KEY="test-secret-key-v3",
        AOT_DATABASE_PATH=str(tmp_path / "test_v3.db"),
        AOT_ALLOW_REMOTE=False,
        AOT_ALLOW_LIVE_SEED=False,
    )


@pytest.fixture()
def client(test_settings: Settings):
    app = create_app(test_settings)
    with TestClient(app) as tc:
        yield tc
