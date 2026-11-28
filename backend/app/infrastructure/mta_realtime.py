"""Async concurrent MTA GTFS-Realtime, Mercury Alerts, and Elevator Outage client."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from google.transit import gtfs_realtime_pb2
from pydantic import TypeAdapter

from app.domain.realtime import (
    AlertSeverity,
    Arrival,
    ElevatorOutage,
    LineHealthStatus,
    LineStatus,
    LiveTrain,
    NetworkStatusSummary,
    ServiceAlert,
    StatusCounts,
)
from app.domain.transit import (
    CANONICAL_LINE_ORDER,
    Station,
    base_route_id,
    line_color_pair,
    normalize_route_id,
)
from app.engine.matcher import normalize_station_name
from app.engine.scoring import NYC_TZ, format_clock_nyc
from app.infrastructure.cache import AsyncTTLCache

logger = logging.getLogger(__name__)

MTA_FEED_BASE = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds"
MTA_ALERTS_URL = f"{MTA_FEED_BASE}/camsys%2Fsubway-alerts.json"
MTA_ELEVATORS_URL = f"{MTA_FEED_BASE}/nyct%2Fnyct_ene.json"

_FEED_LINES: dict[str, tuple[str, ...]] = {
    "nyct%2Fgtfs": ("1", "2", "3", "4", "5", "5X", "6", "6X", "7", "7X", "GS", "S"),
    "nyct%2Fgtfs-ace": ("A", "C", "E", "H"),
    "nyct%2Fgtfs-bdfm": ("B", "D", "F", "FX", "M", "FS"),
    "nyct%2Fgtfs-g": ("G",),
    "nyct%2Fgtfs-jz": ("J", "Z"),
    "nyct%2Fgtfs-l": ("L",),
    "nyct%2Fgtfs-nqrw": ("N", "Q", "R", "W"),
    "nyct%2Fgtfs-si": ("SI", "SIR"),
}
ALL_SUBWAY_FEEDS: tuple[str, ...] = tuple(_FEED_LINES)
LINE_TO_FEED: dict[str, str] = {
    line: feed_path for feed_path, lines in _FEED_LINES.items() for line in lines
}
_LIVE_TRAINS_ADAPTER: TypeAdapter[list[LiveTrain]] = TypeAdapter(list[LiveTrain])

STATUS_PRIORITY: dict[LineHealthStatus, int] = {
    "SUSPENDED": 4,
    "DELAYS": 3,
    "SERVICE CHANGE": 2,
    "PLANNED WORK": 1,
    "GOOD SERVICE": 0,
}

VEHICLE_STATUS_TEXT: dict[int, str] = {
    0: "Approaching",
    1: "At station",
    2: "In transit to",
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_LINE_TOKEN_RE = re.compile(r"[/,\s-]+")
_ORDER_INDEX: dict[str, int] = {line: idx for idx, line in enumerate(CANONICAL_LINE_ORDER)}


@dataclass(frozen=True, slots=True)
class _RawStopArrival:
    route_id: str
    base_route_id: str
    direction: str
    arrival_ts: int
    terminal_parent_id: str
    trip_id: str
    stop_id: str


@dataclass(frozen=True, slots=True)
class _RawTrip:
    trip_id: str
    # parent_stop_id -> (stop_seq_idx, direction, dep_ts, arr_ts)
    stops: dict[str, tuple[int, str, int | None, int | None]]


@dataclass(frozen=True, slots=True)
class _RawVehicle:
    vid: str
    route_id: str
    base_route_id: str
    parent_stop_id: str
    direction: str
    status_text: str
    timestamp: int | None


@dataclass(frozen=True, slots=True)
class ParsedFeed:
    """Pre-indexed GTFS-RT feed built once per refresh for O(1) station & trip queries."""

    arrivals_by_stop: dict[str, tuple[_RawStopArrival, ...]]
    trips_by_line: dict[str, tuple[_RawTrip, ...]]
    vehicles: tuple[_RawVehicle, ...]


def split_stop_direction(stop_id: str) -> tuple[str, str]:
    if len(stop_id) > 1 and stop_id[-1] in ("N", "S"):
        return stop_id[:-1], stop_id[-1]
    return stop_id, ""


def parse_feed_message(feed: gtfs_realtime_pb2.FeedMessage) -> ParsedFeed:
    """Single-pass parse of a GTFS-RT FeedMessage into indexed Python structures."""
    arr_map: dict[str, list[_RawStopArrival]] = defaultdict(list)
    trips_map: dict[str, list[_RawTrip]] = defaultdict(list)
    vehicles: list[_RawVehicle] = []

    for entity in feed.entity:
        if entity.HasField("trip_update"):
            tu = entity.trip_update
            if tu.HasField("trip") and tu.trip.HasField("route_id"):
                updates = tu.stop_time_update
                if updates:
                    route_id = normalize_route_id(tu.trip.route_id)
                    base_rid = base_route_id(route_id)
                    trip_id = tu.trip.trip_id if tu.trip.HasField("trip_id") else ""
                    term_parent, _ = split_stop_direction(updates[-1].stop_id)
                    trip_stops: dict[str, tuple[int, str, int | None, int | None]] = {}

                    for idx, stu in enumerate(updates):
                        if not stu.HasField("stop_id"):
                            continue
                        parent_id, direction = split_stop_direction(stu.stop_id)
                        arr_ts = (
                            int(stu.arrival.time)
                            if stu.HasField("arrival") and stu.arrival.HasField("time") and stu.arrival.time > 0
                            else None
                        )
                        dep_ts = (
                            int(stu.departure.time)
                            if stu.HasField("departure")
                            and stu.departure.HasField("time")
                            and stu.departure.time > 0
                            else None
                        )
                        if parent_id not in trip_stops:
                            trip_stops[parent_id] = (idx, direction, dep_ts, arr_ts)
                        eff_ts = arr_ts if arr_ts is not None else dep_ts
                        if eff_ts is not None:
                            arr_map[parent_id].append(
                                _RawStopArrival(
                                    route_id=route_id,
                                    base_route_id=base_rid,
                                    direction=direction,
                                    arrival_ts=eff_ts,
                                    terminal_parent_id=term_parent,
                                    trip_id=trip_id,
                                    stop_id=stu.stop_id,
                                )
                            )

                    if trip_stops:
                        trips_map[base_rid].append(_RawTrip(trip_id=trip_id, stops=trip_stops))

        if entity.HasField("vehicle"):
            veh = entity.vehicle
            if not veh.HasField("stop_id"):
                continue
            parent_id, direction = split_stop_direction(veh.stop_id)
            vid = entity.id or f"{parent_id}_{veh.trip.trip_id}"
            route_id = (
                normalize_route_id(veh.trip.route_id)
                if veh.HasField("trip") and veh.trip.HasField("route_id")
                else "?"
            )
            base_rid = base_route_id(route_id) or "?"
            status_txt = (
                VEHICLE_STATUS_TEXT.get(int(veh.current_status), "In transit to")
                if veh.HasField("current_status")
                else "At station"
            )
            vehicles.append(
                _RawVehicle(
                    vid=vid,
                    route_id=route_id,
                    base_route_id=base_rid,
                    parent_stop_id=parent_id,
                    direction=direction,
                    status_text=status_txt,
                    timestamp=int(veh.timestamp) if veh.HasField("timestamp") else None,
                )
            )

    return ParsedFeed(
        arrivals_by_stop={k: tuple(v) for k, v in arr_map.items()},
        trips_by_line={k: tuple(v) for k, v in trips_map.items()},
        vehicles=tuple(vehicles),
    )


def _pick_plain_english(text_obj: dict[str, Any] | None) -> str:
    if not text_obj:
        return ""
    translations = text_obj.get("translation") or []
    for item in translations:
        if (item.get("language") or "").lower() == "en":
            return str(item.get("text") or "").strip()
    for item in translations:
        raw = str(item.get("text") or "").strip()
        if raw:
            return _HTML_TAG_RE.sub("", raw).strip()
    return ""


def _classify_alert(alert_type: str, header: str) -> tuple[LineHealthStatus, AlertSeverity]:
    at = (alert_type or "").lower()
    hd = (header or "").lower()
    if "suspend" in at or "suspended" in hd or "no trains" in hd:
        return "SUSPENDED", "error"
    if "delay" in at or "delay" in hd or "slow" in hd:
        return "DELAYS", "warning"
    if "planned" in at:
        return "PLANNED WORK", "info"
    if any(
        k in at or k in hd
        for k in ("reroute", "express to local", "local to express", "service change", "bypass")
    ):
        return "SERVICE CHANGE", "warning"
    return "SERVICE CHANGE", "info"


class MTARealtimeClient:
    """Async MTA client with concurrent feed fetching, single-pass indexing, and TTL caching."""

    def __init__(
        self,
        *,
        allow_remote: bool = True,
        api_key: str = "",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.allow_remote = allow_remote
        self._api_key = api_key.strip()
        self._owns_client = http_client is None
        headers = {"User-Agent": "Mozilla/5.0 (compatible; AlwaysOnTime/3.0)"}
        if self._api_key and self._api_key != "your_mta_api_key_here":
            headers["x-api-key"] = self._api_key
        self._http = http_client or httpx.AsyncClient(
            headers=headers,
            timeout=8.0,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            follow_redirects=True,
        )

        self._feed_cache: AsyncTTLCache[ParsedFeed] = AsyncTTLCache(ttl_seconds=25.0)
        self._trains_cache: AsyncTTLCache[tuple[list[LiveTrain], bytes]] = AsyncTTLCache(ttl_seconds=10.0)
        self._alerts_cache: AsyncTTLCache[list[tuple[ServiceAlert, list[tuple[int, int]]]]] = AsyncTTLCache(
            ttl_seconds=45.0
        )
        self._elevators_cache: AsyncTTLCache[list[ElevatorOutage]] = AsyncTTLCache(ttl_seconds=120.0)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    def clear_caches(self) -> None:
        self._feed_cache.clear()
        self._trains_cache.clear()
        self._alerts_cache.clear()
        self._elevators_cache.clear()

    async def fetch_feed(self, feed_path: str) -> ParsedFeed | gtfs_realtime_pb2.FeedMessage | None:
        if not self.allow_remote:
            return None

        async def _load() -> ParsedFeed:
            resp = await self._http.get(f"{MTA_FEED_BASE}/{feed_path}")
            resp.raise_for_status()
            raw = gtfs_realtime_pb2.FeedMessage()
            raw.ParseFromString(resp.content)
            return parse_feed_message(raw)

        try:
            return await self._feed_cache.get_or_load(feed_path, _load)
        except Exception as exc:
            logger.warning("Failed to fetch GTFS-RT feed %s: %s", feed_path, exc)
            return None

    async def _fetch_parsed_feed(self, feed_path: str) -> ParsedFeed | None:
        result = await self.fetch_feed(feed_path)
        if result is None:
            return None
        if isinstance(result, ParsedFeed):
            return result
        return parse_feed_message(result)

    async def fetch_feeds_for_lines(self, lines: set[str] | list[str]) -> list[ParsedFeed]:
        feed_paths = sorted(
            {
                fp
                for line in lines
                if (fp := LINE_TO_FEED.get(normalize_route_id(line)) or LINE_TO_FEED.get(base_route_id(line)))
            }
        )
        if not feed_paths:
            return []
        fetched = await asyncio.gather(*(self._fetch_parsed_feed(fp) for fp in feed_paths))
        return [f for f in fetched if f is not None]

    async def fetch_station_arrivals(
        self,
        station: Station,
        stations_by_gtfs: dict[str, Station],
        *,
        allowed_lines: set[str] | None = None,
        direction_filter: str | None = None,
        max_minutes: int = 60,
        limit: int = 40,
        now_ts: float | None = None,
    ) -> list[Arrival]:
        """Fetch real-time departures strictly filtered to `station.gtfs_stop_id`."""
        query_lines = allowed_lines if allowed_lines else set(station.lines)
        feeds = await self.fetch_feeds_for_lines(query_lines)
        if not feeds:
            return []

        allowed_norm = {base_route_id(line) for line in allowed_lines} if allowed_lines else None
        now = now_ts if now_ts is not None else time.time()
        max_sec = max_minutes * 60
        arrivals: list[Arrival] = []
        seen: set[tuple[str, str, int]] = set()
        stop_key = station.gtfs_stop_id

        for feed in feeds:
            for item in feed.arrivals_by_stop.get(stop_key, ()):
                if allowed_norm is not None and item.base_route_id not in allowed_norm:
                    continue
                if direction_filter and item.direction and item.direction != direction_filter:
                    continue
                delta = item.arrival_ts - now
                if delta < -45 or delta > max_sec:
                    continue

                key = (item.route_id, item.direction, item.arrival_ts)
                if key in seen:
                    continue
                seen.add(key)

                bg, fg = line_color_pair(item.route_id)
                dir_label = (
                    station.north_label
                    if item.direction == "N"
                    else station.south_label
                    if item.direction == "S"
                    else "Train"
                )
                term_st = stations_by_gtfs.get(item.terminal_parent_id)
                arrivals.append(
                    Arrival(
                        route_id=item.route_id,
                        base_route_id=item.base_route_id,
                        minutes_away=max(0, int(round(delta / 60.0))),
                        arrival_time=format_clock_nyc(datetime.fromtimestamp(item.arrival_ts, tz=NYC_TZ)),
                        arrival_timestamp=item.arrival_ts,
                        direction=item.direction,
                        direction_label=dir_label,
                        destination=term_st.name if term_st else dir_label,
                        trip_id=item.trip_id,
                        stop_id=item.stop_id,
                        color=bg,
                        text_color=fg,
                        estimated=False,
                    )
                )

        arrivals.sort(key=lambda a: (a.arrival_timestamp, a.route_id))
        return arrivals[:limit]

    async def detect_leg_direction_and_duration(
        self,
        origin_gtfs_id: str,
        dest_gtfs_id: str,
        line_id: str,
        preferred_trip_id: str | None = None,
    ) -> tuple[str | None, int | None]:
        """Inspect indexed live trips on `line_id` for exact direction ('N'/'S') and real travel time."""
        base_line = base_route_id(line_id)
        fp = LINE_TO_FEED.get(base_line)
        if not fp:
            return None, None
        feed = await self._fetch_parsed_feed(fp)
        if feed is None:
            return None, None

        detected_dir: str | None = None
        best_dur: int | None = None

        for trip in feed.trips_by_line.get(base_line, ()):
            o_info = trip.stops.get(origin_gtfs_id)
            if o_info is None:
                continue
            d_info = trip.stops.get(dest_gtfs_id)
            if d_info is None or d_info[0] <= o_info[0]:
                continue

            orig_dir = o_info[1]
            if orig_dir and not detected_dir:
                detected_dir = orig_dir

            orig_ts = o_info[2] if o_info[2] is not None else o_info[3]
            dest_ts = d_info[3] if d_info[3] is not None else d_info[2]
            if orig_ts and dest_ts and dest_ts > orig_ts:
                dur_min = max(1, int(round((dest_ts - orig_ts) / 60.0)))
                if 1 <= dur_min <= 120:
                    if preferred_trip_id and trip.trip_id == preferred_trip_id:
                        return orig_dir or detected_dir, dur_min
                    if best_dur is None:
                        best_dur = dur_min

        return detected_dir, best_dur

    async def fetch_alerts(
        self, *, include_upcoming: bool = False, now_ts: float | None = None
    ) -> list[ServiceAlert]:
        if not self.allow_remote:
            return []

        async def _load() -> list[tuple[ServiceAlert, list[tuple[int, int]]]]:
            resp = await self._http.get(MTA_ALERTS_URL)
            resp.raise_for_status()
            payload = resp.json()
            parsed: list[tuple[ServiceAlert, list[tuple[int, int]]]] = []

            for ent in payload.get("entity", []):
                alert = ent.get("alert")
                if not alert:
                    continue
                mercury = alert.get("transit_realtime.mercury_alert") or {}
                alert_type = str(mercury.get("alert_type") or "").strip()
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
                    sid = str(ie.get("stop_id") or "").strip()
                    if sid:
                        parent, _ = split_stop_direction(sid)
                        stops_set.add(parent)
                if not lines_set:
                    continue

                periods = [
                    (int(p["start"]) if p.get("start") else 0, int(p["end"]) if p.get("end") else 0)
                    for p in alert.get("active_period", [])
                ]
                category, severity = _classify_alert(alert_type, header)
                sorted_lines = sorted(lines_set, key=lambda line: (_ORDER_INDEX.get(line, 999), line))

                parsed.append(
                    (
                        ServiceAlert(
                            id=str(ent.get("id") or ""),
                            header=header,
                            description=description,
                            alert_type=alert_type or category.title(),
                            category=category,
                            severity=severity,
                            lines=sorted_lines,
                            affected_stops=sorted(stops_set),
                            is_active=True,
                            updated_at=int(mercury.get("updated_at") or mercury.get("created_at") or 0),
                        ),
                        periods,
                    )
                )
            return parsed

        try:
            raw = await self._alerts_cache.get_or_load("mercury_alerts", _load)
        except Exception as exc:
            logger.warning("Failed to fetch Mercury alerts: %s", exc)
            return []

        now = now_ts if now_ts is not None else time.time()
        results: list[ServiceAlert] = []
        for alert_obj, periods in raw:
            active_now = (not periods) or any(
                start <= now and (end == 0 or now <= end) for start, end in periods
            )
            if active_now or include_upcoming:
                results.append(alert_obj if active_now else alert_obj.model_copy(update={"is_active": False}))

        sev_rank = {"error": 0, "warning": 1, "info": 2}
        results.sort(key=lambda a: (0 if a.is_active else 1, sev_rank[a.severity], -a.updated_at))
        return results

    async def fetch_elevator_outages(self, *, include_upcoming: bool = False) -> list[ElevatorOutage]:
        if not self.allow_remote:
            return []

        async def _load() -> list[ElevatorOutage]:
            resp = await self._http.get(MTA_ELEVATORS_URL)
            resp.raise_for_status()
            out: list[ElevatorOutage] = []
            for item in resp.json():
                station_name = str(item.get("station") or "").strip()
                if not station_name:
                    continue
                eq_code = str(item.get("equipmenttype") or "EL").strip().upper()
                trainno = str(item.get("trainno") or "")
                lines = sorted({tok.strip().upper() for tok in _LINE_TOKEN_RE.split(trainno) if tok.strip()})
                out.append(
                    ElevatorOutage(
                        station=station_name,
                        normalized_station=normalize_station_name(station_name),
                        lines=lines,
                        equipment=str(item.get("equipment") or "").strip(),
                        equipment_type="Elevator"
                        if eq_code == "EL"
                        else "Escalator"
                        if eq_code == "ES"
                        else "Other",
                        is_elevator=eq_code == "EL",
                        ada=str(item.get("ADA") or "").strip().upper() == "Y",
                        serving=str(item.get("serving") or "").strip(),
                        reason=str(item.get("reason") or "Out of service").strip(),
                        outage_date=str(item.get("outagedate") or "").strip(),
                        estimated_return=str(item.get("estimatedreturntoservice") or "TBD").strip(),
                        upcoming=str(item.get("isupcomingoutage") or "").strip().upper() == "Y",
                        maintenance=str(item.get("ismaintenanceoutage") or "").strip().upper() == "Y",
                    )
                )
            return out

        try:
            all_items = await self._elevators_cache.get_or_load("ene_outages", _load)
        except Exception as exc:
            logger.warning("Failed to fetch MTA elevator outages: %s", exc)
            return []
        return all_items if include_upcoming else [o for o in all_items if not o.upcoming]

    async def fetch_live_trains_bundle(
        self, stations_by_gtfs: dict[str, Station]
    ) -> tuple[list[LiveTrain], bytes]:
        """Concurrently fetch all 8 GTFS-RT feeds and cache built trains + Rust JSON bytes."""
        if not self.allow_remote:
            return [], b"[]"

        async def _build() -> tuple[list[LiveTrain], bytes]:
            feeds = await asyncio.gather(*(self._fetch_parsed_feed(fp) for fp in ALL_SUBWAY_FEEDS))
            trains: list[LiveTrain] = []
            seen_ids: set[str] = set()
            occupancy: dict[str, int] = {}

            for feed in feeds:
                if feed is None:
                    continue
                for veh in feed.vehicles:
                    st = stations_by_gtfs.get(veh.parent_stop_id)
                    if st is None or veh.vid in seen_ids:
                        continue
                    seen_ids.add(veh.vid)

                    bg, fg = line_color_pair(veh.route_id)
                    slot = occupancy.get(veh.parent_stop_id, 0)
                    occupancy[veh.parent_stop_id] = slot + 1
                    lat_off = 0.00012 * (1 if veh.direction == "N" else -1) + (slot % 3) * 0.00005
                    lon_off = 0.00012 * (1 if slot % 2 == 0 else -1)

                    trains.append(
                        LiveTrain.model_construct(
                            id=veh.vid,
                            route_id=veh.route_id,
                            base_route_id=veh.base_route_id,
                            station_id=st.id,
                            station_name=st.name,
                            gtfs_stop_id=veh.parent_stop_id,
                            direction=veh.direction,
                            direction_label=st.north_label if veh.direction == "N" else st.south_label,
                            status=veh.status_text,
                            latitude=round(st.latitude + lat_off, 6),
                            longitude=round(st.longitude + lon_off, 6),
                            color=bg,
                            text_color=fg,
                            timestamp=veh.timestamp,
                        )
                    )
            return trains, _LIVE_TRAINS_ADAPTER.dump_json(trains)

        return await self._trains_cache.get_or_load(f"all:{id(stations_by_gtfs)}", _build)

    async def fetch_live_trains(self, stations_by_gtfs: dict[str, Station]) -> list[LiveTrain]:
        trains, _ = await self.fetch_live_trains_bundle(stations_by_gtfs)
        return trains

    async def build_network_status(
        self, stations_by_gtfs: dict[str, Station] | None = None
    ) -> NetworkStatusSummary:
        """Build per-line status summary concurrently with live train count."""
        alerts_task = self.fetch_alerts(include_upcoming=False)
        trains_task = (
            self.fetch_live_trains(stations_by_gtfs)
            if stations_by_gtfs is not None
            else asyncio.sleep(0, result=[])
        )
        active_alerts, live_trains = await asyncio.gather(alerts_task, trains_task)

        line_map: dict[str, LineStatus] = {}
        for line in CANONICAL_LINE_ORDER:
            bg, fg = line_color_pair(line)
            line_map[line] = LineStatus(line=line, color=bg, text_color=fg)

        for alert in active_alerts:
            for line in alert.lines:
                entry = line_map.get(line)
                if entry is None:
                    continue
                entry.alert_count += 1
                if STATUS_PRIORITY[alert.category] > STATUS_PRIORITY[entry.status]:
                    entry.status = alert.category
                    entry.severity = alert.severity
                    entry.headline = alert.header

        lines_list = [line_map[line] for line in CANONICAL_LINE_ORDER]
        counts = StatusCounts(
            good_service=sum(1 for x in lines_list if x.status == "GOOD SERVICE"),
            delays=sum(1 for x in lines_list if x.status == "DELAYS"),
            service_change=sum(1 for x in lines_list if x.status == "SERVICE CHANGE"),
            planned_work=sum(1 for x in lines_list if x.status == "PLANNED WORK"),
            suspended=sum(1 for x in lines_list if x.status == "SUSPENDED"),
        )

        overall = "GOOD SERVICE"
        if counts.suspended > 0:
            overall = "PART SUSPENDED"
        elif counts.delays > 0:
            overall = "DELAYS"
        elif counts.service_change > 0:
            overall = "SERVICE CHANGE"
        elif counts.planned_work > 0:
            overall = "PLANNED WORK"

        return NetworkStatusSummary(
            overall_status=overall,
            lines=lines_list,
            counts=counts,
            active_alert_count=len(active_alerts),
            live_train_count=len(live_trains),
            updated_at=format_clock_nyc(datetime.now(tz=NYC_TZ)),
        )
