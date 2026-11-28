"""Transfer-aware NYC Subway routing engine and real-time multi-corridor reliability planner.

Uses a state-expanded directed transit graph where nodes represent `(gtfs_stop_id, line_id)`:
- Rail edges carry actual median GTFS inter-station travel times (express vs. local)
- Transfer edges model same-station line transfers and official MTA complex transfers
- Generates multiple distinct subway corridors, evaluates them against REAL live MTA
  arrivals (including equivalent trunk lines serving the same leg), and selects:
    1. Safest Bet (highest reliability score, active alert avoidance, backup train buffer)
    2. Fastest (shortest actual live door-to-door time including real wait)
    3. Least Walking (minimum door-to-entrance + entrance-to-door walking distance)
    4. Smart Contingency (automatic alternate when active disruptions impact primary lines)
"""

from __future__ import annotations

import heapq
import logging
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from app.db import get_db, get_db_path
from app.models import Station, StationEntrance, haversine_meters
from app.services.accessibility import (
    build_ada_outage_stop_set,
    fetch_elevator_outages,
    match_outages_for_station,
)
from app.services.geocoding import MANHATTAN_GRID_FACTOR, WALKING_SPEED_MPS, get_walking_route
from app.services.mta_feeds import (
    NYC_TZ,
    detect_leg_direction_and_duration,
    fetch_station_arrivals,
    fetch_subway_alerts,
    get_service_status_summary,
)
from app.services.transit_data import DEFAULT_LINE_COLORS, base_route_id

logger = logging.getLogger(__name__)

HIGH_FREQ_LINES = {"1", "2", "3", "4", "5", "6", "7", "A", "E", "F", "L", "N", "Q", "GS"}
MED_FREQ_LINES = {"B", "C", "D", "J", "M", "R", "W"}
LOW_FREQ_LINES = {"G", "Z", "FS", "H", "SI"}

_graph_lock = threading.Lock()
_cached_graph: TransitNetwork | None = None
_cached_db_path: str | None = None


def reset_graph_cache() -> None:
    """Clear the cached transit network graph."""
    global _cached_graph, _cached_db_path
    with _graph_lock:
        _cached_graph = None
        _cached_db_path = None


