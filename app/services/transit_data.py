"""Official MTA static transit data importer and offline snapshot loader.

Combines three official public MTA datasets (no API key required):
1. MTA Subway GTFS static feed (stops, routes, trips, stop_times, transfers)
2. NY Open Data MTA Subway Stations (complex_id, borough, ADA status, direction labels)
3. NY Open Data MTA Subway Entrances & Exits (exact coordinates matched by gtfs_stop_id)
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import logging
import os
import statistics
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

MTA_GTFS_URL = "https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip"
MTA_STATIONS_URL = "https://data.ny.gov/resource/39hk-dx4f.json"
MTA_ENTRANCES_URL = "https://data.ny.gov/resource/i9wp-a4ja.json"

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SEED_SNAPSHOT_PATH = DATA_DIR / "nyc_subway_seed.json.gz"

BOROUGH_NAMES = {
    "M": "Manhattan",
    "Bk": "Brooklyn",
    "B": "Brooklyn",
    "Q": "Queens",
    "Bx": "Bronx",
    "SI": "Staten Island",
}

# Canonical line display order and fallback official MTA trunk colors
CANONICAL_LINE_ORDER = [
    "1", "2", "3", "4", "5", "6", "7",
    "A", "C", "E", "B", "D", "F", "M",
    "G", "J", "Z", "L", "N", "Q", "R", "W",
    "GS", "FS", "H", "SI",
]

DEFAULT_LINE_COLORS: dict[str, tuple[str, str]] = {
    "1": ("#EE352E", "#FFFFFF"),
    "2": ("#EE352E", "#FFFFFF"),
    "3": ("#EE352E", "#FFFFFF"),
    "4": ("#00933C", "#FFFFFF"),
    "5": ("#00933C", "#FFFFFF"),
    "6": ("#00933C", "#FFFFFF"),
    "6X": ("#00933C", "#FFFFFF"),
    "7": ("#B933AD", "#FFFFFF"),
    "7X": ("#B933AD", "#FFFFFF"),
    "A": ("#0039A6", "#FFFFFF"),
    "C": ("#0039A6", "#FFFFFF"),
    "E": ("#0039A6", "#FFFFFF"),
    "B": ("#FF6319", "#FFFFFF"),
    "D": ("#FF6319", "#FFFFFF"),
    "F": ("#FF6319", "#FFFFFF"),
    "FX": ("#FF6319", "#FFFFFF"),
    "M": ("#FF6319", "#FFFFFF"),
    "G": ("#6CBE45", "#FFFFFF"),
    "J": ("#996633", "#FFFFFF"),
    "Z": ("#996633", "#FFFFFF"),
    "L": ("#A7A9AC", "#FFFFFF"),
    "N": ("#FCCC0A", "#111827"),
    "Q": ("#FCCC0A", "#111827"),
    "R": ("#FCCC0A", "#111827"),
    "W": ("#FCCC0A", "#111827"),
    "S": ("#808183", "#FFFFFF"),
    "GS": ("#808183", "#FFFFFF"),
    "FS": ("#808183", "#FFFFFF"),
    "H": ("#808183", "#FFFFFF"),
    "SI": ("#0039A6", "#FFFFFF"),
    "SIR": ("#0039A6", "#FFFFFF"),
}

ACCESSIBLE_ENTRANCE_TYPES = {"elevator", "ramp", "walkway", "easement - passage"}


def normalize_route_id(route_id: str | None) -> str:
    """Normalize route IDs while preserving express variants when needed."""
    if not route_id:
        return ""
    cleaned = route_id.strip().upper()
    if cleaned == "SIR":
        return "SI"
    return cleaned


def base_route_id(route_id: str | None) -> str:
    """Map express/shuttle variants to canonical route IDs for grouping."""
    cleaned = normalize_route_id(route_id)
    if cleaned in ("6X", "7X", "FX", "5X"):
        return cleaned[0]
    return cleaned


def _parse_gtfs_time_seconds(time_str: str) -> int | None:
    """Parse HH:MM:SS (supports >24h GTFS service day times) into seconds."""
    if not time_str:
        return None
    parts = time_str.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours, minutes, seconds = int(parts[0]), int(parts[1]), int(parts[2])
        return hours * 3600 + minutes * 60 + seconds
    except ValueError:
        return None


def _parent_stop_id(stop_id: str, parent_stops: set[str]) -> str | None:
    """Resolve a GTFS child stop ID (e.g. 127N) to its parent station ID (127)."""
    if stop_id in parent_stops:
        return stop_id
    if len(stop_id) > 1 and stop_id[-1] in ("N", "S") and stop_id[:-1] in parent_stops:
        return stop_id[:-1]
    return None


def fetch_socrata_stations(timeout: int = 30) -> dict[str, dict[str, Any]]:
    """Fetch official MTA Subway Stations metadata keyed by gtfs_stop_id."""
    try:
        resp = requests.get(MTA_STATIONS_URL, params={"$limit": 2000}, timeout=timeout)
        resp.raise_for_status()
        rows = resp.json()
        by_stop: dict[str, dict[str, Any]] = {}
        for row in rows:
            stop_id = (row.get("gtfs_stop_id") or "").strip()
            if not stop_id:
                continue
            raw_ada = str(row.get("ada", "0")).strip()
            try:
                ada_val = int(raw_ada)
            except ValueError:
                ada_val = 0
            ada_notes = (row.get("ada_notes") or "").strip()
            if ada_notes.lower() in ("nan", "none", "null"):
                ada_notes = ""
            by_stop[stop_id] = {
                "complex_id": (row.get("complex_id") or "").strip() or None,
                "stop_name": (row.get("stop_name") or "").strip(),
                "borough": BOROUGH_NAMES.get((row.get("borough") or "").strip(), (row.get("borough") or "").strip()),
                "branch_line": (row.get("line") or "").strip(),
                "daytime_routes": [r.strip() for r in (row.get("daytime_routes") or "").split() if r.strip()],
                "accessible": ada_val,
                "ada_notes": ada_notes,
                "north_label": (row.get("north_direction_label") or "").strip() or "Northbound / Uptown",
                "south_label": (row.get("south_direction_label") or "").strip() or "Southbound / Downtown",
            }
        logger.info("Fetched %d MTA station metadata records", len(by_stop))
        return by_stop
    except Exception as exc:
        logger.warning("Failed to fetch Socrata station metadata: %s", exc)
        return {}


def fetch_socrata_entrances(timeout: int = 60) -> list[dict[str, Any]]:
    """Fetch official MTA Subway Entrances & Exits keyed by gtfs_stop_id."""
    try:
        resp = requests.get(
            MTA_ENTRANCES_URL,
            params={
                "$limit": 10000,
                "$where": "entrance_latitude is not null and entrance_longitude is not null",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        rows = resp.json()
        entrances: list[dict[str, Any]] = []
        seen: set[tuple[str, float, float]] = set()
        for row in rows:
            stop_id = (row.get("gtfs_stop_id") or "").strip()
            if not stop_id:
                continue
            try:
                lat = float(row["entrance_latitude"])
                lon = float(row["entrance_longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            dedup_key = (stop_id, round(lat, 5), round(lon, 5))
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            entrance_type = (row.get("entrance_type") or "Entrance").strip()
            entry_allowed = str(row.get("entry_allowed", "YES")).strip().upper() == "YES"
            exit_allowed = str(row.get("exit_allowed", "YES")).strip().upper() == "YES"
            accessible = 1 if entrance_type.lower() in ACCESSIBLE_ENTRANCE_TYPES else 0

            desc = entrance_type
            if entry_allowed and not exit_allowed:
                desc += " (Entry Only)"
            elif exit_allowed and not entry_allowed:
                desc += " (Exit Only)"

            entrances.append({
                "gtfs_stop_id": stop_id,
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                "description": desc,
                "entrance_type": entrance_type,
                "accessible": accessible,
                "entry_allowed": 1 if entry_allowed else 0,
                "exit_allowed": 1 if exit_allowed else 0,
            })
        logger.info("Fetched %d unique MTA entrance records", len(entrances))
        return entrances
    except Exception as exc:
        logger.warning("Failed to fetch Socrata entrance data: %s", exc)
        return []


def fetch_live_mta_dataset(timeout: int = 45) -> dict[str, Any]:
    """Download and build a complete normalized NYC subway transit dataset from MTA."""
    logger.info("Downloading official MTA GTFS static zip...")
    resp = requests.get(MTA_GTFS_URL, timeout=timeout)
    resp.raise_for_status()

    socrata_stations = fetch_socrata_stations()
    socrata_entrances = fetch_socrata_entrances()

    stations_by_id: dict[str, dict[str, Any]] = {}
    routes_meta: dict[str, dict[str, Any]] = {}
    edge_durations: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    transfers_map: dict[tuple[str, str], int] = {}

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        # 1. Parse routes.txt
        if "routes.txt" in zf.namelist():
            with zf.open("routes.txt") as f:
                for idx, row in enumerate(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))):
                    rid = normalize_route_id(row.get("route_id"))
                    if not rid:
                        continue
                    default_bg, default_fg = DEFAULT_LINE_COLORS.get(rid, ("#808183", "#FFFFFF"))
                    color = (row.get("route_color") or "").strip()
                    text_color = (row.get("route_text_color") or "").strip()
                    bg = f"#{color}" if color else default_bg
                    fg = f"#{text_color}" if text_color else default_fg
                    if rid in ("N", "Q", "R", "W"):
                        fg = "#111827"
                    try:
                        sort_order = int(row.get("route_sort_order") or idx)
                    except ValueError:
                        sort_order = idx
                    routes_meta[rid] = {
                        "route_id": rid,
                        "short_name": (row.get("route_short_name") or rid).strip(),
                        "long_name": (row.get("route_long_name") or "").strip(),
                        "color": bg,
                        "text_color": fg,
                        "sort_order": sort_order,
                    }

        # 2. Parse stops.txt (parent stations)
        with zf.open("stops.txt") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                if row.get("location_type") != "1":
                    continue
                stop_id = row["stop_id"].strip()
                meta = socrata_stations.get(stop_id, {})
                stations_by_id[stop_id] = {
                    "gtfs_stop_id": stop_id,
                    "complex_id": meta.get("complex_id"),
                    "name": row["stop_name"].strip(),
                    "borough": meta.get("borough", ""),
                    "branch_line": meta.get("branch_line", ""),
                    "latitude": round(float(row["stop_lat"]), 6),
                    "longitude": round(float(row["stop_lon"]), 6),
                    "lines": set(),
                    "accessible": meta.get("accessible", 0),
                    "ada_notes": meta.get("ada_notes", ""),
                    "north_label": meta.get("north_label", "Northbound / Uptown"),
                    "south_label": meta.get("south_label", "Southbound / Downtown"),
                }

        parent_stop_ids = set(stations_by_id.keys())

        # 3. Parse trips.txt (route + service_id; prefer Weekday trips for typical durations)
        trip_route: dict[str, str] = {}
        weekday_trips: set[str] = set()
        with zf.open("trips.txt") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                tid = row["trip_id"].strip()
                rid = normalize_route_id(row.get("route_id"))
                if not tid or not rid:
                    continue
                trip_route[tid] = rid
                sid = (row.get("service_id") or "").lower()
                if "weekday" in sid:
                    weekday_trips.add(tid)

        # 4. Parse stop_times.txt to discover active station lines and directed inter-station edges
        # Track both weekday-daytime samples and fallback all-trip samples so late-night/express
        # routes (like W, B, Z, 6X, 7X) and regular daytime patterns are accurately represented.
        daytime_edge_durations: dict[tuple[str, str, str], list[int]] = defaultdict(list)

        with zf.open("stop_times.txt") as f:
            reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
            current_trip: str | None = None
            prev_parent: str | None = None
            prev_dep_sec: int | None = None

            for row in reader:
                tid = row["trip_id"].strip()
                rid = trip_route.get(tid)
                if not rid:
                    continue
                parent = _parent_stop_id(row["stop_id"].strip(), parent_stop_ids)
                if not parent:
                    continue

                arr_sec = _parse_gtfs_time_seconds(row.get("arrival_time", ""))
                dep_sec = _parse_gtfs_time_seconds(row.get("departure_time", "")) or arr_sec

                # Record canonical line served at station
                stations_by_id[parent]["lines"].add(rid)

                if tid == current_trip and prev_parent and prev_parent != parent:
                    if prev_dep_sec is not None and arr_sec is not None:
                        delta = arr_sec - prev_dep_sec
                        if 30 <= delta <= 1200:
                            canonical = base_route_id(rid)
                            edge_key = (canonical, prev_parent, parent)
                            # Daytime window (07:00 - 22:00) on weekdays represents standard service
                            is_daytime_weekday = tid in weekday_trips and (7 * 3600 <= prev_dep_sec <= 22 * 3600)
                            if is_daytime_weekday:
                                if len(daytime_edge_durations[edge_key]) < 50:
                                    daytime_edge_durations[edge_key].append(delta)
                            if len(edge_durations[edge_key]) < 50:
                                edge_durations[edge_key].append(delta)
                else:
                    current_trip = tid

                prev_parent = parent
                prev_dep_sec = dep_sec

        # 5. Parse transfers.txt for official in-system transfer connections
        if "transfers.txt" in zf.namelist():
            with zf.open("transfers.txt") as f:
                for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                    u = row.get("from_stop_id", "").strip()
                    v = row.get("to_stop_id", "").strip()
                    if not u or not v or u == v:
                        continue
                    if u not in parent_stop_ids or v not in parent_stop_ids:
                        continue
                    try:
                        min_time = int(row.get("min_transfer_time") or 180)
                    except ValueError:
                        min_time = 180
                    min_time = max(60, min(min_time, 600))
                    pair = (u, v)
                    if pair not in transfers_map or min_time < transfers_map[pair]:
                        transfers_map[pair] = min_time

    # Supplement transfers with all pairs sharing the same MTA complex_id
    by_complex: dict[str, list[str]] = defaultdict(list)
    for stop_id, st in stations_by_id.items():
        if st["complex_id"]:
            by_complex[st["complex_id"]].append(stop_id)

    for stop_list in by_complex.values():
        if len(stop_list) < 2:
            continue
        for u in stop_list:
            for v in stop_list:
                if u != v and (u, v) not in transfers_map:
                    transfers_map[(u, v)] = 180

    # Ensure reverse direction exists for symmetric walking transfers inside complexes
    for (u, v), t in list(transfers_map.items()):
        if (v, u) not in transfers_map:
            transfers_map[(v, u)] = t

    # Build final stations list (only stations with active service)
    order_index = {line: idx for idx, line in enumerate(CANONICAL_LINE_ORDER)}
    final_stations: list[dict[str, Any]] = []
    active_stop_ids: set[str] = set()

    for stop_id in sorted(stations_by_id.keys()):
        st = stations_by_id[stop_id]
        raw_lines = st["lines"]
        if not raw_lines:
            continue
        # Normalize express variants into base routes for clean display while keeping unique order
        display_lines = sorted(
            {base_route_id(line) for line in raw_lines if line},
            key=lambda line: (order_index.get(line, 999), line),
        )
        st["lines"] = ",".join(display_lines)
        final_stations.append(st)
        active_stop_ids.add(stop_id)

    # Filter entrances to active stations only
    final_entrances = [e for e in socrata_entrances if e["gtfs_stop_id"] in active_stop_ids]

    # Build directed track edges using daytime weekday medians when available, else overall medians
    # Filter out rare overnight/reroute ghost edges if daytime data exists for a line (keep edges
    # observed in >=2 trips or present in daytime_edge_durations)
    final_edges: list[dict[str, Any]] = []
    all_edge_keys = set(edge_durations.keys()) | set(daytime_edge_durations.keys())
    for line_id, u, v in sorted(all_edge_keys):
        if u not in active_stop_ids or v not in active_stop_ids:
            continue
        samples = daytime_edge_durations.get((line_id, u, v))
        is_daytime = bool(samples)
        if not samples:
            samples = edge_durations[(line_id, u, v)]
            # Ignore single-occurrence irregular reroute edges when we only saw them off-peak
            if len(samples) < 2:
                continue
        median_sec = int(round(statistics.median(samples)))
        final_edges.append({
            "line_id": line_id,
            "from_stop_id": u,
            "to_stop_id": v,
            "travel_seconds": median_sec,
            "daytime": 1 if is_daytime else 0,
        })

    final_transfers = [
        {"from_stop_id": u, "to_stop_id": v, "min_transfer_time": t}
        for (u, v), t in sorted(transfers_map.items())
        if u in active_stop_ids and v in active_stop_ids
    ]

    final_routes = sorted(routes_meta.values(), key=lambda r: (r["sort_order"], r["route_id"]))

    dataset = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "MTA Official GTFS + NY Open Data (39hk-dx4f, i9wp-a4ja)",
        "stations": final_stations,
        "entrances": final_entrances,
        "track_edges": final_edges,
        "transfers": final_transfers,
        "routes": final_routes,
    }
    logger.info(
        "Built MTA dataset: %d stations, %d entrances, %d track edges, %d transfers, %d routes",
        len(final_stations),
        len(final_entrances),
        len(final_edges),
        len(final_transfers),
        len(final_routes),
    )
    return dataset


def save_seed_snapshot(dataset: dict[str, Any], path: Path = SEED_SNAPSHOT_PATH) -> Path:
    """Write dataset as a compact gzip-compressed JSON snapshot."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(dataset, fh, separators=(",", ":"))
    size_kb = os.path.getsize(path) / 1024
    logger.info("Saved MTA seed snapshot to %s (%.1f KB)", path, size_kb)
    return path


def load_seed_snapshot(path: Path = SEED_SNAPSHOT_PATH) -> dict[str, Any] | None:
    """Load the bundled gzip-compressed MTA seed snapshot if present."""
    if not path.exists():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)
