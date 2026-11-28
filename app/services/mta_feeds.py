"""Unified MTA GTFS-Realtime and Mercury Service Alerts client.

All MTA subway feeds are public (no API key required). This module provides:
- Thread-safe TTL caching with stale-on-error resilience
- Exact station-filtered & direction-aware real-time arrivals
- Exact same-trip travel time lookup between two stops
- Official MTA Mercury Subway Alerts (camsys/subway-alerts.json)
- Per-line NYC Subway service status aggregation
- Real live train positions mapped from GTFS-RT vehicle stop_ids
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests
from google.transit import gtfs_realtime_pb2

from app.services.transit_data import (
    CANONICAL_LINE_ORDER,
    DEFAULT_LINE_COLORS,
    base_route_id,
    normalize_route_id,
)

logger = logging.getLogger(__name__)

NYC_TZ = ZoneInfo("America/New_York")
MTA_FEED_BASE = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds"
MTA_ALERTS_URL = f"{MTA_FEED_BASE}/camsys%2Fsubway-alerts.json"

MTA_FEEDS: dict[str, str] = {
    "nyct%2Fgtfs": "1,2,3,4,5,6,7,GS",
    "nyct%2Fgtfs-ace": "A,C,E,H",
    "nyct%2Fgtfs-bdfm": "B,D,F,M,FS",
    "nyct%2Fgtfs-g": "G",
    "nyct%2Fgtfs-jz": "J,Z",
    "nyct%2Fgtfs-l": "L",
    "nyct%2Fgtfs-nqrw": "N,Q,R,W",
    "nyct%2Fgtfs-si": "SI",
}

LINE_TO_FEED: dict[str, str] = {
    "1": "nyct%2Fgtfs",
    "2": "nyct%2Fgtfs",
    "3": "nyct%2Fgtfs",
    "4": "nyct%2Fgtfs",
    "5": "nyct%2Fgtfs",
    "5X": "nyct%2Fgtfs",
    "6": "nyct%2Fgtfs",
    "6X": "nyct%2Fgtfs",
    "7": "nyct%2Fgtfs",
    "7X": "nyct%2Fgtfs",
    "GS": "nyct%2Fgtfs",
    "S": "nyct%2Fgtfs",
    "A": "nyct%2Fgtfs-ace",
    "C": "nyct%2Fgtfs-ace",
    "E": "nyct%2Fgtfs-ace",
    "H": "nyct%2Fgtfs-ace",
    "B": "nyct%2Fgtfs-bdfm",
    "D": "nyct%2Fgtfs-bdfm",
    "F": "nyct%2Fgtfs-bdfm",
    "FX": "nyct%2Fgtfs-bdfm",
    "M": "nyct%2Fgtfs-bdfm",
    "FS": "nyct%2Fgtfs-bdfm",
    "G": "nyct%2Fgtfs-g",
    "J": "nyct%2Fgtfs-jz",
    "Z": "nyct%2Fgtfs-jz",
    "L": "nyct%2Fgtfs-l",
    "N": "nyct%2Fgtfs-nqrw",
    "Q": "nyct%2Fgtfs-nqrw",
    "R": "nyct%2Fgtfs-nqrw",
    "W": "nyct%2Fgtfs-nqrw",
    "SI": "nyct%2Fgtfs-si",
    "SIR": "nyct%2Fgtfs-si",
}

FEED_TTL_SECONDS = 25
ALERTS_TTL_SECONDS = 45

_cache_lock = threading.Lock()
_feed_cache: dict[str, tuple[gtfs_realtime_pb2.FeedMessage, float]] = {}
_alerts_cache: tuple[list[dict[str, Any]], float] | None = None

_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": "AlwaysOnTime/2.0 (NYC Transit Reliability Planner)"})


def clear_caches() -> None:
    """Clear all in-memory GTFS-RT and alert caches (useful for tests)."""
    global _alerts_cache
    with _cache_lock:
        _feed_cache.clear()
        _alerts_cache = None


def _headers() -> dict[str, str]:
    api_key = os.getenv("MTA_API_KEY", "").strip()
    if api_key and api_key != "your_mta_api_key_here":
        return {"x-api-key": api_key}
    return {}


def fetch_gtfs_feed(feed_path: str, timeout: int = 12) -> gtfs_realtime_pb2.FeedMessage | None:
    """Fetch and parse a GTFS-RT protobuf feed with TTL caching and stale fallback."""
    now = time.time()
    stale_feed: gtfs_realtime_pb2.FeedMessage | None = None

    with _cache_lock:
        cached = _feed_cache.get(feed_path)
        if cached is not None:
            feed_obj, ts = cached
            if now - ts < FEED_TTL_SECONDS:
                return feed_obj
            stale_feed = feed_obj

    url = f"{MTA_FEED_BASE}/{feed_path}"
    try:
        resp = _SESSION.get(url, headers=_headers(), timeout=timeout)
        resp.raise_for_status()
        feed = gtfs_realtime_pb2.FeedMessage()
        feed.ParseFromString(resp.content)
        with _cache_lock:
            _feed_cache[feed_path] = (feed, time.time())
        return feed
    except Exception as exc:
        logger.warning("Failed to fetch GTFS-RT feed %s: %s", feed_path, exc)
        return stale_feed


def _format_nyc_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=NYC_TZ).strftime("%-I:%M %p")


def _extract_parent_and_dir(stop_id: str) -> tuple[str, str]:
    """Split MTA stop_id like '127N' into ('127', 'N')."""
    if len(stop_id) > 1 and stop_id[-1] in ("N", "S"):
        return stop_id[:-1], stop_id[-1]
    return stop_id, ""


def feeds_for_lines(lines: list[str] | set[str]) -> list[str]:
    """Resolve unique GTFS-RT feed paths needed for a set of lines."""
    feeds: list[str] = []
    seen: set[str] = set()
    for line in lines:
        norm = normalize_route_id(line)
        fp = LINE_TO_FEED.get(norm) or LINE_TO_FEED.get(base_route_id(norm))
        if fp and fp not in seen:
            seen.add(fp)
            feeds.append(fp)
    return feeds


def fetch_station_arrivals(
    gtfs_stop_id: str,
    station_lines: list[str] | str,
    north_label: str = "Northbound / Uptown",
    south_label: str = "Southbound / Downtown",
    stations_by_gtfs: dict[str, dict[str, Any]] | None = None,
    allowed_lines: set[str] | None = None,
    direction_filter: str | None = None,
    max_minutes: int = 60,
    limit: int = 40,
    now_ts: float | None = None,
) -> list[dict[str, Any]]:
    """Fetch real-time arrivals strictly filtered to a specific GTFS parent station.

    Matches `stop_update.stop_id` against `{gtfs_stop_id}N`, `{gtfs_stop_id}S`,
    or `{gtfs_stop_id}` so arrivals are guaranteed to be for this exact station.
    """
    if isinstance(station_lines, str):
        line_list = [line.strip() for line in station_lines.split(",") if line.strip()]
    else:
        line_list = [line.strip() for line in station_lines if line and line.strip()]

    target_lines = {base_route_id(line) for line in line_list}
    if allowed_lines:
        allowed_norm = {base_route_id(line) for line in allowed_lines}
        feed_paths = feeds_for_lines(allowed_norm)
    else:
        allowed_norm = None
        feed_paths = feeds_for_lines(target_lines)

    now = now_ts if now_ts is not None else time.time()
    arrivals: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, int]] = set()

    for feed_path in feed_paths:
        feed = fetch_gtfs_feed(feed_path)
        if not feed:
            continue

        for entity in feed.entity:
            if not entity.HasField("trip_update"):
                continue
            tu = entity.trip_update
            route_id = normalize_route_id(tu.trip.route_id) if tu.HasField("trip") and tu.trip.HasField("route_id") else ""
            if not route_id:
                continue

            base_rid = base_route_id(route_id)
            if allowed_norm is not None and base_rid not in allowed_norm:
                continue

            trip_id = tu.trip.trip_id if tu.HasField("trip") and tu.trip.HasField("trip_id") else ""
            updates = list(tu.stop_time_update)
            if not updates:
                continue

            # Resolve terminal station name from last stop in the trip
            terminal_name = ""
            if stations_by_gtfs:
                last_parent, _ = _extract_parent_and_dir(updates[-1].stop_id)
                term_st = stations_by_gtfs.get(last_parent)
                if term_st:
                    terminal_name = term_st["name"]

            for stu in updates:
                if not stu.HasField("stop_id"):
                    continue
                parent_id, direction = _extract_parent_and_dir(stu.stop_id)
                if parent_id != gtfs_stop_id:
                    continue
                if direction_filter and direction and direction != direction_filter:
                    continue

                arr_ts = None
                if stu.HasField("arrival") and stu.arrival.HasField("time") and stu.arrival.time > 0:
                    arr_ts = int(stu.arrival.time)
                elif stu.HasField("departure") and stu.departure.HasField("time") and stu.departure.time > 0:
                    arr_ts = int(stu.departure.time)
                if arr_ts is None:
                    continue

                delta_sec = arr_ts - now
                if delta_sec < -45 or delta_sec > max_minutes * 60:
                    continue

                minutes_away = max(0, int(round(delta_sec / 60)))
                dedup_key = (route_id, direction, arr_ts)
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)

                dir_label = north_label if direction == "N" else south_label if direction == "S" else "Train"
                bg, fg = DEFAULT_LINE_COLORS.get(route_id, DEFAULT_LINE_COLORS.get(base_rid, ("#808183", "#FFFFFF")))

                arrivals.append({
                    "route_id": route_id,
                    "base_route_id": base_rid,
                    "minutes_away": minutes_away,
                    "arrival_time": _format_nyc_time(arr_ts),
                    "arrival_timestamp": arr_ts,
                    "direction": direction,
                    "direction_label": dir_label,
                    "destination": terminal_name or dir_label,
                    "trip_id": trip_id,
                    "stop_id": stu.stop_id,
                    "color": bg,
                    "text_color": fg,
                    "estimated": False,
                })

    arrivals.sort(key=lambda a: (a["arrival_timestamp"], a["route_id"]))
    return arrivals[:limit]


def detect_leg_direction_and_duration(
    origin_gtfs_id: str,
    dest_gtfs_id: str,
    line_id: str,
    preferred_trip_id: str | None = None,
) -> tuple[str | None, int | None]:
    """Inspect live GTFS-RT trips on `line_id` to find exact direction ('N'/'S') and live run time (minutes)
    between `origin_gtfs_id` and `dest_gtfs_id`.
    """
    base_line = base_route_id(line_id)
    fp = LINE_TO_FEED.get(base_line)
    if not fp:
        return None, None
    feed = fetch_gtfs_feed(fp)
    if not feed:
        return None, None

    detected_dir: str | None = None
    best_duration_min: int | None = None

    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        tu = entity.trip_update
        rid = normalize_route_id(tu.trip.route_id) if tu.HasField("trip") and tu.trip.HasField("route_id") else ""
        if base_route_id(rid) != base_line:
            continue
        trip_id = tu.trip.trip_id if tu.HasField("trip") and tu.trip.HasField("trip_id") else ""

        orig_idx = -1
        dest_idx = -1
        orig_ts = None
        dest_ts = None
        orig_dir = ""

        for idx, stu in enumerate(tu.stop_time_update):
            parent, direction = _extract_parent_and_dir(stu.stop_id)
            if parent == origin_gtfs_id and orig_idx == -1:
                orig_idx = idx
                orig_dir = direction
                if stu.HasField("departure") and stu.departure.HasField("time"):
                    orig_ts = stu.departure.time
                elif stu.HasField("arrival") and stu.arrival.HasField("time"):
                    orig_ts = stu.arrival.time
            elif parent == dest_gtfs_id and orig_idx != -1:
                dest_idx = idx
                if stu.HasField("arrival") and stu.arrival.HasField("time"):
                    dest_ts = stu.arrival.time
                elif stu.HasField("departure") and stu.departure.HasField("time"):
                    dest_ts = stu.departure.time
                break

        if orig_idx != -1 and dest_idx > orig_idx:
            if orig_dir and not detected_dir:
                detected_dir = orig_dir
            if orig_ts and dest_ts and dest_ts > orig_ts:
                dur_min = max(1, int(round((dest_ts - orig_ts) / 60)))
                if 1 <= dur_min <= 120:
                    if preferred_trip_id and trip_id == preferred_trip_id:
                        return orig_dir or detected_dir, dur_min
                    if best_duration_min is None:
                        best_duration_min = dur_min

    return detected_dir, best_duration_min


def _pick_plain_english(text_field: dict[str, Any] | None) -> str:
    """Select clean plain-text English translation from Mercury GTFS-RT JSON."""
    if not text_field:
        return ""
    translations = text_field.get("translation") or []
    for t in translations:
        if (t.get("language") or "").lower() == "en":
            return (t.get("text") or "").strip()
    for t in translations:
        txt = (t.get("text") or "").strip()
        if txt:
            return re.sub(r"<[^>]+>", "", txt).strip()
    return ""


def _classify_alert(alert_type: str, header: str) -> tuple[str, str]:
    """Map MTA Mercury alert_type + header into (category, severity)."""
    at_lower = (alert_type or "").lower()
    h_lower = (header or "").lower()

    if "suspend" in at_lower or "no trains" in h_lower or "suspended" in h_lower:
        return "SUSPENDED", "error"
    if "delay" in at_lower or "delay" in h_lower or "slow" in h_lower:
        return "DELAYS", "warning"
    if "planned" in at_lower:
        return "PLANNED WORK", "info"
    if "reroute" in at_lower or "express to local" in at_lower or "local to express" in at_lower or "service change" in at_lower or "detour" in at_lower or "bypass" in at_lower:
        return "SERVICE CHANGE", "warning"
    return "SERVICE CHANGE", "info"


def fetch_subway_alerts(
    include_upcoming: bool = False,
    now_ts: float | None = None,
    timeout: int = 12,
) -> list[dict[str, Any]]:
    """Fetch real-time MTA Mercury Subway Alerts JSON with TTL cache."""
    global _alerts_cache
    now = now_ts if now_ts is not None else time.time()

    raw_alerts: list[dict[str, Any]] | None = None
    stale_alerts: list[dict[str, Any]] | None = None

    with _cache_lock:
        if _alerts_cache is not None:
            cached_list, ts = _alerts_cache
            if now - ts < ALERTS_TTL_SECONDS:
                raw_alerts = cached_list
            else:
                stale_alerts = cached_list

    if raw_alerts is None:
        try:
            resp = _SESSION.get(MTA_ALERTS_URL, headers=_headers(), timeout=timeout)
            resp.raise_for_status()
            payload = resp.json()
            parsed: list[dict[str, Any]] = []
            order_index = {line: i for i, line in enumerate(CANONICAL_LINE_ORDER)}

            for ent in payload.get("entity", []):
                alert = ent.get("alert")
                if not alert:
                    continue
                mercury = alert.get("transit_realtime.mercury_alert") or {}
                alert_type = (mercury.get("alert_type") or "").strip()
                header = _pick_plain_english(alert.get("header_text"))
                description = _pick_plain_english(alert.get("description_text"))
                if not header:
                    continue

                lines_set: set[str] = set()
                stops_set: set[str] = set()
                for ie in alert.get("informed_entity", []):
                    rid = normalize_route_id(ie.get("route_id"))
                    if rid:
                        lines_set.add(base_route_id(rid))
                    sid = (ie.get("stop_id") or "").strip()
                    if sid:
                        parent, _ = _extract_parent_and_dir(sid)
                        stops_set.add(parent)

                if not lines_set:
                    continue

                periods = []
                for p in alert.get("active_period", []):
                    periods.append({
                        "start": int(p["start"]) if p.get("start") else 0,
                        "end": int(p["end"]) if p.get("end") else 0,
                    })

                category, severity = _classify_alert(alert_type, header)
                sorted_lines = sorted(lines_set, key=lambda line: (order_index.get(line, 999), line))

                parsed.append({
                    "id": ent.get("id", ""),
                    "header": header,
                    "description": description,
                    "alert_type": alert_type or category.title(),
                    "category": category,
                    "severity": severity,
                    "lines": sorted_lines,
                    "affected_lines": ",".join(sorted_lines),
                    "affected_stops": sorted(stops_set),
                    "active_periods": periods,
                    "updated_at": int(mercury.get("updated_at") or mercury.get("created_at") or 0),
                })

            raw_alerts = parsed
            with _cache_lock:
                _alerts_cache = (parsed, time.time())
        except Exception as exc:
            logger.warning("Failed to fetch MTA Mercury alerts: %s", exc)
            raw_alerts = stale_alerts or []

    # Filter to currently active alerts unless include_upcoming=True
    results: list[dict[str, Any]] = []
    for item in raw_alerts:
        periods = item.get("active_periods") or []
        is_active_now = False
        if not periods:
            is_active_now = True
        else:
            for p in periods:
                start = p.get("start") or 0
                end = p.get("end") or 0
                if start <= now and (end == 0 or now <= end):
                    is_active_now = True
                    break

        if is_active_now or include_upcoming:
            enriched = dict(item)
            enriched["is_active"] = is_active_now
            results.append(enriched)

    severity_rank = {"error": 0, "warning": 1, "info": 2}
    results.sort(key=lambda a: (0 if a["is_active"] else 1, severity_rank.get(a["severity"], 3), -a["updated_at"]))
    return results


STATUS_PRIORITY = {
    "SUSPENDED": 4,
    "DELAYS": 3,
    "SERVICE CHANGE": 2,
    "PLANNED WORK": 1,
    "GOOD SERVICE": 0,
}


def get_service_status_summary(now_ts: float | None = None) -> dict[str, Any]:
    """Compute live per-line NYC Subway service status from active MTA Mercury alerts."""
    active_alerts = fetch_subway_alerts(include_upcoming=False, now_ts=now_ts)

    line_status: dict[str, dict[str, Any]] = {}
    for line in CANONICAL_LINE_ORDER:
        bg, fg = DEFAULT_LINE_COLORS.get(line, ("#808183", "#FFFFFF"))
        line_status[line] = {
            "line": line,
            "status": "GOOD SERVICE",
            "severity": "good",
            "color": bg,
            "text_color": fg,
            "alert_count": 0,
            "headline": "",
        }

    for alert in active_alerts:
        cat = alert["category"]
        sev = alert["severity"]
        for line in alert["lines"]:
            if line not in line_status:
                continue
            entry = line_status[line]
            entry["alert_count"] += 1
            if STATUS_PRIORITY.get(cat, 0) > STATUS_PRIORITY.get(entry["status"], 0):
                entry["status"] = cat
                entry["severity"] = sev
                entry["headline"] = alert["header"]

    lines_list = [line_status[line] for line in CANONICAL_LINE_ORDER]
    counts = {
        "good_service": sum(1 for item in lines_list if item["status"] == "GOOD SERVICE"),
        "delays": sum(1 for item in lines_list if item["status"] == "DELAYS"),
        "service_change": sum(1 for item in lines_list if item["status"] == "SERVICE CHANGE"),
        "planned_work": sum(1 for item in lines_list if item["status"] == "PLANNED WORK"),
        "suspended": sum(1 for item in lines_list if item["status"] == "SUSPENDED"),
    }

    overall = "GOOD SERVICE"
    if counts["suspended"] > 0:
        overall = "PART SUSPENDED"
    elif counts["delays"] > 0:
        overall = "DELAYS"
    elif counts["service_change"] > 0:
        overall = "SERVICE CHANGE"
    elif counts["planned_work"] > 0:
        overall = "PLANNED WORK"

    return {
        "overall_status": overall,
        "subway": {"status": overall, "lines": lines_list},
        "lines": lines_list,
        "line_map": line_status,
        "counts": counts,
        "active_alert_count": len(active_alerts),
        "updated_at": _format_nyc_time(now_ts if now_ts is not None else time.time()),
    }


VEHICLE_STATUS_NAMES = {
    0: "Incoming",
    1: "Stopped at",
    2: "In transit to",
}


def fetch_live_trains(stations_by_gtfs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Return live NYC subway trains mapped from GTFS-RT vehicle `stop_id`s to station coordinates."""
    vehicles: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    stop_occupancy: dict[str, int] = {}

    for feed_path in MTA_FEEDS:
        feed = fetch_gtfs_feed(feed_path)
        if not feed:
            continue
        for entity in feed.entity:
            if not entity.HasField("vehicle"):
                continue
            v = entity.vehicle
            if not v.HasField("stop_id"):
                continue
            parent_id, direction = _extract_parent_and_dir(v.stop_id)
            station = stations_by_gtfs.get(parent_id)
            if not station:
                continue

            vid = entity.id or f"{parent_id}_{v.trip.trip_id}"
            if vid in seen_ids:
                continue
            seen_ids.add(vid)

            route_id = normalize_route_id(v.trip.route_id) if v.HasField("trip") and v.trip.HasField("route_id") else ""
            base_rid = base_route_id(route_id)
            bg, fg = DEFAULT_LINE_COLORS.get(route_id, DEFAULT_LINE_COLORS.get(base_rid, ("#808183", "#FFFFFF")))

            # Apply a tiny deterministic offset when multiple trains occupy the same station
            slot = stop_occupancy.get(parent_id, 0)
            stop_occupancy[parent_id] = slot + 1
            lat_off = 0.00012 * (1 if direction == "N" else -1) + (slot % 3) * 0.00005
            lon_off = 0.00012 * (1 if slot % 2 == 0 else -1)

            status_text = VEHICLE_STATUS_NAMES.get(int(v.current_status), "In transit to") if v.HasField("current_status") else "At"
            dir_label = station.get("north_label", "Uptown") if direction == "N" else station.get("south_label", "Downtown")

            vehicles.append({
                "id": vid,
                "route_id": route_id or "?",
                "base_route_id": base_rid or "?",
                "station_id": station["id"],
                "station_name": station["name"],
                "gtfs_stop_id": parent_id,
                "direction": direction,
                "direction_label": dir_label,
                "status": status_text,
                "latitude": round(station["latitude"] + lat_off, 6),
                "longitude": round(station["longitude"] + lon_off, 6),
                "color": bg,
                "text_color": fg,
                "timestamp": int(v.timestamp) if v.HasField("timestamp") else None,
            })

    return vehicles
