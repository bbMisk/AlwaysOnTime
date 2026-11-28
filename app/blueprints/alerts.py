"""Personalized alerts blueprint matching BOTH favorite stations' lines and watched lines."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request

from app.blueprints.auth import get_or_create_user_id
from app.models import Favorite
from app.services.accessibility import fetch_elevator_outages, match_outages_for_station
from app.services.mta_feeds import fetch_subway_alerts

bp = Blueprint("alerts", __name__)


@bp.get("/api/favorites/alerts")
def favorite_alerts():
    """Return active MTA alerts & elevator outages affecting the user's favorite stations and lines."""
    user_id = get_or_create_user_id()
    favorites = Favorite.list_for_user(user_id)

    watched_lines: set[str] = set()
    favorite_stations: list[dict] = []

    for fav in favorites:
        if fav.get("route_id"):
            watched_lines.add(fav["route_id"].strip().upper())
        if fav.get("station_id") and fav.get("station_name"):
            favorite_stations.append(fav)
            for line in (fav.get("lines") or "").split(","):
                if line.strip():
                    watched_lines.add(line.strip().upper())

    if not watched_lines and not favorite_stations:
        if request.args.get("format") == "json":
            return jsonify({"alerts": [], "elevator_outages": [], "has_favorites": False})
        return render_template(
            "partials/favorites_alerts_panel.html",
            alerts=[],
            elevator_outages=[],
            has_favorites=False,
        )

    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    relevant_alerts: list[dict] = []
    relevant_outages: list[dict] = []

    if allow_remote:
        all_alerts = fetch_subway_alerts(include_upcoming=False)
        for alert in all_alerts:
            alert_lines = set(alert.get("lines") or [])
            overlap = sorted(watched_lines & alert_lines)
            if overlap:
                item = dict(alert)
                item["matched_lines"] = overlap
                relevant_alerts.append(item)

        if favorite_stations:
            all_outages = fetch_elevator_outages(include_upcoming=False)
            seen_eq: set[str] = set()
            for st in favorite_stations:
                for out in match_outages_for_station(st["station_name"], st.get("lines") or "", all_outages):
                    if out["equipment"] not in seen_eq:
                        seen_eq.add(out["equipment"])
                        relevant_outages.append({**out, "matched_station": st["station_name"], "station_id": st["station_id"]})

    if request.args.get("format") == "json":
        return jsonify({
            "alerts": relevant_alerts[:20],
            "elevator_outages": relevant_outages[:10],
            "watched_lines": sorted(watched_lines),
            "has_favorites": True,
        })

    return render_template(
        "partials/favorites_alerts_panel.html",
        alerts=relevant_alerts[:15],
        elevator_outages=relevant_outages[:8],
        has_favorites=True,
    )