class TransitNetwork:
    """In-memory representation of the NYC Subway graph loaded from SQLite."""

    def __init__(
        self,
        stations: list[dict[str, Any]],
        track_edges: list[dict[str, Any]],
        transfers: list[dict[str, Any]],
    ) -> None:
        self.stations: list[dict[str, Any]] = stations
        self.by_gtfs: dict[str, dict[str, Any]] = {s["gtfs_stop_id"]: s for s in stations}
        self.by_id: dict[int, dict[str, Any]] = {s["id"]: s for s in stations}

        self.rail_adj: dict[tuple[str, str], list[tuple[str, int]]] = defaultdict(list)
        self.lines_at_stop: dict[str, set[str]] = defaultdict(set)

        for edge in track_edges:
            u = edge["from_stop_id"]
            v = edge["to_stop_id"]
            line = edge["line_id"]
            sec = int(edge["travel_seconds"])
            if u in self.by_gtfs and v in self.by_gtfs:
                self.rail_adj[(u, line)].append((v, sec))
                self.lines_at_stop[u].add(line)
                self.lines_at_stop[v].add(line)

        self.transfers: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for tr in transfers:
            u = tr["from_stop_id"]
            v = tr["to_stop_id"]
            if u in self.by_gtfs and v in self.by_gtfs and u != v:
                self.transfers[u].append((v, int(tr["min_transfer_time"])))

    def nearby_stations(
        self,
        lat: float,
        lon: float,
        max_distance_m: float = 2000.0,
        limit: int = 10,
        accessible_only: bool = False,
        ada_outage_stops: set[str] | None = None,
    ) -> list[tuple[dict[str, Any], float]]:
        """Find nearest active stations with estimated walking distance in meters."""
        candidates: list[tuple[dict[str, Any], float]] = []
        for st in self.stations:
            stop_id = st["gtfs_stop_id"]
            if stop_id not in self.lines_at_stop:
                continue
            if accessible_only:
                if int(st.get("accessible", 0)) < 1:
                    continue
                if ada_outage_stops and stop_id in ada_outage_stops:
                    continue
            straight = haversine_meters(lat, lon, st["latitude"], st["longitude"])
            if straight <= max_distance_m:
                candidates.append((st, straight * MANHATTAN_GRID_FACTOR))

        candidates.sort(key=lambda pair: pair[1])
        return candidates[:limit]

    def equivalent_lines_for_leg(self, from_stop_id: str, to_stop_id: str, max_hops: int = 25) -> set[str]:
        """Find all subway lines that directly connect `from_stop_id` to `to_stop_id` (same trunk)."""
        shared = self.lines_at_stop.get(from_stop_id, set()) & self.lines_at_stop.get(to_stop_id, set())
        valid: set[str] = set()
        for line in shared:
            # Quick BFS along this single line
            visited = {from_stop_id}
            queue = [(from_stop_id, 0)]
            while queue:
                cur, depth = queue.pop(0)
                if cur == to_stop_id:
                    valid.add(line)
                    break
                if depth >= max_hops:
                    continue
                for nxt, _ in self.rail_adj.get((cur, line), ()):
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append((nxt, depth + 1))
        return valid

    def find_best_itinerary(
        self,
        origin_candidates: list[tuple[dict[str, Any], float]],
        dest_candidates: list[tuple[dict[str, Any], float]],
        *,
        walk_weight: float = 1.0,
        transfer_penalty_sec: float = 240.0,
        max_transfers: int = 3,
        line_penalties_sec: dict[str, float] | None = None,
        avoid_lines: set[str] | None = None,
        accessible_only: bool = False,
        ada_outage_stops: set[str] | None = None,
        prefer_high_frequency: bool = False,
    ) -> dict[str, Any] | None:
        """Run state-expanded Dijkstra from origin station set to destination station set."""
        if not origin_candidates or not dest_candidates:
            return None

        avoid = {base_route_id(line) for line in (avoid_lines or set())}
        line_penalties = line_penalties_sec or {}

        dest_walk_sec: dict[str, tuple[float, float]] = {}
        for st, walk_m in dest_candidates:
            dest_walk_sec[st["gtfs_stop_id"]] = (walk_m / WALKING_SPEED_MPS, walk_m)

        def expected_wait_sec(line_id: str) -> float:
            if line_id in HIGH_FREQ_LINES:
                return 180.0
            if line_id in MED_FREQ_LINES:
                return 270.0 if not prefer_high_frequency else 360.0
            return 390.0 if not prefer_high_frequency else 540.0

        pq: list[tuple[float, float, int, str, str]] = []
        best_cost: dict[tuple[str, str, int], float] = {}
        parent: dict[tuple[str, str, int], tuple[tuple[str, str, int] | None, str, float]] = {}

        origin_walk_info: dict[str, tuple[float, float]] = {}
        for st, walk_m in origin_candidates:
            stop_id = st["gtfs_stop_id"]
            walk_sec = walk_m / WALKING_SPEED_MPS
            origin_walk_info[stop_id] = (walk_sec, walk_m)
            for line_id in self.lines_at_stop.get(stop_id, ()):
                if line_id in avoid:
                    continue
                wait = expected_wait_sec(line_id)
                penalty = line_penalties.get(line_id, 0.0)
                cost = walk_sec * walk_weight + wait + penalty
                real_sec = walk_sec + wait
                state = (stop_id, line_id, 0)
                if cost < best_cost.get(state, float("inf")):
                    best_cost[state] = cost
                    parent[state] = (None, "board", walk_sec)
                    heapq.heappush(pq, (cost, real_sec, 0, stop_id, line_id))

        best_goal_cost = float("inf")
        best_goal_state: tuple[str, str, int] | None = None
        best_goal_real_sec = 0.0

        while pq:
            cost, real_sec, tr_used, stop_id, line_id = heapq.heappop(pq)
            state = (stop_id, line_id, tr_used)
            if cost > best_cost.get(state, float("inf")) + 1e-6:
                continue
            if cost >= best_goal_cost:
                break

            prev_info = parent.get(state)
            has_ridden = prev_info is not None and prev_info[0] is not None

            if has_ridden and stop_id in dest_walk_sec:
                d_walk_sec, _ = dest_walk_sec[stop_id]
                total_cost = cost + d_walk_sec * walk_weight
                if total_cost < best_goal_cost:
                    best_goal_cost = total_cost
                    best_goal_state = state
                    best_goal_real_sec = real_sec + d_walk_sec

            for nxt_stop, travel_sec in self.rail_adj.get((stop_id, line_id), ()):
                nxt_state = (nxt_stop, line_id, tr_used)
                nxt_cost = cost + travel_sec
                if nxt_cost < best_cost.get(nxt_state, float("inf")):
                    best_cost[nxt_state] = nxt_cost
                    parent[nxt_state] = (state, "ride", float(travel_sec))
                    heapq.heappush(pq, (nxt_cost, real_sec + travel_sec, tr_used, nxt_stop, line_id))

            if not has_ridden or tr_used >= max_transfers:
                continue

            cur_st = self.by_gtfs[stop_id]
            if accessible_only:
                if int(cur_st.get("accessible", 0)) < 1:
                    continue
                if ada_outage_stops and stop_id in ada_outage_stops:
                    continue

            for other_line in self.lines_at_stop.get(stop_id, ()):
                if other_line == line_id or other_line in avoid:
                    continue
                wait = expected_wait_sec(other_line)
                step_real = 90.0 + wait
                step_cost = 90.0 + wait + transfer_penalty_sec + line_penalties.get(other_line, 0.0)
                nxt_state = (stop_id, other_line, tr_used + 1)
                nxt_cost = cost + step_cost
                if nxt_cost < best_cost.get(nxt_state, float("inf")):
                    best_cost[nxt_state] = nxt_cost
                    parent[nxt_state] = (state, "transfer_same", step_real)
                    heapq.heappush(pq, (nxt_cost, real_sec + step_real, tr_used + 1, stop_id, other_line))

            for other_stop, min_tr_sec in self.transfers.get(stop_id, ()):
                if accessible_only:
                    other_st = self.by_gtfs.get(other_stop)
                    if not other_st or int(other_st.get("accessible", 0)) < 1:
                        continue
                    if ada_outage_stops and other_stop in ada_outage_stops:
                        continue
                for other_line in self.lines_at_stop.get(other_stop, ()):
                    if other_line == line_id or other_line in avoid:
                        continue
                    wait = expected_wait_sec(other_line)
                    step_real = float(min_tr_sec) + wait
                    step_cost = float(min_tr_sec) + wait + transfer_penalty_sec + line_penalties.get(other_line, 0.0)
                    nxt_state = (other_stop, other_line, tr_used + 1)
                    nxt_cost = cost + step_cost
                    if nxt_cost < best_cost.get(nxt_state, float("inf")):
                        best_cost[nxt_state] = nxt_cost
                        parent[nxt_state] = (state, "transfer_complex", step_real)
                        heapq.heappush(pq, (nxt_cost, real_sec + step_real, tr_used + 1, other_stop, other_line))

        if best_goal_state is None:
            return None

        chain: list[tuple[tuple[str, str, int], str, float]] = []
        cursor: tuple[str, str, int] | None = best_goal_state
        while cursor is not None:
            prev_state, action, step_sec = parent[cursor]
            chain.append((cursor, action, step_sec))
            cursor = prev_state
        chain.reverse()

        segments: list[dict[str, Any]] = []
        current_seg: dict[str, Any] | None = None

        for (stop_id, line_id, _), action, step_sec in chain:
            st_obj = self.by_gtfs[stop_id]
            if action == "board":
                current_seg = {
                    "line": line_id,
                    "from_stop_id": stop_id,
                    "to_stop_id": stop_id,
                    "stops": [stop_id],
                    "ride_seconds": 0.0,
                    "transfer_seconds": 0.0,
                    "transfer_from_station": None,
                }
            elif action == "ride" and current_seg is not None:
                current_seg["stops"].append(stop_id)
                current_seg["to_stop_id"] = stop_id
                current_seg["ride_seconds"] += step_sec
            elif action in ("transfer_same", "transfer_complex") and current_seg is not None:
                segments.append(current_seg)
                prev_end_stop = current_seg["to_stop_id"]
                current_seg = {
                    "line": line_id,
                    "from_stop_id": stop_id,
                    "to_stop_id": stop_id,
                    "stops": [stop_id],
                    "ride_seconds": 0.0,
                    "transfer_seconds": step_sec,
                    "transfer_from_station": self.by_gtfs[prev_end_stop]["name"],
                    "transfer_at_station": st_obj["name"],
                }

        if current_seg is not None and len(current_seg["stops"]) >= 2:
            segments.append(current_seg)

        if not segments:
            return None

        origin_stop_id = segments[0]["from_stop_id"]
        dest_stop_id = segments[-1]["to_stop_id"]
        origin_walk_sec, origin_walk_m = origin_walk_info[origin_stop_id]
        dest_walk_sec, dest_walk_m = dest_walk_sec[dest_stop_id]

        total_rail_sec = sum(s["ride_seconds"] for s in segments)
        total_transfer_sec = sum(s["transfer_seconds"] for s in segments)

        return {
            "origin_station": self.by_gtfs[origin_stop_id],
            "dest_station": self.by_gtfs[dest_stop_id],
            "origin_walk_m": origin_walk_m,
            "dest_walk_m": dest_walk_m,
            "origin_walk_min": max(1, int(round(origin_walk_sec / 60))) if origin_walk_m > 30 else 0,
            "dest_walk_min": max(1, int(round(dest_walk_sec / 60))) if dest_walk_m > 30 else 0,
            "subway_min": max(2, int(round((total_rail_sec + total_transfer_sec) / 60))),
            "segments": segments,
            "lines_used": [s["line"] for s in segments],
            "transfer_count": max(0, len(segments) - 1),
            "estimated_total_sec": best_goal_real_sec,
            "corridor_key": (origin_stop_id, dest_stop_id, tuple(s["line"] for s in segments)),
            "station_pair_key": (origin_stop_id, dest_stop_id),
        }


