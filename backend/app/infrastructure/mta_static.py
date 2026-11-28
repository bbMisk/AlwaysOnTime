"""Official MTA static transit ETL (GTFS + shapes.txt + NY Open Data) and snapshot I/O."""

from __future__ import annotations

import csv
import gzip
import io
import json
import logging
import statistics
import zipfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.domain.transit import (
    CANONICAL_LINE_ORDER,
    RouteMeta,
    Station,
    StationEntrance,
    TrackEdge,
    TrackShape,
    TransferConnection,
    TransitDataset,
    base_route_id,
    line_color_pair,
    normalize_route_id,
)
from app.engine.geo import simplify_polyline

logger = logging.getLogger(__name__)

MTA_GTFS_URL = "https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip"
MTA_STATIONS_URL = "https://data.ny.gov/resource/39hk-dx4f.json"
MTA_ENTRANCES_URL = "https://data.ny.gov/resource/i9wp-a4ja.json"

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SEED_SNAPSHOT_PATH = DATA_DIR / "nyc_subway_seed.json.gz"

BOROUGH_NAMES: dict[str, str] = {
    "M": "Manhattan",
    "Bk": "Brooklyn",
    "B": "Brooklyn",
    "Q": "Queens",
    "Bx": "Bronx",
    "SI": "Staten Island",
}

ACCESSIBLE_ENTRANCE_TYPES = {"elevator", "ramp", "walkway", "easement - passage"}


def _parse_gtfs_seconds(raw: str) -> int | None:
    parts = (raw or "").strip().split(":")
    if len(parts) != 3:
        return None
    try:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    except ValueError:
        return None


def _resolve_parent_stop(stop_id: str, parents: set[str]) -> str | None:
    if stop_id in parents:
        return stop_id
    if len(stop_id) > 1 and stop_id[-1] in ("N", "S") and stop_id[:-1] in parents:
        return stop_id[:-1]
    return None


def _fetch_socrata_stations(client: httpx.Client) -> dict[str, dict[str, Any]]:
    try:
        resp = client.get(MTA_STATIONS_URL, params={"$limit": 2000}, timeout=30.0)
        resp.raise_for_status()
        out: dict[str, dict[str, Any]] = {}
        for row in resp.json():
            sid = (row.get("gtfs_stop_id") or "").strip()
            if not sid:
                continue
            try:
                ada_val = int(str(row.get("ada", "0")).strip())
            except ValueError:
                ada_val = 0
            ada_notes = (row.get("ada_notes") or "").strip()
            if ada_notes.lower() in ("nan", "none", "null"):
                ada_notes = ""
            b_code = (row.get("borough") or "").strip()
            out[sid] = {
                "complex_id": (row.get("complex_id") or "").strip() or None,
                "borough": BOROUGH_NAMES.get(b_code, b_code),
                "branch_line": (row.get("line") or "").strip(),
                "accessible": ada_val,
                "ada_notes": ada_notes,
                "north_label": (row.get("north_direction_label") or "").strip() or "Uptown",
                "south_label": (row.get("south_direction_label") or "").strip() or "Downtown",
            }
        return out
    except Exception as exc:
        logger.warning("Could not fetch Socrata stations: %s", exc)
        return {}


