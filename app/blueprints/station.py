"""Station detail page and exact station-filtered real-time departures."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, jsonify, render_template, request

from app.models import Station, StationEntrance
from app.services.accessibility import fetch_elevator_outages, match_outages_for_station
from app.services.mta_feeds import fetch_station_arrivals, fetch_subway_alerts
from app.services.transit_data import DEFAULT_LINE_COLORS

bp = Blueprint("station", __name__)


def _station_arrivals_grouped(station: dict) -> dict:
    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    if not allow_remote:
        arrivals = []
    else:
        stations_by_gtfs = {s["gtfs_stop_id"]: s for s in Station.get_all()}
        arrivals = fetch_station_arrivals(
            gtfs_stop_id=station["gtfs_stop_id"],
            station_lines=station.get("lines") or "",
            north_label=station.get("north_label") or "Northbound / Uptown",
            south_label=station.get("south_label") or "Southbound / Downtown",
            stations_by_gtfs=stations_by_gtfs,
            limit=30,
        )

    northbound = [a for a in arrivals if a.get("direction") == "N"][:10]
    southbound = [a for a in arrivals if a.get("direction") == "S"][:10]
    other = [a for a in arrivals if a.get("direction") not in ("N", "S")][:10]

    return {
        "arrivals": arrivals[:20],
        "northbound": northbound,
        "southbound": southbound,
        "other": other,
        "north_label": station.get("north_label") or "Northbound / Uptown",
        "south_label": station.get("south_label") or "Southbound / Downtown",
    }


@bp.get("/station/<int:station_id>")
def station_detail(station_id: int):
    """Display station detail page with live departures, entrances, transfers, and elevator status."""
    station = Station.get_by_id(station_id)
    if not station:
        abort(404)

    entrances = StationEntrance.get_by_station(station_id)
    siblings = [
        s for s in Station.get_by_complex(station.get("complex_id") or "")
        if s["id"] != station_id
    ]

    lines_list = [line.strip() for line in (station.get("lines") or "").split(",") if line.strip()]
    line_badges = [
        {
            "id": line,
            "color": DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))[0],
            "text_color": DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))[1],
        }
        for line in lines_list
    ]

    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    outages = (
        match_outages_for_station(station["name"], lines_list, fetch_elevator_outages(include_upcoming=False))
        if allow_remote
        else []
    )
    station_alerts = []
    if allow_remote and lines_list:
        line_set = set(lines_list)
        for alert in fetch_subway_alerts(include_upcoming=False):
            if line_set & set(alert.get("lines") or []):
                station_alerts.append(alert)

    return render_template(
        "station.html",
        station=station,
        line_badges=line_badges,
        entrances=entrances,
        siblings=siblings,
        elevator_outages=outages,
        station_alerts=station_alerts[:6],
    )


@bp.get("/api/station/<int:station_id>/arrivals")
def station_arrivals(station_id: int):
    """Return exact station-filtered live arrivals as HTMX HTML fragment or JSON."""
    station = Station.get_by_id(station_id)
    if not station:
        if request.args.get("format") == "json":
            return jsonify({"error": "Station not found"}), 404
        abort(404)

    grouped = _station_arrivals_grouped(station)
    if request.args.get("format") == "json":
        return jsonify({
            "station_id": station_id,
            "gtfs_stop_id": station["gtfs_stop_id"],
            "station_name": station["name"],
            **grouped,
        })

    return render_template("partials/arrivals_panel.html", **grouped)
