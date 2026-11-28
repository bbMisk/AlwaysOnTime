"""Pure state-expanded A* multi-corridor NYC Subway router (zero I/O)."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

from app.domain.transit import Station, base_route_id
from app.engine.geo import WALKING_SPEED_MPS
from app.engine.graph import TransitGraph

HIGH_FREQ_LINES = frozenset({"1", "2", "3", "4", "5", "6", "7", "A", "E", "F", "L", "N", "Q", "GS"})
MED_FREQ_LINES = frozenset({"B", "C", "D", "J", "M", "R", "W"})

# Admissible upper bound on NYC subway average speed (~72 mph = 32 m/s) for A* heuristic
_MAX_SUBWAY_SPEED_MPS = 32.0
_NYC_LAT_M = 111_000.0
_NYC_LON_M = 84_000.0


@dataclass(frozen=True, slots=True)
class RawSegment:
    line: str
    from_stop_id: str
    to_stop_id: str
    stops: tuple[str, ...]
    ride_seconds: float
    transfer_seconds: float
    transfer_from_station: str | None = None


@dataclass(frozen=True, slots=True)
class RawItinerary:
    origin_station: Station
    dest_station: Station
    origin_walk_m: float
    dest_walk_m: float
    segments: tuple[RawSegment, ...]
    estimated_total_sec: float

    @property
    def lines_used(self) -> list[str]:
        return [seg.line for seg in self.segments]

    @property
    def transfer_count(self) -> int:
        return max(0, len(self.segments) - 1)

    @property
    def station_pair_key(self) -> tuple[str, str]:
        return (self.origin_station.gtfs_stop_id, self.dest_station.gtfs_stop_id)


def _expected_wait_sec(line_id: str, prefer_high_frequency: bool) -> float:
    if line_id in HIGH_FREQ_LINES:
        return 180.0
    if line_id in MED_FREQ_LINES:
        return 360.0 if prefer_high_frequency else 270.0
    return 540.0 if prefer_high_frequency else 390.0


def find_best_itinerary(
    graph: TransitGraph,
    origin_candidates: list[tuple[Station, float]],
    dest_candidates: list[tuple[Station, float]],
    *,
    walk_weight: float = 1.0,
    transfer_penalty_sec: float = 240.0,
    max_transfers: int = 3,
    line_penalties_sec: dict[str, float] | None = None,
    avoid_lines: set[str] | None = None,
    accessible_only: bool = False,
    excluded_stops: set[str] | None = None,
    prefer_high_frequency: bool = False,
) -> RawItinerary | None:
    """Run state-expanded A* over `(gtfs_stop_id, line_id, transfers_used)`."""
    if not origin_candidates or not dest_candidates:
        return None

    avoid = {base_route_id(line) for line in (avoid_lines or set())}
    penalties = line_penalties_sec or {}

    dest_walk: dict[str, tuple[float, float]] = {}
    dest_coords: list[tuple[float, float, float]] = []
    for st, walk_m in dest_candidates:
        w_sec = walk_m / WALKING_SPEED_MPS
        dest_walk[st.gtfs_stop_id] = (w_sec, walk_m)
        dest_coords.append((st.latitude, st.longitude, w_sec * walk_weight))

    # Admissible heuristic cache: lower bound on remaining cost from `stop_id` to destination
    h_cache: dict[str, float] = {}
    by_gtfs = graph.by_gtfs

    def _heuristic(stop_id: str) -> float:
        cached = h_cache.get(stop_id)
        if cached is not None:
            return cached
        st = by_gtfs[stop_id]
        slat, slon = st.latitude, st.longitude
        best_h = float("inf")
        for dlat, dlon, dw_cost in dest_coords:
            dy = (slat - dlat) * _NYC_LAT_M
            dx = (slon - dlon) * _NYC_LON_M
            # Slight 0.96 factor guarantees flat-earth distance never overestimates geodesic
            h_val = (math.hypot(dx, dy) * 0.96) / _MAX_SUBWAY_SPEED_MPS + dw_cost
            if h_val < best_h:
                best_h = h_val
        h_cache[stop_id] = best_h
        return best_h

    origin_walk: dict[str, tuple[float, float]] = {}

    State = tuple[str, str, int]
    # Priority queue tuple: (f_score, g_cost, real_sec, transfers_used, stop_id, line_id)
    pq: list[tuple[float, float, float, int, str, str]] = []
    # Monotonic dominance table: best_costs[(stop, line)][t] = best cost with <= t transfers
    inf = float("inf")
    slots_n = max_transfers + 1
    best_costs: dict[tuple[str, str], list[float]] = {}
    parent: dict[State, tuple[State | None, str, float]] = {}

    def _try_relax(stop_id: str, line_id: str, tr_used: int, g_cost: float) -> bool:
        key = (stop_id, line_id)
        slots = best_costs.get(key)
        if slots is None:
            slots = [inf] * slots_n
            best_costs[key] = slots
        elif g_cost >= slots[tr_used]:
            return False
        for t in range(tr_used, slots_n):
            if g_cost < slots[t]:
                slots[t] = g_cost
            else:
                break
        return True

    for st, walk_m in origin_candidates:
        sid = st.gtfs_stop_id
        walk_sec = walk_m / WALKING_SPEED_MPS
        origin_walk[sid] = (walk_sec, walk_m)
        h_val = _heuristic(sid)
        for line_id in graph.lines_at_stop.get(sid, ()):
            if line_id in avoid:
                continue
            wait = _expected_wait_sec(line_id, prefer_high_frequency)
            g_cost = walk_sec * walk_weight + wait + penalties.get(line_id, 0.0)
            if _try_relax(sid, line_id, 0, g_cost):
                parent[(sid, line_id, 0)] = (None, "board", walk_sec)
                heapq.heappush(pq, (g_cost + h_val, g_cost, walk_sec + wait, 0, sid, line_id))

    best_goal_cost = inf
    best_goal_state: State | None = None
    best_goal_real_sec = 0.0

    rail_adj = graph.rail_adj
    lines_at_stop = graph.lines_at_stop
    transfers = graph.transfers

    while pq:
        f_score, g_cost, real_sec, tr_used, stop_id, line_id = heapq.heappop(pq)
        if f_score >= best_goal_cost:
            break
        if g_cost > best_costs[(stop_id, line_id)][tr_used] + 1e-6:
            continue

        state: State = (stop_id, line_id, tr_used)
        prev_info = parent.get(state)
        has_ridden = prev_info is not None and prev_info[0] is not None

        if has_ridden and stop_id in dest_walk:
            d_walk_sec, _ = dest_walk[stop_id]
            total_cost = g_cost + d_walk_sec * walk_weight
            if total_cost < best_goal_cost:
                best_goal_cost = total_cost
                best_goal_state = state
                best_goal_real_sec = real_sec + d_walk_sec

        # Continue along current line
        for nxt_stop, travel_sec in rail_adj.get((stop_id, line_id), ()):
            nxt_cost = g_cost + travel_sec
            if nxt_cost >= best_goal_cost:
                continue
            nxt_f = nxt_cost + _heuristic(nxt_stop)
            if nxt_f < best_goal_cost and _try_relax(nxt_stop, line_id, tr_used, nxt_cost):
                parent[(nxt_stop, line_id, tr_used)] = (state, "ride", float(travel_sec))
                heapq.heappush(pq, (nxt_f, nxt_cost, real_sec + travel_sec, tr_used, nxt_stop, line_id))

        if not has_ridden or tr_used >= max_transfers:
            continue

        cur_st = by_gtfs[stop_id]
        if accessible_only and cur_st.accessible < 1:
            continue
        if excluded_stops and stop_id in excluded_stops:
            continue

        nxt_tr = tr_used + 1

        # Same-station platform transfer
        cur_h = _heuristic(stop_id)
        for other_line in lines_at_stop.get(stop_id, ()):
            if other_line == line_id or other_line in avoid:
                continue
            wait = _expected_wait_sec(other_line, prefer_high_frequency)
            step_real = 90.0 + wait
            nxt_cost = g_cost + step_real + transfer_penalty_sec + penalties.get(other_line, 0.0)
            nxt_f = nxt_cost + cur_h
            if nxt_f < best_goal_cost and _try_relax(stop_id, other_line, nxt_tr, nxt_cost):
                parent[(stop_id, other_line, nxt_tr)] = (state, "transfer", step_real)
                heapq.heappush(pq, (nxt_f, nxt_cost, real_sec + step_real, nxt_tr, stop_id, other_line))

        # Official MTA complex transfer
        for other_stop, min_tr_sec in transfers.get(stop_id, ()):
            other_st = by_gtfs.get(other_stop)
            if other_st is None:
                continue
            if accessible_only and other_st.accessible < 1:
                continue
            if excluded_stops and other_stop in excluded_stops:
                continue
            other_h = _heuristic(other_stop)
            for other_line in lines_at_stop.get(other_stop, ()):
                if other_line == line_id or other_line in avoid:
                    continue
                wait = _expected_wait_sec(other_line, prefer_high_frequency)
                step_real = float(min_tr_sec) + wait
                nxt_cost = g_cost + step_real + transfer_penalty_sec + penalties.get(other_line, 0.0)
                nxt_f = nxt_cost + other_h
                if nxt_f < best_goal_cost and _try_relax(other_stop, other_line, nxt_tr, nxt_cost):
                    parent[(other_stop, other_line, nxt_tr)] = (state, "transfer", step_real)
                    heapq.heappush(pq, (nxt_f, nxt_cost, real_sec + step_real, nxt_tr, other_stop, other_line))

    if best_goal_state is None:
        return None

    chain: list[tuple[State, str, float]] = []
    cursor: State | None = best_goal_state
    while cursor is not None:
        prev_st, action, step_sec = parent[cursor]
        chain.append((cursor, action, step_sec))
        cursor = prev_st
    chain.reverse()

    segments: list[RawSegment] = []
    cur_line = ""
    cur_stops: list[str] = []
    cur_ride = 0.0
    cur_tr = 0.0
    cur_tr_from: str | None = None

    for (stop_id, line_id, _), action, step_sec in chain:
        if action == "board":
            cur_line = line_id
            cur_stops = [stop_id]
            cur_ride = 0.0
            cur_tr = 0.0
            cur_tr_from = None
        elif action == "ride":
            cur_stops.append(stop_id)
            cur_ride += step_sec
        elif action == "transfer":
            if len(cur_stops) >= 2:
                segments.append(
                    RawSegment(
                        line=cur_line,
                        from_stop_id=cur_stops[0],
                        to_stop_id=cur_stops[-1],
                        stops=tuple(cur_stops),
                        ride_seconds=cur_ride,
                        transfer_seconds=cur_tr,
                        transfer_from_station=cur_tr_from,
                    )
                )
            prev_stop_name = by_gtfs[cur_stops[-1]].name if cur_stops else None
            cur_line = line_id
            cur_stops = [stop_id]
            cur_ride = 0.0
            cur_tr = step_sec
            cur_tr_from = prev_stop_name

    if len(cur_stops) >= 2:
        segments.append(
            RawSegment(
                line=cur_line,
                from_stop_id=cur_stops[0],
                to_stop_id=cur_stops[-1],
                stops=tuple(cur_stops),
                ride_seconds=cur_ride,
                transfer_seconds=cur_tr,
                transfer_from_station=cur_tr_from,
            )
        )

    if not segments:
        return None

    orig_sid = segments[0].from_stop_id
    dest_sid = segments[-1].to_stop_id
    return RawItinerary(
        origin_station=by_gtfs[orig_sid],
        dest_station=by_gtfs[dest_sid],
        origin_walk_m=origin_walk[orig_sid][1],
        dest_walk_m=dest_walk[dest_sid][1],
        segments=tuple(segments),
        estimated_total_sec=best_goal_real_sec,
    )


def generate_corridor_pool(
    graph: TransitGraph,
    origin_candidates: list[tuple[Station, float]],
    dest_candidates: list[tuple[Station, float]],
    *,
    mild_penalties: dict[str, float],
    safety_penalties: dict[str, float],
    accessible_only: bool = False,
    excluded_stops: set[str] | None = None,
    max_corridors: int = 5,
) -> list[RawItinerary]:
    """Discover a diverse pool of distinct NYC subway corridors for live evaluation."""
    pool: list[RawItinerary] = []
    seen_pairs: set[tuple[str, str]] = set()
    excluded_trunks: set[str] = set()

    def _add(itin: RawItinerary | None) -> bool:
        if itin and itin.station_pair_key not in seen_pairs:
            seen_pairs.add(itin.station_pair_key)
            pool.append(itin)
            seg0 = itin.segments[0]
            excluded_trunks.update(graph.equivalent_lines_for_leg(seg0.from_stop_id, seg0.to_stop_id))
            excluded_trunks.add(seg0.line)
            return True
        return False

    r_fast = find_best_itinerary(
        graph,
        origin_candidates,
        dest_candidates,
        walk_weight=1.0,
        transfer_penalty_sec=180.0,
        line_penalties_sec=mild_penalties,
        accessible_only=accessible_only,
        excluded_stops=excluded_stops,
    )
    _add(r_fast)

    _add(
        find_best_itinerary(
            graph,
            origin_candidates,
            dest_candidates,
            walk_weight=1.05,
            transfer_penalty_sec=380.0,
            line_penalties_sec=safety_penalties,
            accessible_only=accessible_only,
            excluded_stops=excluded_stops,
            prefer_high_frequency=True,
        )
    )

    _add(
        find_best_itinerary(
            graph,
            origin_candidates,
            dest_candidates,
            walk_weight=3.2,
            transfer_penalty_sec=210.0,
            line_penalties_sec=mild_penalties,
            accessible_only=accessible_only,
            excluded_stops=excluded_stops,
        )
    )

    for _ in range(3):
        if len(pool) >= max_corridors:
            break
        alt = find_best_itinerary(
            graph,
            origin_candidates,
            dest_candidates,
            walk_weight=1.1,
            transfer_penalty_sec=240.0,
            line_penalties_sec=mild_penalties,
            avoid_lines=excluded_trunks,
            accessible_only=accessible_only,
            excluded_stops=excluded_stops,
        )
        if not alt:
            break
        if r_fast and alt.estimated_total_sec > r_fast.estimated_total_sec + 900:
            break
        if not _add(alt):
            break

    return pool
