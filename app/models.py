"""Database access models for AlwaysOnTime."""

from __future__ import annotations

import math
from typing import Any

from app.db import get_db


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in meters between two WGS84 points."""
    earth_radius_m = 6_371_000.0
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
    )
    return earth_radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class Station:
    """NYC Subway station model."""

    @staticmethod
    def get_all() -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute("SELECT * FROM stations ORDER BY name, id").fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def get_by_id(station_id: int) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute("SELECT * FROM stations WHERE id = ?", (station_id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_gtfs_id(gtfs_stop_id: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute(
            "SELECT * FROM stations WHERE gtfs_stop_id = ?", (gtfs_stop_id,)
        ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_complex(complex_id: str) -> list[dict[str, Any]]:
        if not complex_id:
            return []
        db = get_db()
        rows = db.execute(
            "SELECT * FROM stations WHERE complex_id = ? ORDER BY name, id", (complex_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def count() -> int:
        db = get_db()
        return int(db.execute("SELECT COUNT(*) AS cnt FROM stations").fetchone()["cnt"])


class StationEntrance:
    """Official MTA subway entrance/exit model."""

    @staticmethod
    def get_by_station(station_id: int, accessible_only: bool = False) -> list[dict[str, Any]]:
        db = get_db()
        if accessible_only:
            rows = db.execute(
                "SELECT * FROM station_entrances WHERE station_id = ? AND accessible = 1 ORDER BY id",
                (station_id,),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM station_entrances WHERE station_id = ? ORDER BY id",
                (station_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def find_nearest(
        lat: float,
        lon: float,
        station_id: int,
        accessible_only: bool = False,
        require_entry: bool = False,
        require_exit: bool = False,
    ) -> tuple[dict[str, Any] | None, float]:
        entrances = StationEntrance.get_by_station(station_id, accessible_only=accessible_only)
        if not entrances and accessible_only:
            entrances = StationEntrance.get_by_station(station_id, accessible_only=False)
        if require_entry:
            filtered = [e for e in entrances if e.get("entry_allowed", 1)]
            if filtered:
                entrances = filtered
        if require_exit:
            filtered = [e for e in entrances if e.get("exit_allowed", 1)]
            if filtered:
                entrances = filtered
        if not entrances:
            return None, float("inf")

        best = None
        best_dist = float("inf")
        for ent in entrances:
            dist = haversine_meters(lat, lon, ent["latitude"], ent["longitude"])
            if dist < best_dist:
                best_dist = dist
                best = ent
        return best, best_dist


class RouteMeta:
    """NYC Subway route metadata (official colors, long names, ordering)."""

    @staticmethod
    def get_all() -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute("SELECT * FROM routes_meta ORDER BY sort_order, route_id").fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def get_map() -> dict[str, dict[str, Any]]:
        return {r["route_id"]: r for r in RouteMeta.get_all()}


class Favorite:
    """User favorite station or subway line."""

    @staticmethod
    def list_for_user(user_id: str) -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute(
            """
            SELECT f.id, f.user_id, f.station_id, f.gtfs_stop_id, f.route_id, f.created_at,
                   s.name AS station_name, s.lines, s.latitude, s.longitude,
                   s.borough, s.accessible
            FROM favorites f
            LEFT JOIN stations s ON f.station_id = s.id
            WHERE f.user_id = ?
            ORDER BY f.created_at DESC, f.id DESC
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def add(
        user_id: str,
        station_id: int | None = None,
        route_id: str | None = None,
    ) -> dict[str, Any]:
        db = get_db()
        gtfs_stop_id = None
        if station_id is not None:
            st = Station.get_by_id(station_id)
            if not st:
                raise ValueError("Station not found")
            gtfs_stop_id = st["gtfs_stop_id"]
            existing = db.execute(
                "SELECT id FROM favorites WHERE user_id = ? AND station_id = ? AND route_id IS NULL",
                (user_id, station_id),
            ).fetchone()
            if existing:
                return {"id": existing["id"], "already_exists": True}
        elif route_id:
            route_id = route_id.strip().upper()
            existing = db.execute(
                "SELECT id FROM favorites WHERE user_id = ? AND route_id = ? AND station_id IS NULL",
                (user_id, route_id),
            ).fetchone()
            if existing:
                return {"id": existing["id"], "already_exists": True}
        else:
            raise ValueError("Must provide station_id or route_id")

        cur = db.execute(
            "INSERT INTO favorites (user_id, station_id, gtfs_stop_id, route_id) VALUES (?, ?, ?, ?)",
            (user_id, station_id, gtfs_stop_id, route_id),
        )
        db.commit()
        return {"id": cur.lastrowid, "already_exists": False}

    @staticmethod
    def remove(user_id: str, favorite_id: int) -> bool:
        db = get_db()
        cur = db.execute(
            "DELETE FROM favorites WHERE id = ? AND user_id = ?",
            (favorite_id, user_id),
        )
        db.commit()
        return cur.rowcount > 0
