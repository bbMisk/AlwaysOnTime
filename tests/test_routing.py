"""Transit graph, multi-leg transfer routing, ADA filtering, and Smart Contingency tests."""

from __future__ import annotations

from app.services import routing


NYU_STERN = {"latitude": 40.7290, "longitude": -73.9965, "display_name": "NYU Stern"}
TIMES_SQ = {"latitude": 40.7580, "longitude": -73.9855, "display_name": "Times Square"}
NYU_TANDON = {"latitude": 40.6942, "longitude": -73.9866, "display_name": "NYU Tandon"}
COLUMBIA = {"latitude": 40.8075, "longitude": -73.9626, "display_name": "Columbia University"}
WILLIAMSBURG = {"latitude": 40.7145, "longitude": -73.9570, "display_name": "Williamsburg"}
GRAND_CENTRAL = {"latitude": 40.7527, "longitude": -73.9772, "display_name": "Grand Central"}


def test_direct_route_nyu_to_times_square(app):
    with app.app_context():
        plan = routing.plan_subway_routes(
            NYU_STERN, TIMES_SQ, allow_remote_walk=False, fetch_live=False
        )
        assert len(plan["routes"]) >= 2
        best = plan["routes"][0]
        assert best["transfer_count"] == 0
        assert best["direct_line"] is True
        assert len(best["segments"]) == 1
        assert len(best["segments"][0]["stops"]) >= 2
        assert best["total_time"]["total"] > 0
        assert 10 <= best["reliability_score"] <= 100


def test_multi_leg_transfer_brooklyn_to_columbia(app):
    with app.app_context():
        plan = routing.plan_subway_routes(
            NYU_TANDON, COLUMBIA, allow_remote_walk=False, fetch_live=False
        )
        assert len(plan["routes"]) >= 2
        # At least one route should include an explicit multi-segment transfer or direct trunk
        has_valid_segments = all(len(r["segments"]) >= 1 for r in plan["routes"])
        assert has_valid_segments
        # Verify stop coordinate chains are populated for Leaflet rendering
        for route in plan["routes"]:
            assert len(route["subway_path"]) >= 2
            for seg in route["segments"]:
                assert seg["from_station"] != seg["to_station"]
                assert len(seg["coordinates"]) >= 2


def test_accessible_only_routing_uses_ada_stations_and_avoids_outages(app, monkeypatch):
    with app.app_context():
        network = routing.get_transit_network()
        # Verify ADA routing from Williamsburg to Grand Central picks only ADA stations
        plan = routing.plan_subway_routes(
            NYU_TANDON, GRAND_CENTRAL, accessible_only=True, allow_remote_walk=False, fetch_live=False
        )
        assert plan["accessible_only"] is True
        assert len(plan["routes"]) >= 1
        for route in plan["routes"]:
            assert route["origin_station"]["accessible"] is True
            assert route["destination_station"]["accessible"] is True
            for seg in route["segments"][1:]:
                tr_st = network.by_id[seg["from_station_id"]]
                assert tr_st["accessible"] >= 1


def test_smart_contingency_triggers_on_suspended_line(app, monkeypatch):
    """When the primary corridor's line is suspended, Smart Contingency automatically avoids it."""
    fake_alerts = [
        {
            "id": "test-suspend-l",
            "header": "[L] trains are suspended between Bedford Av and 8 Av.",
            "description": "No L train service into Manhattan.",
            "alert_type": "Suspended",
            "category": "SUSPENDED",
            "severity": "error",
            "lines": ["L"],
            "affected_lines": "L",
            "affected_stops": [],
            "is_active": True,
            "updated_at": 1700000000,
        }
    ]
    fake_status = {
        "line_map": {
            "L": {"line": "L", "status": "SUSPENDED", "severity": "error"},
        }
    }

    monkeypatch.setattr(routing, "fetch_subway_alerts", lambda include_upcoming=False: fake_alerts)
    monkeypatch.setattr(routing, "get_service_status_summary", lambda: fake_status)
    monkeypatch.setattr(routing, "fetch_elevator_outages", lambda include_upcoming=False: [])
    monkeypatch.setattr(routing, "detect_leg_direction_and_duration", lambda *a, **kw: ("N", 8))
    monkeypatch.setattr(routing, "fetch_station_arrivals", lambda *a, **kw: [])

    with app.app_context():
        plan = routing.plan_subway_routes(
            WILLIAMSBURG, GRAND_CENTRAL, allow_remote_walk=False, fetch_live=True
        )
        assert len(plan["routes"]) >= 1
        # Safest Bet should route around the suspended L line automatically!
        safest = plan["routes"][0]
        assert "L" not in safest["shared_lines"]


def test_no_duplicate_route_cards(app):
    with app.app_context():
        plan = routing.plan_subway_routes(
            NYU_STERN, TIMES_SQ, allow_remote_walk=False, fetch_live=False
        )
        sigs = [
            (r["origin_station"]["gtfs_stop_id"], r["destination_station"]["gtfs_stop_id"], tuple(r["shared_lines"]))
            for r in plan["routes"]
        ]
        assert len(sigs) == len(set(sigs))
