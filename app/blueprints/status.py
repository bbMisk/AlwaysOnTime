"""Live NYC Subway status, alerts, accessibility, station directory, and live trains blueprint."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request

from app.models import Station
from app.services.accessibility import fetch_elevator_outages, match_outages_for_station
from app.services.mta_feeds import (
    fetch_live_trains,
    fetch_subway_alerts,
    get_service_status_summary,
)
from app.services.transit_data import CANONICAL_LINE_ORDER, DEFAULT_LINE_COLORS

bp = Blueprint("status", __name__)


@bp.get("/dashboard")
def dashboard_page():
    """Render the Live NYC Subway Dashboard (status board, alerts, ADA, live map)."""
    lines = [
        {
            "id": line,
            "color": DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))[0],
            "text_color": DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))[1],
        }
        for line in CANONICAL_LINE_ORDER
    ]
    return render_template("dashboard.html", all_lines=lines)


@bp.get("/api/status")
def service_status_html():
    """Return per-line live service status as an HTMX HTML fragment."""
    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    summary = get_service_status_summary() if allow_remote else _offline_status_summary()
    return render_template("partials/status_panel.html", status=summary)


@bp.get("/api/status/json")
def service_status_json():
    """Return per-line live service status as JSON."""
    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    summary = get_service_status_summary() if allow_remote else _offline_status_summary()
    return jsonify(summary)


@bp.get("/api/alerts")
def alerts_html():
    """Return active MTA service alerts as an HTMX HTML fragment."""
    alerts_data = _get_filtered_alerts()
    selected_line = (request.args.get("line") or "").strip().upper()
    return render_template("partials/alerts_panel.html", alerts=alerts_data, selected_line=selected_line)


@bp.get("/api/alerts/json")
def alerts_json():
    """Return active MTA service alerts as JSON."""
    return jsonify({"alerts": _get_filtered_alerts()})


@bp.get("/api/accessibility")
def accessibility_html():
    """Return live elevator/escalator outages and ADA stats as HTML fragment."""
    data = _build_accessibility_data()
    return render_template("partials/accessibility_panel.html", data=data)


@bp.get("/api/accessibility/json")
def accessibility_json():
    """Return live elevator/escalator outages and ADA stats as JSON."""
    return jsonify(_build_accessibility_data())


@bp.get("/api/stations")
def api_stations():
    """Return NYC subway stations as JSON (supports line, accessible, and query filters)."""
    line_filter = (request.args.get("line") or "").strip().upper()
    accessible_only = request.args.get("accessible") in ("1", "true", "yes")
    query = (request.args.get("q") or "").strip().lower()

    stations = Station.get_all()
    out: list[dict] = []
    for st in stations:
        lines = [line.strip() for line in (st.get("lines") or "").split(",") if line.strip()]
        if line_filter and line_filter not in lines:
            continue
        if accessible_only and int(st.get("accessible", 0)) < 1:
            continue
        if query and query not in st["name"].lower() and query not in (st.get("borough") or "").lower():
            continue
        out.append({
            "id": st["id"],
            "gtfs_stop_id": st["gtfs_stop_id"],
            "complex_id": st.get("complex_id"),
            "name": st["name"],
            "borough": st.get("borough", ""),
            "branch_line": st.get("branch_line", ""),
            "latitude": st["latitude"],
            "longitude": st["longitude"],
            "lines": lines,
            "accessible": int(st.get("accessible", 0)),
        })
    return jsonify({"stations": out, "count": len(out)})


@bp.get("/api/vehicles")
def api_vehicles():
    """Return real-time NYC subway train positions mapped from GTFS-RT stop_ids."""
    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    if not allow_remote:
        return jsonify({"vehicles": [], "count": 0})
    stations_by_gtfs = {s["gtfs_stop_id"]: s for s in Station.get_all()}
    vehicles = fetch_live_trains(stations_by_gtfs)
    return jsonify({"vehicles": vehicles, "count": len(vehicles)})


def _offline_status_summary() -> dict:
    lines = []
    line_map = {}
    for line in CANONICAL_LINE_ORDER:
        bg, fg = DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))
        entry = {
            "line": line,
            "status": "GOOD SERVICE",
            "severity": "good",
            "color": bg,
            "text_color": fg,
            "alert_count": 0,
            "headline": "",
        }
        lines.append(entry)
        line_map[line] = entry
    return {
        "overall_status": "GOOD SERVICE",
        "subway": {"status": "GOOD SERVICE", "lines": lines},
        "lines": lines,
        "line_map": line_map,
        "counts": {"good_service": len(lines), "delays": 0, "service_change": 0, "planned_work": 0, "suspended": 0},
        "active_alert_count": 0,
        "updated_at": "Offline",
    }


def _get_filtered_alerts() -> list[dict]:
    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    if not allow_remote:
        return []
    include_upcoming = request.args.get("upcoming") in ("1", "true", "yes")
    line_filter = (request.args.get("line") or "").strip().upper()
    limit = min(int(request.args.get("limit", 30)), 100)

    alerts = fetch_subway_alerts(include_upcoming=include_upcoming)
    if line_filter:
        alerts = [a for a in alerts if line_filter in (a.get("lines") or [])]
    return alerts[:limit]


def _build_accessibility_data() -> dict:
    stations = Station.get_all()
    full_ada = [s for s in stations if int(s.get("accessible", 0)) == 1]
    partial_ada = [s for s in stations if int(s.get("accessible", 0)) == 2]

    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    outages = fetch_elevator_outages(include_upcoming=False) if allow_remote else []
    elevator_outages = [o for o in outages if o.get("is_elevator")]
    escalator_outages = [o for o in outages if not o.get("is_elevator")]

    station_outages_list = []
    for st in full_ada + partial_ada:
        matched = match_outages_for_station(st["name"], st.get("lines", ""), elevator_outages)
        if matched:
            station_outages_list.append({
                "id": st["id"],
                "name": st["name"],
                "borough": st.get("borough", ""),
                "lines": [line.strip() for line in (st.get("lines") or "").split(",") if line.strip()],
                "outages": matched,
            })

    return {
        "total_stations": len(stations),
        "accessible_stations": len(full_ada) + len(partial_ada),
        "fully_accessible": len(full_ada),
        "partially_accessible": len(partial_ada),
        "active_elevator_outages": len(elevator_outages),
        "active_escalator_outages": len(escalator_outages),
        "outages": elevator_outages[:25],
        "affected_stations": station_outages_list[:20],
    }
