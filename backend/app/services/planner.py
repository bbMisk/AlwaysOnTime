"""Async route planning orchestration service."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Literal

from app.domain.realtime import ElevatorOutage, ServiceAlert
from app.domain.routing import (
    DirectWalkHint,
    EndpointStationInfo,
    GeoPoint,
    RouteDelayNotice,
    RouteElevatorNotice,
    RouteLeg,
    RouteOption,
    RoutePlanRequest,
    RoutePlanResponse,
    RouteStop,
    TimeBreakdown,
)
from app.domain.transit import Station, base_route_id, line_color_pair
from app.engine.geo import haversine_meters
from app.engine.graph import TransitGraph
from app.engine.matcher import build_ada_outage_stop_set, match_outages_for_station
from app.engine.router import RawItinerary, find_best_itinerary, generate_corridor_pool
from app.engine.scoring import (
    NYC_TZ,
    compute_headway,
    compute_leave_by_plan,
    compute_reliability_score,
    format_clock_nyc,
    rank_and_deduplicate_routes,
    select_catchable_trains,
)
from app.infrastructure.database import TransitRepository
from app.infrastructure.geocoding import GeocodingClient
from app.infrastructure.mta_realtime import MTARealtimeClient


def _fallback_direction(from_st: Station, next_st: Station) -> str:
    dlat = next_st.latitude - from_st.latitude
    dlon = next_st.longitude - from_st.longitude
    if abs(dlat) >= abs(dlon) * 0.6:
        return "N" if dlat >= 0 else "S"
    return "N" if dlon >= 0 else "S"


class PlannerService:
    """Plans live multi-corridor NYC subway trips with Arrive-By & Smart Contingency."""

    def __init__(
        self,
        repo: TransitRepository,
        graph: TransitGraph,
        mta: MTARealtimeClient,
        geocoder: GeocodingClient,
    ) -> None:
        self._repo = repo
        self._graph = graph
        self._mta = mta
        self._geocoder = geocoder

    async def _resolve_endpoint(self, raw: str, lat: float | None, lon: float | None) -> GeoPoint | None:
        if lat is not None and lon is not None:
            label = raw.strip() or await self._geocoder.reverse_geocode(lat, lon)
            return GeoPoint(latitude=lat, longitude=lon, display_name=label)
        return await self._geocoder.geocode(raw, self._graph.stations)

    async def _evaluate_candidate(
        self,
        itin: RawItinerary,
        origin_pt: GeoPoint,
        dest_pt: GeoPoint,
        *,
        active_alerts: list[ServiceAlert],
        elevator_outages: list[ElevatorOutage],
        accessible_only: bool,
        mode: Literal["leave_now", "arrive_by"],
        arrive_by: str | None,
        buffer_profile: Literal["standard", "zero_risk"],
        now_nyc: datetime,
        avoid_lines: set[str] | None = None,
    ) -> RouteOption:
        origin_st = itin.origin_station
        dest_st = itin.dest_station

        orig_ent = self._repo.find_nearest_entrance(
            origin_pt.latitude,
            origin_pt.longitude,
            origin_st.id,
            accessible_only=accessible_only,
            require_entry=True,
        )
        dest_ent = self._repo.find_nearest_entrance(
            dest_pt.latitude,
            dest_pt.longitude,
            dest_st.id,
            accessible_only=accessible_only,
            require_exit=True,
        )

        orig_ent_lat = orig_ent.latitude if orig_ent else origin_st.latitude
        orig_ent_lon = orig_ent.longitude if orig_ent else origin_st.longitude
        orig_ent_desc = orig_ent.description if orig_ent else "Station Entrance"

        dest_ent_lat = dest_ent.latitude if dest_ent else dest_st.latitude
        dest_ent_lon = dest_ent.longitude if dest_ent else dest_st.longitude
        dest_ent_desc = dest_ent.description if dest_ent else "Station Exit"

        # Equivalent trunk lines on first leg (e.g., R/N/Q/W or A/C/E)
        first_seg = itin.segments[0]
        first_line = first_seg.line
        equiv_lines = self._graph.equivalent_lines_for_leg(first_seg.from_stop_id, first_seg.to_stop_id)
        equiv_lines.add(first_line)
        if avoid_lines:
            filtered = equiv_lines - {base_route_id(line) for line in avoid_lines}
            if filtered:
                equiv_lines = filtered

        # Fetch walking routes and first-leg direction concurrently
        walk_to_task = self._geocoder.walking_route(
            origin_pt.latitude, origin_pt.longitude, orig_ent_lat, orig_ent_lon
        )
        walk_from_task = self._geocoder.walking_route(
            dest_ent_lat, dest_ent_lon, dest_pt.latitude, dest_pt.longitude
        )
        dir_tasks = [
            self._mta.detect_leg_direction_and_duration(
                first_seg.from_stop_id, first_seg.to_stop_id, cand_line
            )
            for cand_line in [first_line, *sorted(equiv_lines - {first_line})]
        ]

        walk_to, walk_from, dir_results = await asyncio.gather(
            walk_to_task, walk_from_task, asyncio.gather(*dir_tasks)
        )

        first_dir: str | None = None
        live_first_leg_min: int | None = None
        for d_dir, d_dur in dir_results:
            if d_dir and first_dir is None:
                first_dir = d_dir
            if d_dur is not None and live_first_leg_min is None:
                live_first_leg_min = d_dur
            if first_dir and live_first_leg_min is not None:
                break

        first_next_st = self._graph.by_gtfs[first_seg.stops[1]]
        if not first_dir:
            first_dir = _fallback_direction(origin_st, first_next_st)
        first_dir_label = origin_st.north_label if first_dir == "N" else origin_st.south_label

        raw_arrivals = await self._mta.fetch_station_arrivals(
            origin_st,
            self._graph.by_gtfs,
            allowed_lines=equiv_lines,
            direction_filter=first_dir,
            limit=25,
        )

        headway = compute_headway(raw_arrivals, first_line)
        trains, catchability = select_catchable_trains(
            raw_arrivals, walk_to.duration_min, first_line, first_dir_label, now_nyc
        )

        active_first_line = first_line
        if trains and not trains[0].estimated:
            live_base = trains[0].base_route_id
            if live_base in equiv_lines:
                active_first_line = live_base
            if trains[0].trip_id:
                _, exact_dur = await self._mta.detect_leg_direction_and_duration(
                    first_seg.from_stop_id,
                    first_seg.to_stop_id,
                    active_first_line,
                    preferred_trip_id=trains[0].trip_id,
                )
                if exact_dur is not None:
                    live_first_leg_min = exact_dur

        legs: list[RouteLeg] = []
        total_subway_min = 0
        active_lines_used: list[str] = []

        for idx, seg in enumerate(itin.segments):
            line_id = active_first_line if idx == 0 else seg.line
            active_lines_used.append(line_id)
            bg, fg = line_color_pair(line_id)
            stop_objs = [self._graph.by_gtfs[sid] for sid in seg.stops]
            seg_geom = self._graph.leg_geometry(line_id, list(seg.stops))

            static_seg_min = max(2, int(round(seg.ride_seconds / 60.0)))
            use_live_seg = (
                idx == 0
                and live_first_leg_min is not None
                and max(2, int(round(static_seg_min * 0.55)))
                <= live_first_leg_min
                <= max(static_seg_min * 3, static_seg_min + 25)
            )
            seg_min = live_first_leg_min if use_live_seg and live_first_leg_min is not None else static_seg_min
            tr_min = int(round(seg.transfer_seconds / 60.0)) if idx > 0 else 0
            total_subway_min += seg_min + tr_min

            seg_dir = first_dir if idx == 0 else _fallback_direction(stop_objs[0], stop_objs[1])
            seg_dir_label = stop_objs[0].north_label if seg_dir == "N" else stop_objs[0].south_label
            alt_lines = sorted(equiv_lines - {line_id}) if idx == 0 else []

            legs.append(
                RouteLeg(
                    line=line_id,
                    alternative_lines=alt_lines,
                    color=bg,
                    text_color=fg,
                    from_station_id=stop_objs[0].id,
                    from_station=stop_objs[0].name,
                    to_station_id=stop_objs[-1].id,
                    to_station=stop_objs[-1].name,
                    direction=seg_dir,
                    direction_label=seg_dir_label,
                    stop_count=max(1, len(stop_objs) - 1),
                    stops=[
                        RouteStop(
                            id=s.id,
                            gtfs_stop_id=s.gtfs_stop_id,
                            name=s.name,
                            coordinates=[round(s.longitude, 5), round(s.latitude, 5)],
                        )
                        for s in stop_objs
                    ],
                    geometry=seg_geom,
                    duration_min=seg_min,
                    transfer_min=tr_min,
                    transfer_from=seg.transfer_from_station,
                )
            )

        wait_min = max(0, trains[0].minutes_away - walk_to.duration_min) if trains else 0
        if trains and catchability.status == "risk":
            wait_min = max(4, int(round(headway.avg_gap_min / 2.0)))

        lines_used_set = set(active_lines_used)
        delays: list[RouteDelayNotice] = []
        seen_alert_ids: set[str] = set()
        for alert in active_alerts:
            overlap = sorted(lines_used_set & set(alert.lines))
            if overlap and alert.id not in seen_alert_ids:
                seen_alert_ids.add(alert.id)
                for line in overlap:
                    delays.append(
                        RouteDelayNotice(
                            line=line,
                            status=alert.alert_type,
                            category=alert.category,
                            severity=alert.severity,
                            header=alert.header,
                            description=alert.description,
                        )
                    )

        key_stations = [origin_st, dest_st] + [
            self._graph.by_gtfs[seg.from_stop_id] for seg in itin.segments[1:]
        ]
        elev_notices: list[RouteElevatorNotice] = []
        seen_eq: set[str] = set()
        for st in key_stations:
            for out in match_outages_for_station(st.name, st.lines, elevator_outages):
                if out.is_elevator and out.equipment not in seen_eq:
                    seen_eq.add(out.equipment)
                    elev_notices.append(
                        RouteElevatorNotice(
                            station=st.name,
                            equipment=out.equipment,
                            serving=out.serving,
                            reason=out.reason,
                            ada=out.ada,
                        )
                    )

        rel_score, rel_reasons = compute_reliability_score(
            delays=delays,
            elevator_alerts=elev_notices,
            headway=headway,
            transfer_count=itin.transfer_count,
            trains=trains,
            catchability=catchability,
            accessible_only=accessible_only,
        )

        leave_by_plan = compute_leave_by_plan(
            mode=mode,
            buffer_profile=buffer_profile,
            arrive_by=arrive_by,
            now_nyc=now_nyc,
            origin_walk_min=walk_to.duration_min,
            wait_min=wait_min,
            subway_min=total_subway_min,
            dest_walk_min=walk_from.duration_min,
            trains=trains,
            headway=headway,
        )

        total_min = walk_to.duration_min + wait_min + total_subway_min + walk_from.duration_min
        route_sig = f"{origin_st.gtfs_stop_id}:{dest_st.gtfs_stop_id}:{'-'.join(active_lines_used)}"

        return RouteOption(
            id=route_sig,
            strategy="alternative",
            strategy_name="Alternative",
            strategy_badges=[],
            reliability_score=rel_score,
            reliability_reasons=rel_reasons,
            catchability=catchability,
            leave_by=leave_by_plan,
            origin_station=EndpointStationInfo(
                id=origin_st.id,
                gtfs_stop_id=origin_st.gtfs_stop_id,
                name=origin_st.name,
                borough=origin_st.borough,
                accessible=origin_st.accessible >= 1,
                coordinates=[round(origin_st.longitude, 5), round(origin_st.latitude, 5)],
                entrance_coordinates=[round(orig_ent_lon, 5), round(orig_ent_lat, 5)],
                entrance_description=orig_ent_desc,
                lines=origin_st.lines,
                walk_distance_m=int(round(walk_to.distance_m)),
                walk_time_min=walk_to.duration_min,
                walk_geometry=walk_to.geometry,
            ),
            destination_station=EndpointStationInfo(
                id=dest_st.id,
                gtfs_stop_id=dest_st.gtfs_stop_id,
                name=dest_st.name,
                borough=dest_st.borough,
                accessible=dest_st.accessible >= 1,
                coordinates=[round(dest_st.longitude, 5), round(dest_st.latitude, 5)],
                entrance_coordinates=[round(dest_ent_lon, 5), round(dest_ent_lat, 5)],
                entrance_description=dest_ent_desc,
                lines=dest_st.lines,
                walk_distance_m=int(round(walk_from.distance_m)),
                walk_time_min=walk_from.duration_min,
                walk_geometry=walk_from.geometry,
            ),
            trains=trains,
            segments=legs,
            transfer_count=itin.transfer_count,
            direct_line=itin.transfer_count == 0,
            lines_used=list(dict.fromkeys(active_lines_used)),
            total_walking_m=int(round(walk_to.distance_m + walk_from.distance_m)),
            time_breakdown=TimeBreakdown(
                walking_min=walk_to.duration_min + walk_from.duration_min,
                wait_min=wait_min,
                subway_min=total_subway_min,
                total_min=total_min,
            ),
            headway=headway,
            delays=delays,
            elevator_alerts=elev_notices,
        )

    async def plan(self, req: RoutePlanRequest) -> RoutePlanResponse:
        origin_pt, dest_pt, active_alerts, elevator_outages, net_status = await asyncio.gather(
            self._resolve_endpoint(req.origin, req.origin_lat, req.origin_lon),
            self._resolve_endpoint(req.destination, req.dest_lat, req.dest_lon),
            self._mta.fetch_alerts(include_upcoming=False),
            self._mta.fetch_elevator_outages(include_upcoming=False),
            self._mta.build_network_status(stations_by_gtfs=None),
        )

        if origin_pt is None or dest_pt is None:
            raise ValueError(
                "Could not locate one or both addresses in NYC. Choose a station, landmark, or address from suggestions."
            )

        ada_outage_stops = (
            build_ada_outage_stop_set(self._graph.stations, elevator_outages)
            if req.accessible_only
            else set()
        )

        origin_cands = self._graph.nearby_stations(
            origin_pt.latitude,
            origin_pt.longitude,
            max_distance_m=2400.0,
            limit=10,
            accessible_only=req.accessible_only,
            excluded_stops=ada_outage_stops,
        )
        dest_cands = self._graph.nearby_stations(
            dest_pt.latitude,
            dest_pt.longitude,
            max_distance_m=2400.0,
            limit=10,
            accessible_only=req.accessible_only,
            excluded_stops=ada_outage_stops,
        )

        if not origin_cands or not dest_cands:
            if req.accessible_only:
                raise ValueError(
                    "No wheelchair-accessible subway stations with operational elevators found nearby."
                )
            raise ValueError("No NYC subway stations found within walking distance of one or both locations.")

        mild_penalties: dict[str, float] = {}
        safety_penalties: dict[str, float] = {}
        for line_st in net_status.lines:
            if line_st.status == "SUSPENDED":
                mild_penalties[line_st.line] = 900.0
                safety_penalties[line_st.line] = 1500.0
            elif line_st.status == "DELAYS":
                mild_penalties[line_st.line] = 180.0
                safety_penalties[line_st.line] = 480.0
            elif line_st.status in ("SERVICE CHANGE", "PLANNED WORK"):
                mild_penalties[line_st.line] = 60.0
                safety_penalties[line_st.line] = 180.0

        pool = generate_corridor_pool(
            self._graph,
            origin_cands,
            dest_cands,
            mild_penalties=mild_penalties,
            safety_penalties=safety_penalties,
            accessible_only=req.accessible_only,
            excluded_stops=ada_outage_stops,
        )
        if not pool:
            raise ValueError("No subway route found between these locations.")

        now_nyc = datetime.now(tz=NYC_TZ)
        evaluated = list(
            await asyncio.gather(
                *(
                    self._evaluate_candidate(
                        itin,
                        origin_pt,
                        dest_pt,
                        active_alerts=active_alerts,
                        elevator_outages=elevator_outages,
                        accessible_only=req.accessible_only,
                        mode=req.mode,
                        arrive_by=req.arrive_by,
                        buffer_profile=req.buffer_profile,
                        now_nyc=now_nyc,
                    )
                    for itin in pool
                )
            )
        )

        ordered = rank_and_deduplicate_routes(evaluated)

        # Smart Contingency when top Safest route has active delays/suspensions or low confidence
        if ordered:
            top = ordered[0]
            troubled = {d.line for d in top.delays if d.category in ("SUSPENDED", "DELAYS")}
            if not troubled and top.reliability_score < 75:
                troubled = set(top.lines_used)

            if troubled:
                cont_itin = find_best_itinerary(
                    self._graph,
                    origin_cands,
                    dest_cands,
                    walk_weight=1.15,
                    transfer_penalty_sec=240.0,
                    line_penalties_sec=safety_penalties,
                    avoid_lines=troubled,
                    accessible_only=req.accessible_only,
                    excluded_stops=ada_outage_stops,
                    prefer_high_frequency=True,
                )
                if cont_itin is not None:
                    cont_opt = await self._evaluate_candidate(
                        cont_itin,
                        origin_pt,
                        dest_pt,
                        active_alerts=active_alerts,
                        elevator_outages=elevator_outages,
                        accessible_only=req.accessible_only,
                        mode=req.mode,
                        arrive_by=req.arrive_by,
                        buffer_profile=req.buffer_profile,
                        now_nyc=now_nyc,
                        avoid_lines=troubled,
                    )
                    if all(r.id != cont_opt.id for r in ordered):
                        cont_opt = cont_opt.model_copy(
                            update={
                                "strategy": "contingency",
                                "strategy_name": "Smart Contingency",
                                "strategy_badges": [f"Avoids {', '.join(sorted(troubled))}"],
                            }
                        )
                        ordered.insert(1, cont_opt)

        direct_dist = haversine_meters(
            origin_pt.latitude, origin_pt.longitude, dest_pt.latitude, dest_pt.longitude
        )
        walk_hint: DirectWalkHint | None = None
        if direct_dist < 900.0:
            w = await self._geocoder.walking_route(
                origin_pt.latitude, origin_pt.longitude, dest_pt.latitude, dest_pt.longitude
            )
            walk_hint = DirectWalkHint(distance_m=int(round(w.distance_m)), duration_min=w.duration_min)

        return RoutePlanResponse(
            origin=origin_pt,
            destination=dest_pt,
            accessible_only=req.accessible_only,
            mode=req.mode,
            arrive_by=req.arrive_by,
            direct_walk_hint=walk_hint,
            routes=ordered,
            generated_at=format_clock_nyc(now_nyc),
        )
