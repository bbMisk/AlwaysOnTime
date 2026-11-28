"""FastAPI v1 integration, security, Arrive-By routing, favorites isolation, and OpenAPI tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_and_security_headers(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["stations"] >= 480
    assert body["track_shapes"] >= 35
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "SAMEORIGIN"


def test_network_and_stations_api(client: TestClient) -> None:
    shapes = client.get("/api/v1/network/shapes")
    assert shapes.status_code == 200
    assert shapes.json()["type"] == "FeatureCollection"
    assert len(shapes.json()["features"]) >= 35

    stations = client.get("/api/v1/stations?line=L&accessible=true")
    assert stations.status_code == 200
    items = stations.json()
    assert len(items) >= 5
    assert all("L" in s["lines"] and s["accessible"] >= 1 for s in items)

    st_id = items[0]["id"]
    detail = client.get(f"/api/v1/stations/{st_id}")
    assert detail.status_code == 200
    assert detail.json()["station"]["id"] == st_id
    assert client.get("/api/v1/stations/999999").status_code == 404

    acc = client.get("/api/v1/network/accessibility").json()
    assert acc["accessible_stations"] >= 150


def test_route_plan_leave_now_and_arrive_by(client: TestClient) -> None:
    search = client.get("/api/v1/routes/search?q=times")
    assert search.status_code == 200
    assert len(search.json()) >= 1

    resp = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": "NYU Tandon",
            "origin_lat": 40.6942,
            "origin_lon": -73.9866,
            "destination": "Columbia University",
            "dest_lat": 40.8075,
            "dest_lon": -73.9626,
            "mode": "arrive_by",
            "arrive_by": "09:00",
            "buffer_profile": "zero_risk",
        },
    )
    assert resp.status_code == 200
    plan = resp.json()
    assert plan["mode"] == "arrive_by"
    assert len(plan["routes"]) >= 2
    first = plan["routes"][0]
    assert first["leave_by"]["target_arrival_time"] == "9:00 AM"
    assert first["leave_by"]["backup_meets_target"] is True
    assert first["leave_by"]["leave_by_epoch"] is not None
    assert first["leave_by"]["target_arrival_epoch"] is not None
    assert first["leave_by"]["backup_arrival_epoch"] <= first["leave_by"]["target_arrival_epoch"]
    assert len(first["segments"][0]["geometry"]) >= 2

    # Tight profile produces a later leave time than zero_risk for the same target
    resp_tight = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": "NYU Tandon",
            "origin_lat": 40.6942,
            "origin_lon": -73.9866,
            "destination": "Columbia University",
            "dest_lat": 40.8075,
            "dest_lon": -73.9626,
            "mode": "arrive_by",
            "arrive_by": "09:00",
            "buffer_profile": "tight",
        },
    )
    assert resp_tight.status_code == 200
    tight_first = resp_tight.json()["routes"][0]
    assert tight_first["leave_by"]["buffer_applied_min"] < first["leave_by"]["buffer_applied_min"]


def test_auth_rejects_forged_tokens_and_isolates_guest_favorites(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as c1, TestClient(app) as c2:
        # Unconfigured Firebase rejects login with 503
        assert c1.post("/api/v1/auth/login", json={"token": "forged"}).status_code == 503
        assert c1.get("/api/v1/auth/status").json()["authenticated"] is False

        # Guest 1 saves a line and a station
        stations = c1.get("/api/v1/stations?q=Times").json()
        st_id = stations[0]["id"]
        r1 = c1.post("/api/v1/favorites", json={"station_id": st_id})
        assert r1.status_code == 201
        fav_id = r1.json()["id"]

        # Duplicate is idempotent (200)
        assert c1.post("/api/v1/favorites", json={"station_id": st_id}).status_code == 200
        assert c1.post("/api/v1/favorites", json={"route_id": "A"}).status_code == 201

        assert len(c1.get("/api/v1/favorites").json()) == 2
        # Guest 2 cannot see or delete Guest 1's favorites
        assert len(c2.get("/api/v1/favorites").json()) == 0
        assert c2.delete(f"/api/v1/favorites/{fav_id}").status_code == 404

        assert c1.delete(f"/api/v1/favorites/{fav_id}").status_code == 200


def test_etag_304_and_gzip_compression(client: TestClient) -> None:
    shapes = client.get("/api/v1/network/shapes", headers={"Accept-Encoding": "gzip"})
    assert shapes.status_code == 200
    assert shapes.headers.get("content-encoding") == "gzip"
    etag = shapes.headers.get("etag")
    assert etag
    assert "max-age=3600" in shapes.headers.get("cache-control", "")

    not_mod = client.get("/api/v1/network/shapes", headers={"If-None-Match": etag})
    assert not_mod.status_code == 304
    assert not_mod.content == b""

    stations = client.get("/api/v1/stations", headers={"Accept-Encoding": "gzip"})
    assert stations.status_code == 200
    assert stations.headers.get("content-encoding") == "gzip"
    st_etag = stations.headers.get("etag")
    assert st_etag
    assert client.get("/api/v1/stations", headers={"If-None-Match": st_etag}).status_code == 304


def test_route_plan_strict_validation_and_error_paths(client: TestClient) -> None:
    # Half-specified origin coordinates rejected cleanly (422)
    r_half = client.post(
        "/api/v1/routes/plan",
        json={"origin": "Times Sq", "origin_lat": 40.75, "destination": "Columbia"},
    )
    assert r_half.status_code == 422

    # Invalid arrive_by format rejected cleanly (422)
    r_bad_time = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": "Times Sq",
            "origin_lat": 40.758,
            "origin_lon": -73.9855,
            "destination": "Columbia",
            "dest_lat": 40.8075,
            "dest_lon": -73.9626,
            "mode": "arrive_by",
            "arrive_by": "25:99",
        },
    )
    assert r_bad_time.status_code == 422

    # Out-of-NYC coordinates return clean 400 error JSON
    r_far = client.post(
        "/api/v1/routes/plan",
        json={
            "origin": "Null Island",
            "origin_lat": 0.0,
            "origin_lon": 0.0,
            "destination": "Columbia",
            "dest_lat": 40.8075,
            "dest_lon": -73.9626,
        },
    )
    assert r_far.status_code == 400
    assert "detail" in r_far.json()


def test_saved_commutes_crud_isolation_and_live_preview(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as c1, TestClient(app) as c2:
        created = c1.post(
            "/api/v1/commutes",
            json={
                "name": "Morning Class",
                "origin_label": "NYU Tandon",
                "origin_lat": 40.6942,
                "origin_lon": -73.9866,
                "dest_label": "Columbia University",
                "dest_lat": 40.8075,
                "dest_lon": -73.9626,
                "mode": "arrive_by",
                "arrive_by": "09:00",
                "buffer_profile": "zero_risk",
            },
        )
        assert created.status_code == 201
        cid = created.json()["id"]

        assert len(c1.get("/api/v1/commutes").json()) == 1
        assert len(c2.get("/api/v1/commutes").json()) == 0
        assert c2.delete(f"/api/v1/commutes/{cid}").status_code == 404

        live = c1.get("/api/v1/commutes/live")
        assert live.status_code == 200
        previews = live.json()
        assert len(previews) == 1
        assert previews[0]["commute"]["name"] == "Morning Class"
        assert previews[0]["leave_by_time"] != "—"
        assert previews[0]["total_min"] > 0

        assert c1.delete(f"/api/v1/commutes/{cid}").status_code == 200
        assert c1.get("/api/v1/commutes").json() == []
