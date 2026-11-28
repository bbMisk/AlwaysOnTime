"""Favorites blueprint for saved NYC subway stations and watched lines."""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from app.blueprints.auth import get_or_create_user_id
from app.models import Favorite
from app.services.transit_data import CANONICAL_LINE_ORDER, DEFAULT_LINE_COLORS

bp = Blueprint("favorites", __name__)


@bp.get("/favorites")
def favorites_page():
    """Display saved stations, watched subway lines, and personalized alerts."""
    lines = [
        {
            "id": line,
            "color": DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))[0],
            "text_color": DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))[1],
        }
        for line in CANONICAL_LINE_ORDER
    ]
    return render_template("favorites.html", all_lines=lines)


@bp.get("/api/favorites")
def get_favorites():
    """Return current user's favorite stations and watched lines."""
    user_id = get_or_create_user_id()
    rows = Favorite.list_for_user(user_id)
    favorites_data = [
        {
            "id": f["id"],
            "station_id": f["station_id"],
            "gtfs_stop_id": f["gtfs_stop_id"],
            "station_name": f["station_name"],
            "borough": f["borough"],
            "accessible": bool(f["accessible"]) if f["accessible"] is not None else False,
            "route_id": f["route_id"],
            "lines": f["lines"],
            "latitude": f["latitude"],
            "longitude": f["longitude"],
        }
        for f in rows
    ]
    return jsonify({"favorites": favorites_data})


@bp.post("/api/favorites")
def add_favorite():
    """Save a station or subway line to favorites (idempotent)."""
    user_id = get_or_create_user_id()
    data = request.get_json(silent=True) or {}

    station_id = data.get("station_id")
    route_id = data.get("route_id")

    if station_id is not None:
        try:
            station_id = int(station_id)
        except (TypeError, ValueError):
            return jsonify({"error": "station_id must be an integer"}), 400

    if route_id is not None:
        route_id = str(route_id).strip().upper()
        if route_id not in CANONICAL_LINE_ORDER:
            return jsonify({"error": f"Unknown NYC subway line: {route_id}"}), 400

    if station_id is None and not route_id:
        return jsonify({"error": "Must provide station_id or route_id"}), 400

    try:
        res = Favorite.add(user_id, station_id=station_id, route_id=route_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404

    status = 200 if res["already_exists"] else 201
    return jsonify({"success": True, **res}), status


@bp.delete("/api/favorites/<int:favorite_id>")
def remove_favorite(favorite_id: int):
    """Remove a favorite belonging to the current user."""
    user_id = get_or_create_user_id()
    removed = Favorite.remove(user_id, favorite_id)
    if removed:
        return jsonify({"success": True}), 200
    return jsonify({"error": "Favorite not found"}), 404
