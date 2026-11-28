"""Authentication security tests, guest session isolation, favorites CRUD, and personalized alerts."""

from __future__ import annotations

from app.blueprints import alerts as alerts_bp
from app.models import Station


def test_forged_login_rejected_when_firebase_unconfigured(client):
    resp = client.post("/api/auth/login", json={"token": "forged-jwt", "user_id": "victim_admin"})
    assert resp.status_code == 503

    status = client.get("/api/auth/status").get_json()
    assert status["authenticated"] is False


def test_forged_login_rejected_with_401_when_firebase_enabled(app, monkeypatch):
    app.config["FIREBASE_INITIALIZED"] = True
    from app.blueprints import auth as auth_bp

    monkeypatch.setattr(auth_bp, "verify_firebase_token", lambda tok: None)
    client = app.test_client()

    resp = client.post("/api/auth/login", json={"token": "bad-token", "user_id": "victim"})
    assert resp.status_code == 401
    assert client.get("/api/auth/status").get_json()["authenticated"] is False


def test_guest_favorites_are_isolated_between_sessions(app):
    c1 = app.test_client()
    c2 = app.test_client()

    with app.app_context():
        tsq = Station.get_by_gtfs_id("127")
        assert tsq is not None
        tsq_id = tsq["id"]

    # Client 1 saves Times Sq station and line Q
    r1 = c1.post("/api/favorites", json={"station_id": tsq_id})
    assert r1.status_code == 201
    fav_id = r1.get_json()["id"]

    # Duplicate save is idempotent
    r_dup = c1.post("/api/favorites", json={"station_id": tsq_id})
    assert r_dup.status_code == 200
    assert r_dup.get_json()["already_exists"] is True

    r_line = c1.post("/api/favorites", json={"route_id": "Q"})
    assert r_line.status_code == 201

    assert len(c1.get("/api/favorites").get_json()["favorites"]) == 2
    # Client 2 must NOT see or be able to delete Client 1's favorites
    assert len(c2.get("/api/favorites").get_json()["favorites"]) == 0
    assert c2.delete(f"/api/favorites/{fav_id}").status_code == 404

    # Client 1 can delete its own favorite
    assert c1.delete(f"/api/favorites/{fav_id}").status_code == 200


def test_personalized_alerts_match_favorite_station_lines(app, monkeypatch):
    app.config["ALLOW_REMOTE_NETWORK"] = True
    monkeypatch.setattr(
        alerts_bp,
        "fetch_subway_alerts",
        lambda include_upcoming=False: [
            {
                "id": "a1",
                "header": "[2] trains are delayed.",
                "description": "",
                "alert_type": "Delays",
                "category": "DELAYS",
                "severity": "warning",
                "lines": ["2"],
                "affected_lines": "2",
            },
            {
                "id": "a2",
                "header": "[G] trains are delayed.",
                "description": "",
                "alert_type": "Delays",
                "category": "DELAYS",
                "severity": "warning",
                "lines": ["G"],
                "affected_lines": "G",
            },
        ],
    )
    monkeypatch.setattr(alerts_bp, "fetch_elevator_outages", lambda include_upcoming=False: [])

    client = app.test_client()
    with app.app_context():
        tsq = Station.get_by_gtfs_id("127")  # lines: 1,2,3
        tsq_id = tsq["id"]

    client.post("/api/favorites", json={"station_id": tsq_id})
    resp = client.get("/api/favorites/alerts?format=json")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["has_favorites"] is True
    # Must match the [2] train alert via favorite station's lines, NOT [G]
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["id"] == "a1"