def get_transit_network() -> TransitNetwork:
    """Load or return cached TransitNetwork for the active SQLite database."""
    global _cached_graph, _cached_db_path
    db_path = get_db_path()

    with _graph_lock:
        if _cached_graph is not None and _cached_db_path == db_path:
            return _cached_graph

    db = get_db()
    stations = Station.get_all()
    edges = [
        dict(r)
        for r in db.execute(
            "SELECT line_id, from_stop_id, to_stop_id, travel_seconds FROM track_edges"
        ).fetchall()
    ]
    transfers = [
        dict(r)
        for r in db.execute(
            "SELECT from_stop_id, to_stop_id, min_transfer_time FROM station_transfers"
        ).fetchall()
    ]
    network = TransitNetwork(stations, edges, transfers)

    with _graph_lock:
        _cached_graph = network
        _cached_db_path = db_path
    return network


def _fallback_direction(from_station: dict[str, Any], next_station: dict[str, Any]) -> str:
    dlat = next_station["latitude"] - from_station["latitude"]
    dlon = next_station["longitude"] - from_station["longitude"]
    if abs(dlat) >= abs(dlon) * 0.6:
        return "N" if dlat >= 0 else "S"
    return "N" if dlon >= 0 else "S"


def _compute_headway_stats(arrivals: list[dict[str, Any]], line_id: str) -> tuple[float, float]:
    if len(arrivals) >= 2:
        gaps = []
        for i in range(len(arrivals) - 1):
            gap = (arrivals[i + 1]["arrival_timestamp"] - arrivals[i]["arrival_timestamp"]) / 60.0
            if 0.5 <= gap <= 45:
                gaps.append(gap)
        if gaps:
            return round(sum(gaps) / len(gaps), 1), round(max(gaps), 1)
    if line_id in HIGH_FREQ_LINES:
        return 6.0, 10.0
    if line_id in MED_FREQ_LINES:
        return 9.0, 14.0
    return 12.0, 18.0


