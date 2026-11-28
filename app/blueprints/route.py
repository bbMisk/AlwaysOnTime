"""Route planner blueprint: page view, autocomplete search, reverse geocode, and trip planning."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request

from app.services.geocoding import geocode_address, reverse_geocode, search_locations
from app.services.routing import plan_subway_routes

bp = Blueprint("route", __name__)


@bp.get("/route")
def route_planner():
    """Render the main NYC Subway Route Planner."""
    return render_template("route.html")


@bp.get("/api/route/search")
def api_search_locations():
    """Autocomplete NYC subway stations, landmarks, and street addresses."""
    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify({"results": []})
    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    results = search_locations(query, include_remote=allow_remote, limit=10)
    return jsonify({"results": results})


@bp.get("/api/route/reverse")
def api_reverse_geocode():
    """Reverse geocode lat/lon coordinates into a concise NYC address."""
    try:
        lat = float(request.args["lat"])
        lon = float(request.args["lon"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid lat and lon query parameters are required"}), 400

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify({"error": "Coordinates out of range"}), 400

    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))
    address = reverse_geocode(lat, lon) if allow_remote else None
    return jsonify({
        "latitude": lat,
        "longitude": lon,
        "display_name": address or f"Location ({lat:.4f}, {lon:.4f})",
    })


def _resolve_endpoint(
    raw_value: str | None,
    lat: float | None,
    lon: float | None,
    label: str | None,
    allow_remote: bool,
) -> dict | None:
    if lat is not None and lon is not None:
        try:
            lat_f, lon_f = float(lat), float(lon)
            if -90 <= lat_f <= 90 and -180 <= lon_f <= 180:
                display = (label or "").strip()
                if not display and allow_remote:
                    display = reverse_geocode(lat_f, lon_f) or ""
                if not display:
                    display = f"Pinned Location ({lat_f:.4f}, {lon_f:.4f})"
                return {"latitude": lat_f, "longitude": lon_f, "display_name": display}
        except (TypeError, ValueError):
            pass

    if not raw_value:
        return None
    return geocode_address(raw_value)


@bp.post("/api/route/plan")
def api_plan_route():
    """Plan reliable multi-strategy NYC subway routes between origin and destination."""
    data = request.get_json(silent=True) or {}
    origin = (data.get("origin") or "").strip()
    destination = (data.get("destination") or "").strip()
    accessible_only = bool(data.get("accessible_only", False))

    allow_remote = bool(current_app.config.get("ALLOW_REMOTE_NETWORK", True))

    origin_coords = _resolve_endpoint(
        origin,
        data.get("origin_lat"),
        data.get("origin_lon"),
        data.get("origin_label") or origin,
        allow_remote,
    )
    dest_coords = _resolve_endpoint(
        destination,
        data.get("dest_lat"),
        data.get("dest_lon"),
        data.get("dest_label") or destination,
        allow_remote,
    )

    if not origin_coords or not dest_coords:
        return jsonify({
            "error": "Could not locate one or both addresses in NYC. Try selecting a suggestion from the dropdown."
        }), 400

    try:
        plan = plan_subway_routes(
            origin_coords,
            dest_coords,
            accessible_only=accessible_only,
            allow_remote_walk=allow_remote,
            fetch_live=allow_remote,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(plan), 200