def _fetch_socrata_entrances(client: httpx.Client) -> list[StationEntrance]:
    try:
        resp = client.get(
            MTA_ENTRANCES_URL,
            params={
                "$limit": 10000,
                "$where": "entrance_latitude is not null and entrance_longitude is not null",
            },
            timeout=60.0,
        )
        resp.raise_for_status()
        entrances: list[StationEntrance] = []
        seen: set[tuple[str, float, float]] = set()
        for row in resp.json():
            sid = (row.get("gtfs_stop_id") or "").strip()
            if not sid:
                continue
            try:
                lat = float(row["entrance_latitude"])
                lon = float(row["entrance_longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            key = (sid, round(lat, 5), round(lon, 5))
            if key in seen:
                continue
            seen.add(key)

            etype = (row.get("entrance_type") or "Entrance").strip()
            entry_ok = str(row.get("entry_allowed", "YES")).strip().upper() == "YES"
            exit_ok = str(row.get("exit_allowed", "YES")).strip().upper() == "YES"
            desc = etype
            if entry_ok and not exit_ok:
                desc += " (Entry Only)"
            elif exit_ok and not entry_ok:
                desc += " (Exit Only)"

            entrances.append(
                StationEntrance(
                    gtfs_stop_id=sid,
                    latitude=round(lat, 6),
                    longitude=round(lon, 6),
                    description=desc,
                    entrance_type=etype,
                    accessible=etype.lower() in ACCESSIBLE_ENTRANCE_TYPES,
                    entry_allowed=entry_ok,
                    exit_allowed=exit_ok,
                )
            )
        return entrances
    except Exception as exc:
        logger.warning("Could not fetch Socrata entrances: %s", exc)
        return []


def fetch_live_mta_dataset(timeout: float = 45.0) -> TransitDataset:
    """Download official MTA GTFS (including shapes.txt) + NY Open Data and build a clean dataset."""
    with httpx.Client(headers={"User-Agent": "AlwaysOnTime/3.0"}, follow_redirects=True) as client:
        logger.info("Downloading MTA static GTFS zip...")
        gtfs_resp = client.get(MTA_GTFS_URL, timeout=timeout)
        gtfs_resp.raise_for_status()
        socrata_stations = _fetch_socrata_stations(client)
        socrata_entrances = _fetch_socrata_entrances(client)

    raw_stations: dict[str, dict[str, Any]] = {}
    routes_meta: dict[str, RouteMeta] = {}
    edge_samples_all: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    edge_samples_day: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    transfers_map: dict[tuple[str, str], int] = {}

    # Track representative shapes per canonical line (keeping distinct terminal branches)
    shape_line_counts: dict[tuple[str, str], int] = defaultdict(int)

    with zipfile.ZipFile(io.BytesIO(gtfs_resp.content)) as zf:
        # 1. routes.txt
        if "routes.txt" in zf.namelist():
            with zf.open("routes.txt") as f:
                for idx, row in enumerate(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))):
                    rid = normalize_route_id(row.get("route_id"))
                    if not rid:
                        continue
                    def_bg, def_fg = line_color_pair(rid)
                    raw_bg = (row.get("route_color") or "").strip()
                    bg = f"#{raw_bg}" if raw_bg else def_bg
                    fg = "#111827" if rid in ("N", "Q", "R", "W") else def_fg
                    try:
                        order = int(row.get("route_sort_order") or idx)
                    except ValueError:
                        order = idx
                    routes_meta[rid] = RouteMeta(
                        route_id=rid,
                        short_name=(row.get("route_short_name") or rid).strip(),
                        long_name=(row.get("route_long_name") or "").strip(),
                        color=bg,
                        text_color=fg,
                        sort_order=order,
                    )

        # 2. stops.txt
        with zf.open("stops.txt") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                if row.get("location_type") != "1":
                    continue
                sid = row["stop_id"].strip()
                meta = socrata_stations.get(sid, {})
                raw_stations[sid] = {
                    "gtfs_stop_id": sid,
                    "complex_id": meta.get("complex_id"),
                    "name": row["stop_name"].strip(),
                    "borough": meta.get("borough", ""),
                    "branch_line": meta.get("branch_line", ""),
                    "latitude": round(float(row["stop_lat"]), 6),
                    "longitude": round(float(row["stop_lon"]), 6),
                    "lines": set(),
                    "accessible": meta.get("accessible", 0),
                    "ada_notes": meta.get("ada_notes", ""),
                    "north_label": meta.get("north_label", "Uptown"),
                    "south_label": meta.get("south_label", "Downtown"),
                }

        parent_ids = set(raw_stations.keys())

        # 3. trips.txt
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
                shape_id = (row.get("shape_id") or "").strip()
                if shape_id and ("weekday" in sid or not weekday_trips):
                    shape_line_counts[(base_route_id(rid), shape_id)] += 1

        # 4. stop_times.txt
        with zf.open("stop_times.txt") as f:
            reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
            cur_trip: str | None = None
            prev_parent: str | None = None
            prev_dep: int | None = None

            for row in reader:
                tid = row["trip_id"].strip()
                trip_rid = trip_route.get(tid)
                if not trip_rid:
                    continue
                parent = _resolve_parent_stop(row["stop_id"].strip(), parent_ids)
                if not parent:
                    continue

                arr_sec = _parse_gtfs_seconds(row.get("arrival_time", ""))
                dep_sec = _parse_gtfs_seconds(row.get("departure_time", "")) or arr_sec
                raw_stations[parent]["lines"].add(trip_rid)

                if tid == cur_trip and prev_parent and prev_parent != parent:
                    if prev_dep is not None and arr_sec is not None:
                        delta = arr_sec - prev_dep
                        if 30 <= delta <= 1200:
                            edge_key = (base_route_id(trip_rid), prev_parent, parent)
                            is_day = tid in weekday_trips and (7 * 3600 <= prev_dep <= 22 * 3600)
                            if is_day and len(edge_samples_day[edge_key]) < 50:
                                edge_samples_day[edge_key].append(delta)
                            if len(edge_samples_all[edge_key]) < 50:
                                edge_samples_all[edge_key].append(delta)
                else:
                    cur_trip = tid

                prev_parent = parent
                prev_dep = dep_sec

        # 5. transfers.txt
        if "transfers.txt" in zf.namelist():
            with zf.open("transfers.txt") as f:
                for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                    u = (row.get("from_stop_id") or "").strip()
                    v = (row.get("to_stop_id") or "").strip()
                    if not u or not v or u == v or u not in parent_ids or v not in parent_ids:
                        continue
                    try:
                        min_t = max(60, min(int(row.get("min_transfer_time") or 180), 600))
                    except ValueError:
                        min_t = 180
                    if (u, v) not in transfers_map or min_t < transfers_map[(u, v)]:
                        transfers_map[(u, v)] = min_t

        # 6. shapes.txt — pick up to 3 most-used distinct branch shapes per canonical subway line
        chosen_shapes: dict[str, str] = {}  # shape_id -> canonical line_id
        by_line_shapes: dict[str, list[tuple[int, str]]] = defaultdict(list)
        for (line_id, shape_id), count in shape_line_counts.items():
            by_line_shapes[line_id].append((count, shape_id))

        # Keep up to 4 candidate shapes per line (we'll deduplicate identical endpoints below)
        candidate_shape_ids: set[str] = set()
        for line_id, items in by_line_shapes.items():
            items.sort(reverse=True)
            for _, sid in items[:6]:
                chosen_shapes[sid] = line_id
                candidate_shape_ids.add(sid)

        raw_shapes: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
        if "shapes.txt" in zf.namelist():
            with zf.open("shapes.txt") as f:
                for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                    sid = (row.get("shape_id") or "").strip()
                    if sid not in candidate_shape_ids:
                        continue
                    try:
                        seq = int(row["shape_pt_sequence"])
                        lat = float(row["shape_pt_lat"])
                        lon = float(row["shape_pt_lon"])
                    except (KeyError, ValueError):
                        continue
                    raw_shapes[sid].append((seq, lon, lat))

    # Deduplicate directional twins (A->B vs B->A) per line while preserving true branches
    final_shapes: list[TrackShape] = []
    seen_endpoints_per_line: dict[str, set[tuple[tuple[float, float], tuple[float, float]]]] = defaultdict(
        set
    )
    for line_id, items in sorted(by_line_shapes.items()):
        items.sort(reverse=True)
        bg, _ = line_color_pair(line_id)
        added_for_line = 0
        for _, sid in items[:6]:
            pts_seq = raw_shapes.get(sid)
            if not pts_seq or len(pts_seq) < 2:
                continue
            pts_seq.sort(key=lambda t: t[0])
            coords_raw = [(lon, lat) for _, lon, lat in pts_seq]
            p_start = (round(coords_raw[0][0], 2), round(coords_raw[0][1], 2))
            p_end = (round(coords_raw[-1][0], 2), round(coords_raw[-1][1], 2))
            ep_key = (min(p_start, p_end), max(p_start, p_end))
            if ep_key in seen_endpoints_per_line[line_id]:
                continue
            seen_endpoints_per_line[line_id].add(ep_key)
            simplified = simplify_polyline(coords_raw, epsilon=0.00018)
            if len(simplified) >= 2:
                final_shapes.append(
                    TrackShape(shape_id=sid, line_id=line_id, color=bg, coordinates=simplified)
                )
                added_for_line += 1
            if added_for_line >= 3:
                break

    # Supplement transfers from shared MTA complex_id
    by_complex: dict[str, list[str]] = defaultdict(list)
    for sid, st in raw_stations.items():
        if st["complex_id"]:
            by_complex[st["complex_id"]].append(sid)
    for group in by_complex.values():
        if len(group) < 2:
            continue
        for u in group:
            for v in group:
                if u != v and (u, v) not in transfers_map:
                    transfers_map[(u, v)] = 180
    for (u, v), t in list(transfers_map.items()):
        if (v, u) not in transfers_map:
            transfers_map[(v, u)] = t

    order_index = {line: idx for idx, line in enumerate(CANONICAL_LINE_ORDER)}
    final_stations: list[Station] = []
    active_ids: set[str] = set()
    for sid in sorted(raw_stations.keys()):
        st = raw_stations[sid]
        if not st["lines"]:
            continue
        sorted_lines = sorted(
            {base_route_id(line) for line in st["lines"] if line},
            key=lambda line: (order_index.get(line, 999), line),
        )
        final_stations.append(Station(**{**st, "lines": sorted_lines}))
        active_ids.add(sid)

    final_entrances = [e for e in socrata_entrances if e.gtfs_stop_id in active_ids]

    final_edges: list[TrackEdge] = []
    for line_id, u, v in sorted(set(edge_samples_all) | set(edge_samples_day)):
        if u not in active_ids or v not in active_ids:
            continue
        samples = edge_samples_day.get((line_id, u, v))
        is_day = bool(samples)
        if not samples:
            samples = edge_samples_all[(line_id, u, v)]
            if len(samples) < 2:
                continue
        final_edges.append(
            TrackEdge(
                line_id=line_id,
                from_stop_id=u,
                to_stop_id=v,
                travel_seconds=int(round(statistics.median(samples))),
                daytime=is_day,
            )
        )

    final_transfers = [
        TransferConnection(from_stop_id=u, to_stop_id=v, min_transfer_time=t)
        for (u, v), t in sorted(transfers_map.items())
        if u in active_ids and v in active_ids
    ]

    final_routes = sorted(routes_meta.values(), key=lambda r: (r.sort_order, r.route_id))

    dataset = TransitDataset(
        generated_at=datetime.now(UTC).isoformat(),
        source="MTA Official GTFS (incl. shapes.txt) + NY Open Data (39hk-dx4f, i9wp-a4ja)",
        stations=final_stations,
        entrances=final_entrances,
        track_edges=final_edges,
        transfers=final_transfers,
        routes=final_routes,
        track_shapes=final_shapes,
    )
    logger.info(
        "Built MTA v3 dataset: %d stations, %d entrances, %d edges, %d transfers, %d track shapes",
        len(final_stations),
        len(final_entrances),
        len(final_edges),
        len(final_transfers),
        len(final_shapes),
    )
    return dataset


def save_seed_snapshot(dataset: TransitDataset, path: Path = SEED_SNAPSHOT_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(dataset.model_dump(mode="json"), fh, separators=(",", ":"))
    size_kb = path.stat().st_size / 1024.0
    logger.info("Saved MTA v3 seed snapshot to %s (%.1f KB)", path, size_kb)
    return path


def load_seed_snapshot(path: Path = SEED_SNAPSHOT_PATH) -> TransitDataset | None:
    if not path.exists():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return TransitDataset.model_validate(json.load(fh))
