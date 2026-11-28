"""Shared pytest fixtures for fast, isolated, offline-safe AlwaysOnTime tests."""

from __future__ import annotations

import pytest

from app.factory import create_app
from app.services import accessibility, mta_feeds, routing


@pytest.fixture()
def app(tmp_path):
    """Create a fresh Flask app backed by an isolated SQLite database."""
    mta_feeds.clear_caches()
    accessibility.clear_cache()
    routing.reset_graph_cache()

    db_file = tmp_path / "test_alwaysontime.db"
    flask_app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(db_file),
            "SECRET_KEY": "test-secret-key",
            "ALLOW_LIVE_SEED": False,
            "ALLOW_REMOTE_NETWORK": False,
        }
    )
    yield flask_app

    routing.reset_graph_cache()
    mta_feeds.clear_caches()
    accessibility.clear_cache()


@pytest.fixture()
def client(app):
    return app.test_client()
