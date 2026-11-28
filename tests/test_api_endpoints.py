"""End-to-end Flask HTML page and JSON API contract tests."""

from __future__ import annotations

from app.models import Station


def test_all_pages_render_200(app, client):
    with app.app_context():
        tsq = Station.get_by_gtfs_id("127")
        tsq_id = tsq["id"]

    for path in ("/", "/route", "/dashboard", "/favorites", "/login", f"/station/{tsq_id}"):
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed on {path}"
        assert b"AlwaysOnTime" in resp.data


def test_station_and_search_apis(app, client):
    # Station directory filter
    resp = client.get("/api/stations?line=L&accessible=1")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["count"] >= 5
    for st in data["stations"]:
        assert "L" in st["lines"]
        assert st["accessible"] >= 1

    # Autocomplete search finds local stations and landmarks offline
    s_resp = client.get("/api/route/search?q=times")
    assert s_resp.status_code == 200
    results = s_resp.get_json()["results"]
    assert len(results) >= 1
    assert any("Times" in r["name"] for r in results)

    # Reverse geocode validates coordinates
    assert client.get("/api/route/reverse").status_code == 400
    rev = client.get("/api/route/reverse?lat=40.758&lon=-73.985")
    assert rev.status_code == 200
    assert rev.get_json()["latitude"] == 40.758


def test_route_plan_api_endpoint(client):
    # Missing fields -> 400
    assert client.post("/api/route/plan", json={"origin": ""}).status_code == 400

    # Valid NYC landmark coordinates -> 200 with structured multi-strategy routes
    resp = client.post(
        "/api/route/plan",
        json={
            "origin": "NYU Stern",
            "origin_lat": 40.7290,
            "origin_lon": -73.9965,
            "destination": "Times Square",
            "dest_lat": 40.7580,
            "dest_lon": -73.9855,
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert len(body["routes"]) >= 2
    first = body["routes"][0]
    assert "segments" in first
    assert "reliability_score" in first
    assert "catchability" in first
    assert "trains" in first


def test_status_alerts_accessibility_and_arrivals_apis(app, client):
    with app.app_context():
        tsq = Station.get_by_gtfs_id("127")
        tsq_id = tsq["id"]

    assert client.get("/api/status").status_code == 200
    st_json = client.get("/api/status/json").get_json()
    assert len(st_json["lines"]) >= 20

    assert client.get("/api/alerts").status_code == 200
    assert "alerts" in client.get("/api/alerts/json").get_json()

    assert client.get("/api/accessibility").status_code == 200
    acc = client.get("/api/accessibility/json").get_json()
    assert acc["accessible_stations"] >= 150

    assert client.get("/api/vehicles").status_code == 200
    assert client.get(f"/api/station/{tsq_id}/arrivals").status_code == 200
    arr_json = client.get(f"/api/station/{tsq_id}/arrivals?format=json").get_json()
    assert arr_json["gtfs_stop_id"] == "127"
    assert client.get("/api/station/999999/arrivals?format=json").status_code == 404