def _select_catchable_trains(
    arrivals: list[dict[str, Any]],
    walk_to_min: int,
    line_id: str,
    direction_label: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Select primary catchable train + backup train and compute catchability status."""
    bg, fg = DEFAULT_LINE_COLORS.get(line_id, ("#808183", "#FFFFFF"))

    if not arrivals:
        est_wait = walk_to_min + (5 if line_id in HIGH_FREQ_LINES else 8)
        now_nyc = datetime.now(tz=NYC_TZ)
        est_primary = {
            "route_id": line_id,
            "base_route_id": line_id,
            "minutes_away": est_wait,
            "arrival_time": (now_nyc + timedelta(minutes=est_wait)).strftime("%-I:%M %p"),
            "direction_label": direction_label,
            "destination": direction_label,
            "color": bg,
            "text_color": fg,
            "estimated": True,
        }
        est_backup_min = est_wait + (6 if line_id in HIGH_FREQ_LINES else 10)
        est_backup = {
            **est_primary,
            "minutes_away": est_backup_min,
            "arrival_time": (now_nyc + timedelta(minutes=est_backup_min)).strftime("%-I:%M %p"),
        }
        return [est_primary, est_backup], {
            "status": "estimated",
            "label": "Estimated schedule",
            "buffer_min": est_wait - walk_to_min,
        }

    comfortable = [a for a in arrivals if a["minutes_away"] >= walk_to_min + 1]
    tight = [a for a in arrivals if a["minutes_away"] == walk_to_min]

    chosen: list[dict[str, Any]] = []
    if comfortable:
        primary = comfortable[0]
        chosen.append(primary)
        buffer_min = primary["minutes_away"] - walk_to_min
        if buffer_min >= 3:
            catch_info = {
                "status": "comfortable",
                "label": f"Comfortable (+{buffer_min} min buffer)",
                "buffer_min": buffer_min,
            }
        else:
            catch_info = {
                "status": "brisk",
                "label": f"Leave now (+{buffer_min} min buffer)",
                "buffer_min": buffer_min,
            }
        backups = [a for a in comfortable[1:] if a["minutes_away"] >= primary["minutes_away"] + 2]
        if backups:
            chosen.append(backups[0])
    elif tight:
        primary = tight[0]
        chosen.append(primary)
        catch_info = {
            "status": "tight",
            "label": "Tight connection (0 min buffer)",
            "buffer_min": 0,
        }
        after = [a for a in arrivals if a["minutes_away"] > primary["minutes_away"] + 1]
        if after:
            chosen.append(after[0])
    else:
        primary = arrivals[-1]
        chosen.append(primary)
        buffer_min = primary["minutes_away"] - walk_to_min
        catch_info = {
            "status": "risk",
            "label": "Live train departs before arrival",
            "buffer_min": buffer_min,
        }

    return chosen, catch_info


def _evaluate_candidate(
    network: TransitNetwork,
    itinerary: dict[str, Any],
    origin_coords: dict[str, Any],
    dest_coords: dict[str, Any],
    *,
    active_alerts: list[dict[str, Any]],
    elevator_outages: list[dict[str, Any]],
    accessible_only: bool = False,
    allow_remote_walk: bool = True,
    fetch_live: bool = True,
    avoid_lines: set[str] | None = None,
) -> dict[str, Any]:
    """Enrich a candidate itinerary with entrances, walking routes, live shared-trunk arrivals, and reliability."""
    origin_st = itinerary["origin_station"]
    dest_st = itinerary["dest_station"]

    orig_ent, _ = StationEntrance.find_nearest(
        origin_coords["latitude"],
        origin_coords["longitude"],
        origin_st["id"],
        accessible_only=accessible_only,
        require_entry=True,
    )
    dest_ent, _ = StationEntrance.find_nearest(
        dest_coords["latitude"],
        dest_coords["longitude"],
        dest_st["id"],
        accessible_only=accessible_only,
        require_exit=True,
    )

    orig_ent_lat = orig_ent["latitude"] if orig_ent else origin_st["latitude"]
    orig_ent_lon = orig_ent["longitude"] if orig_ent else origin_st["longitude"]
    orig_ent_desc = orig_ent["description"] if orig_ent else "Station Entrance"

    dest_ent_lat = dest_ent["latitude"] if dest_ent else dest_st["latitude"]
    dest_ent_lon = dest_ent["longitude"] if dest_ent else dest_st["longitude"]
    dest_ent_desc = dest_ent["description"] if dest_ent else "Station Exit"

    walk_to = get_walking_route(
        origin_coords["latitude"],
        origin_coords["longitude"],
        orig_ent_lat,
        orig_ent_lon,
        allow_remote=allow_remote_walk,
    )
    walk_from = get_walking_route(
        dest_ent_lat,
        dest_ent_lon,
        dest_coords["latitude"],
        dest_coords["longitude"],
        allow_remote=allow_remote_walk,
    )

    origin_walk_min = walk_to["duration"]
    dest_walk_min = walk_from["duration"]

    # Check ALL equivalent trunk lines serving the first leg (e.g. A/C/E or N/Q/R/W)
    first_seg = itinerary["segments"][0]
    first_line = first_seg["line"]
    equiv_lines = network.equivalent_lines_for_leg(first_seg["from_stop_id"], first_seg["to_stop_id"])
    equiv_lines.add(first_line)
    if avoid_lines:
        filtered = equiv_lines - {base_route_id(line) for line in avoid_lines}
        if filtered:
            equiv_lines = filtered

    first_next_st = network.by_gtfs[first_seg["stops"][1]]
    first_dir: str | None = None
    live_first_leg_min: int | None = None

    if fetch_live:
        for cand_line in [first_line, *(sorted(equiv_lines - {first_line}))]:
            d, dur = detect_leg_direction_and_duration(
                first_seg["from_stop_id"], first_seg["to_stop_id"], cand_line
            )
            if d:
                first_dir = d
                if dur is not None and live_first_leg_min is None:
                    live_first_leg_min = dur
                break

    if not first_dir:
        first_dir = _fallback_direction(origin_st, first_next_st)

    first_dir_label = origin_st["north_label"] if first_dir == "N" else origin_st["south_label"]

    raw_arrivals: list[dict[str, Any]] = []
    if fetch_live:
        raw_arrivals = fetch_station_arrivals(
            gtfs_stop_id=origin_st["gtfs_stop_id"],
            station_lines=sorted(equiv_lines),
            north_label=origin_st.get("north_label", "Uptown"),
            south_label=origin_st.get("south_label", "Downtown"),
            stations_by_gtfs=network.by_gtfs,
            allowed_lines=equiv_lines,
            direction_filter=first_dir,
            limit=25,
        )

    avg_gap, max_gap = _compute_headway_stats(raw_arrivals, first_line)
    trains, catchability = _select_catchable_trains(
        raw_arrivals,
        origin_walk_min,
        first_line,
        first_dir_label,
    )

    # If a live shared-trunk train (e.g. R instead of Q) is arriving first, use its actual line!
    active_first_line = first_line
    if trains and not trains[0].get("estimated"):
        live_base = trains[0].get("base_route_id") or base_route_id(trains[0].get("route_id"))
        if live_base in equiv_lines:
            active_first_line = live_base
        if fetch_live and trains[0].get("trip_id"):
            _, exact_dur = detect_leg_direction_and_duration(
                first_seg["from_stop_id"],
                first_seg["to_stop_id"],
                active_first_line,
                preferred_trip_id=trains[0]["trip_id"],
            )
            if exact_dur is not None:
                live_first_leg_min = exact_dur

    formatted_segments: list[dict[str, Any]] = []
    total_subway_min = 0
    all_intermediate_names: list[str] = []
    flat_subway_path: list[list[float]] = []
    active_lines_used: list[str] = []

    for idx, seg in enumerate(itinerary["segments"]):
        line_id = active_first_line if idx == 0 else seg["line"]
        active_lines_used.append(line_id)
        bg, fg = DEFAULT_LINE_COLORS.get(line_id, ("#808183", "#FFFFFF"))
        stop_objs = [network.by_gtfs[sid] for sid in seg["stops"]]
        seg_coords = [[s["latitude"], s["longitude"]] for s in stop_objs]
        flat_subway_path.extend(seg_coords)

        if idx == 0 and live_first_leg_min is not None:
            seg_min = live_first_leg_min
        else:
            seg_min = max(2, int(round(seg["ride_seconds"] / 60)))

        transfer_min = int(round(seg["transfer_seconds"] / 60)) if idx > 0 else 0
        total_subway_min += seg_min + transfer_min

        seg_dir = first_dir if idx == 0 else _fallback_direction(stop_objs[0], stop_objs[1])
        seg_dir_label = stop_objs[0]["north_label"] if seg_dir == "N" else stop_objs[0]["south_label"]

        stop_names = [s["name"] for s in stop_objs]
        all_intermediate_names.extend(stop_names[1:])

        alt_lines = sorted(equiv_lines - {line_id}) if idx == 0 else []

        formatted_segments.append({
            "line": line_id,
            "alternative_lines": alt_lines,
            "color": bg,
            "text_color": fg,
            "from_station": stop_objs[0]["name"],
            "from_station_id": stop_objs[0]["id"],
            "to_station": stop_objs[-1]["name"],
            "to_station_id": stop_objs[-1]["id"],
            "direction": seg_dir,
            "direction_label": seg_dir_label,
            "stop_count": max(1, len(stop_objs) - 1),
            "stops": [
                {"id": s["id"], "name": s["name"], "coordinates": [s["latitude"], s["longitude"]]}
                for s in stop_objs
            ],
            "coordinates": seg_coords,
            "duration_min": seg_min,
            "transfer_min": transfer_min,
            "transfer_from": seg.get("transfer_from_station"),
        })

    wait_min = max(0, trains[0]["minutes_away"] - origin_walk_min) if trains else 0
    if trains and catchability["status"] == "risk":
        wait_min = max(4, int(round(avg_gap / 2)))

    lines_used_set = set(active_lines_used)
    route_delays: list[dict[str, Any]] = []
    seen_alert_ids: set[str] = set()
    for alert in active_alerts:
        matched_lines = sorted(lines_used_set & set(alert.get("lines") or []))
        if matched_lines and alert["id"] not in seen_alert_ids:
            seen_alert_ids.add(alert["id"])
            for ml in matched_lines:
                route_delays.append({
                    "line": ml,
                    "status": alert["alert_type"],
                    "category": alert["category"],
                    "severity": alert["severity"],
                    "alert": {
                        "header": alert["header"],
                        "description": alert["description"],
                    },
                })

    key_stations = [origin_st, dest_st]
    for seg in itinerary["segments"][1:]:
        key_stations.append(network.by_gtfs[seg["from_stop_id"]])
    station_elevator_alerts: list[dict[str, Any]] = []
    seen_eq: set[str] = set()
    for st in key_stations:
        for out in match_outages_for_station(st["name"], st.get("lines", ""), elevator_outages):
            if out["equipment"] not in seen_eq and out.get("is_elevator"):
                seen_eq.add(out["equipment"])
                station_elevator_alerts.append({
                    "station": st["name"],
                    "equipment": out["equipment"],
                    "serving": out["serving"],
                    "reason": out["reason"],
                    "ada": out["ada"],
                })

    reliability_score = 100
    reliability_reasons: list[str] = []

    has_suspended = any(d["category"] == "SUSPENDED" for d in route_delays)
    has_delays = any(d["category"] == "DELAYS" for d in route_delays)
    has_change = any(d["category"] in ("SERVICE CHANGE", "PLANNED WORK") for d in route_delays)

    if has_suspended:
        reliability_score -= 45
        reliability_reasons.append("Active service suspension on route")
    elif has_delays:
        reliability_score -= 25
        reliability_reasons.append("Active MTA delays reported")
    elif has_change:
        reliability_score -= 10
        reliability_reasons.append("Service change / planned work")

    if avg_gap >= 14:
        reliability_score -= 18
        reliability_reasons.append(f"Long train intervals (~{avg_gap:.0f} min)")
    elif avg_gap >= 10:
        reliability_score -= 8
        reliability_reasons.append(f"Moderate intervals (~{avg_gap:.0f} min)")

    transfers = itinerary["transfer_count"]
    if transfers == 1:
        reliability_score -= 8
        reliability_reasons.append("1 transfer required")
    elif transfers >= 2:
        reliability_score -= 16
        reliability_reasons.append(f"{transfers} transfers required")

    if not trains or trains[0].get("estimated"):
        reliability_score -= 10
        reliability_reasons.append("Schedule estimate (live feed sparse)")
    elif catchability["status"] == "risk":
        reliability_score -= 12
        reliability_reasons.append("Next live train departs before walk completes")
    elif catchability["status"] == "tight":
        reliability_score -= 6
        reliability_reasons.append("Tight walk-to-train margin")

    if len(trains) >= 2 and not trains[1].get("estimated"):
        backup_gap = trains[1]["minutes_away"] - trains[0]["minutes_away"]
        if backup_gap <= 8:
            reliability_score += 4

    if accessible_only and station_elevator_alerts:
        reliability_score -= 25
        reliability_reasons.append("Elevator outage reported on route")

    if not reliability_reasons:
        reliability_reasons.append("Good service & frequent live trains")

    reliability_score = max(10, min(100, reliability_score))
    total_walk_m = walk_to["distance"] + walk_from["distance"]
    total_time = origin_walk_min + wait_min + total_subway_min + dest_walk_min

    return {
        "strategy": "alternative",
        "strategy_name": "Alternative Route",
        "strategy_desc": "Alternate subway corridor",
        "strategy_badges": [],
        "reliability_score": reliability_score,
        "reliability_reasons": reliability_reasons,
        "catchability": catchability,
        "origin_station": {
            "id": origin_st["id"],
            "gtfs_stop_id": origin_st["gtfs_stop_id"],
            "name": origin_st["name"],
            "borough": origin_st.get("borough", ""),
            "accessible": bool(origin_st.get("accessible", 0)),
            "coordinates": [origin_st["latitude"], origin_st["longitude"]],
            "entrance_coordinates": [orig_ent_lat, orig_ent_lon],
            "entrance_description": orig_ent_desc,
            "lines": [line.strip() for line in (origin_st.get("lines") or "").split(",") if line.strip()],
            "walk_distance": round(walk_to["distance"] / 1000.0, 2),
            "walk_distance_m": int(round(walk_to["distance"])),
            "walk_time": origin_walk_min,
            "walk_route": walk_to["route"],
        },
        "destination_station": {
            "id": dest_st["id"],
            "gtfs_stop_id": dest_st["gtfs_stop_id"],
            "name": dest_st["name"],
            "borough": dest_st.get("borough", ""),
            "accessible": bool(dest_st.get("accessible", 0)),
            "coordinates": [dest_st["latitude"], dest_st["longitude"]],
            "entrance_coordinates": [dest_ent_lat, dest_ent_lon],
            "entrance_description": dest_ent_desc,
            "lines": [line.strip() for line in (dest_st.get("lines") or "").split(",") if line.strip()],
            "walk_distance": round(walk_from["distance"] / 1000.0, 2),
            "walk_distance_m": int(round(walk_from["distance"])),
            "walk_time": dest_walk_min,
            "walk_route": walk_from["route"],
        },
        "trains": trains,
        "segments": formatted_segments,
        "transfer_count": transfers,
        "direct_line": transfers == 0,
        "shared_lines": list(dict.fromkeys(active_lines_used)),
        "total_walking_m": int(round(total_walk_m)),
        "total_time": {
            "walking": origin_walk_min + dest_walk_min,
            "wait": wait_min,
            "subway": total_subway_min,
            "total": total_time,
        },
        "train_frequency": {
            "avg_gap": avg_gap,
            "max_gap": max_gap,
        },
        "delays": route_delays,
        "elevator_alerts": station_elevator_alerts,
        "intermediate_stations": all_intermediate_names,
        "subway_path": flat_subway_path,
        "_corridor_sig": (origin_st["gtfs_stop_id"], dest_st["gtfs_stop_id"], tuple(active_lines_used)),
    }


def plan_subway_routes(
    origin_coords: dict[str, Any],
    dest_coords: dict[str, Any],
    *,
    accessible_only: bool = False,
    allow_remote_walk: bool = True,
    fetch_live: bool = True,
) -> dict[str, Any]:
    """Plan real-time multi-corridor NYC subway routes with reliability ranking and Smart Contingency."""
    network = get_transit_network()

    direct_dist_m = haversine_meters(
        origin_coords["latitude"],
        origin_coords["longitude"],
        dest_coords["latitude"],
        dest_coords["longitude"],
    )

    active_alerts = fetch_subway_alerts(include_upcoming=False) if fetch_live else []
    status_summary = get_service_status_summary() if fetch_live else {"line_map": {}}
    elevator_outages = fetch_elevator_outages(include_upcoming=False) if fetch_live else []
    ada_outage_stops = build_ada_outage_stop_set(network.stations, elevator_outages) if accessible_only else set()

    origin_candidates = network.nearby_stations(
        origin_coords["latitude"],
        origin_coords["longitude"],
        max_distance_m=2400.0,
        limit=10,
        accessible_only=accessible_only,
        ada_outage_stops=ada_outage_stops,
    )
    dest_candidates = network.nearby_stations(
        dest_coords["latitude"],
        dest_coords["longitude"],
        max_distance_m=2400.0,
        limit=10,
        accessible_only=accessible_only,
        ada_outage_stops=ada_outage_stops,
    )

    if not origin_candidates or not dest_candidates:
        if accessible_only:
            raise ValueError(
                "No wheelchair-accessible subway stations with working elevators found within walking distance. "
                "Try disabling the ADA-only filter or choosing another location."
            )
        raise ValueError("Could not find nearby NYC subway stations within walking distance.")

    mild_penalties: dict[str, float] = {}
    safety_penalties: dict[str, float] = {}
    for line_id, info in status_summary.get("line_map", {}).items():
        st = info.get("status", "GOOD SERVICE")
        if st == "SUSPENDED":
            mild_penalties[line_id] = 900.0
            safety_penalties[line_id] = 1500.0
        elif st == "DELAYS":
            mild_penalties[line_id] = 180.0
            safety_penalties[line_id] = 480.0
        elif st in ("SERVICE CHANGE", "PLANNED WORK"):
            mild_penalties[line_id] = 60.0
            safety_penalties[line_id] = 180.0

    # Generate a diverse pool of distinct candidate corridors using fast Dijkstra runs
    raw_pool: list[dict[str, Any]] = []
    seen_corridors: set[tuple] = set()

    def _add_candidate(itin: dict[str, Any] | None) -> None:
        if itin and itin["station_pair_key"] not in seen_corridors:
            seen_corridors.add(itin["station_pair_key"])
            raw_pool.append(itin)

    # 1. Baseline fastest
    r_fast = network.find_best_itinerary(
        origin_candidates, dest_candidates,
        walk_weight=1.0, transfer_penalty_sec=180.0,
        line_penalties_sec=mild_penalties,
        accessible_only=accessible_only, ada_outage_stops=ada_outage_stops,
    )
    _add_candidate(r_fast)

    # 2. Alert-averse / direct-preferring
    r_safe = network.find_best_itinerary(
        origin_candidates, dest_candidates,
        walk_weight=1.05, transfer_penalty_sec=380.0,
        line_penalties_sec=safety_penalties,
        accessible_only=accessible_only, ada_outage_stops=ada_outage_stops,
        prefer_high_frequency=True,
    )
    _add_candidate(r_safe)

    # 3. Minimum walking
    r_walk = network.find_best_itinerary(
        origin_candidates, dest_candidates,
        walk_weight=3.2, transfer_penalty_sec=210.0,
        line_penalties_sec=mild_penalties,
        accessible_only=accessible_only, ada_outage_stops=ada_outage_stops,
    )
    _add_candidate(r_walk)

    # 4 & 5. Discover 2 additional distinct corridors by excluding previously chosen trunk lines
    excluded_trunks: set[str] = set()
    for _ in range(3):
        if len(raw_pool) >= 5:
            break
        for existing in raw_pool:
            seg0 = existing["segments"][0]
            excluded_trunks |= network.equivalent_lines_for_leg(seg0["from_stop_id"], seg0["to_stop_id"])
            excluded_trunks.add(seg0["line"])
        alt = network.find_best_itinerary(
            origin_candidates, dest_candidates,
            walk_weight=1.1, transfer_penalty_sec=240.0,
            line_penalties_sec=mild_penalties,
            avoid_lines=excluded_trunks,
            accessible_only=accessible_only, ada_outage_stops=ada_outage_stops,
        )
        if not alt:
            break
        # Only keep competitive alternate corridors (within +15 min of baseline)
        if r_fast and alt["estimated_total_sec"] > r_fast["estimated_total_sec"] + 900:
            break
        before_len = len(raw_pool)
        _add_candidate(alt)
        if len(raw_pool) == before_len:
            break

    if not raw_pool:
        raise ValueError("No subway route found between these locations.")

    # Evaluate every candidate corridor against REAL live MTA arrivals
    evaluated = [
        _evaluate_candidate(
            network,
            itin,
            origin_coords,
            dest_coords,
            active_alerts=active_alerts,
            elevator_outages=elevator_outages,
            accessible_only=accessible_only,
            allow_remote_walk=allow_remote_walk,
            fetch_live=fetch_live,
        )
        for itin in raw_pool
    ]

    # Pick winners using REAL live data
    safest_pick = max(
        evaluated,
        key=lambda r: (
            r["reliability_score"],
            1 if r["direct_line"] else 0,
            -r["total_time"]["total"],
            -r["train_frequency"]["avg_gap"],
        ),
    )
    fastest_pick = min(
        evaluated,
        key=lambda r: (
            r["total_time"]["total"],
            r["transfer_count"],
            r["total_walking_m"],
        ),
    )
    least_walk_pick = min(
        evaluated,
        key=lambda r: (
            r["total_walking_m"],
            r["total_time"]["total"],
        ),
    )

    # Assemble deduplicated, ordered route cards with merged strategy badges when one route wins multiple
    ordered_routes: list[dict[str, Any]] = []
    by_sig: dict[tuple, dict[str, Any]] = {}

    def _assign_strategy(pick: dict[str, Any], sid: str, sname: str, sdesc: str) -> None:
        sig = pick["_corridor_sig"]
        if sig in by_sig:
            existing = by_sig[sig]
            if sname not in existing["strategy_badges"]:
                existing["strategy_badges"].append(sname)
            return
        card = dict(pick)
        card["strategy"] = sid
        card["strategy_name"] = sname
        card["strategy_desc"] = sdesc
        card["strategy_badges"] = [sname]
        by_sig[sig] = card
        ordered_routes.append(card)

    _assign_strategy(
        safest_pick,
        "safest",
        "Safest Bet",
        "Highest reliability score, live backup buffer, and disruption avoidance",
    )
    _assign_strategy(
        fastest_pick,
        "fastest",
        "Fastest",
        "Shortest live door-to-door time including real train wait",
    )
    _assign_strategy(
        least_walk_pick,
        "least_walking",
        "Least Walking",
        "Minimizes total walking distance to and from subway entrances",
    )

    # Add up to 1 additional distinct competitive corridor if we have fewer than 3 cards
    for cand in sorted(evaluated, key=lambda r: (r["total_time"]["total"], -r["reliability_score"])):
        if len(ordered_routes) >= 3:
            break
        if cand["_corridor_sig"] not in by_sig:
            _assign_strategy(
                cand,
                "alternative",
                "Alternative Line",
                "Alternate subway corridor for flexibility",
            )

    # Smart Contingency: if the top Safest Bet still has active delays/suspensions or low reliability,
    # explicitly route around those troubled lines
    top_route = ordered_routes[0]
    troubled_lines = {
        d["line"]
        for d in top_route["delays"]
        if d.get("category") in ("SUSPENDED", "DELAYS")
    }
    if not troubled_lines and top_route["reliability_score"] < 75:
        troubled_lines = set(top_route["shared_lines"])

    if troubled_lines:
        contingency_raw = network.find_best_itinerary(
            origin_candidates,
            dest_candidates,
            walk_weight=1.15,
            transfer_penalty_sec=240.0,
            line_penalties_sec=safety_penalties,
            avoid_lines=troubled_lines,
            accessible_only=accessible_only,
            ada_outage_stops=ada_outage_stops,
            prefer_high_frequency=True,
        )
        if contingency_raw:
            contingency_eval = _evaluate_candidate(
                network,
                contingency_raw,
                origin_coords,
                dest_coords,
                active_alerts=active_alerts,
                elevator_outages=elevator_outages,
                accessible_only=accessible_only,
                allow_remote_walk=allow_remote_walk,
                fetch_live=fetch_live,
                avoid_lines=troubled_lines,
            )
            if contingency_eval["_corridor_sig"] not in by_sig:
                avoid_label = ", ".join(sorted(troubled_lines))
                contingency_eval["strategy"] = "contingency"
                contingency_eval["strategy_name"] = "Smart Contingency"
                contingency_eval["strategy_desc"] = f"Bypasses {avoid_label} line disruptions"
                contingency_eval["strategy_badges"] = ["Smart Contingency"]
                ordered_routes.insert(1, contingency_eval)

    # Strip internal keys before JSON response
    for route in ordered_routes:
        route.pop("_corridor_sig", None)

    direct_walk_hint = None
    if direct_dist_m < 900:
        walk_only = get_walking_route(
            origin_coords["latitude"],
            origin_coords["longitude"],
            dest_coords["latitude"],
            dest_coords["longitude"],
            allow_remote=allow_remote_walk,
        )
        direct_walk_hint = {
            "distance_km": round(walk_only["distance"] / 1000.0, 2),
            "duration_min": walk_only["duration"],
        }

    return {
        "origin": {
            "address": origin_coords.get("display_name", ""),
            "coordinates": [origin_coords["latitude"], origin_coords["longitude"]],
            "display_name": origin_coords.get("display_name", ""),
        },
        "destination": {
            "address": dest_coords.get("display_name", ""),
            "coordinates": [dest_coords["latitude"], dest_coords["longitude"]],
            "display_name": dest_coords.get("display_name", ""),
        },
        "accessible_only": accessible_only,
        "direct_walk_hint": direct_walk_hint,
        "routes": ordered_routes,
        "generated_at": datetime.now(tz=NYC_TZ).strftime("%-I:%M %p"),
    }
