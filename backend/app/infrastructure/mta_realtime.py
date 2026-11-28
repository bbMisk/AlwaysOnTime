"""Async concurrent MTA GTFS-Realtime, Mercury Alerts, and Elevator Outage client."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from typing import Any

import httpx
from google.transit import gtfs_realtime_pb2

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

ALL_SUBWAY_FEEDS: tuple[str, ...] = (
    "nyct%2Fgtfs",
    "nyct%2Fgtfs-ace",
    "nyct%2Fgtfs-bdfm",
    "nyct%2Fgtfs-g",
    "nyct%2Fgtfs-jz",
    "nyct%2Fgtfs-l",
    "nyct%2Fgtfs-nqrw",
    "nyct%2Fgtfs-si",
)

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


def split_stop_direction(stop_id: str) -> tuple[str, str]:
    if len(stop_id) > 1 and stop_id[-1] in ("N", "S"):
        return stop_id[:-1], stop_id[-1]
    return stop_id, ""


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
            return re.sub(r"<[^>]+>", "", raw).strip()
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
    """Async MTA client with concurrent feed fetching and stale-on-error TTL caching."""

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
        self._http = http_client or httpx.AsyncClient(headers=headers, timeout=12.0, follow_redirects=True)

        self._feed_cache: AsyncTTLCache[gtfs_realtime_pb2.FeedMessage] = AsyncTTLCache(ttl_seconds=25.0)
        self._alerts_cache: AsyncTTLCache[list[tuple[ServiceAlert, list[tuple[int, int]]]]] = AsyncTTLCache(
            ttl_seconds=45.0
        )
        self._elevators_cache: AsyncTTLCache[list[ElevatorOutage]] = AsyncTTLCache(ttl_seconds=120.0)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    def clear_caches(self) -> None:
        self._feed_cache.clear()
        self._alerts_cache.clear()
        self._elevators_cache.clear()

    async def fetch_feed(self, feed_path: str) -> gtfs_realtime_pb2.FeedMessage | None:
        if not self.allow_remote:
            return None

        async def _load() -> gtfs_realtime_pb2.FeedMessage:
            resp = await self._http.get(f"{MTA_FEED_BASE}/{feed_path}")
            resp.raise_for_status()
            feed = gtfs_realtime_pb2.FeedMessage()
            feed.ParseFromString(resp.content)
            return feed

        try:
            return await self._feed_cache.get_or_load(feed_path, _load)
        except Exception as exc:
            logger.warning("Failed to fetch GTFS-RT feed %s: %s", feed_path, exc)
            return None

    async def fetch_feeds_for_lines(self, lines: set[str] | list[str]) -> list[gtfs_realtime_pb2.FeedMessage]:
        feed_paths = sorted(
            {
                fp
                for line in lines
                if (fp := LINE_TO_FEED.get(normalize_route_id(line)) or LINE_TO_FEED.get(base_route_id(line)))
            }
        )
        if not feed_paths:
            return []
        fetched = await asyncio.gather(*(self.fetch_feed(fp) for fp in feed_paths))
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
        arrivals: list[Arrival] = []
        seen: set[tuple[str, str, int]] = set()

        for feed in feeds:
            for entity in feed.entity:
                if not entity.HasField("trip_update"):
                    continue
                tu = entity.trip_update
                if not (tu.HasField("trip") and tu.trip.HasField("route_id")):
                    continue
                route_id = normalize_route_id(tu.trip.route_id)
                base_rid = base_route_id(route_id)
                if allowed_norm is not None and base_rid not in allowed_norm:
                    continue

                updates = list(tu.stop_time_update)
                if not updates:
                    continue

                last_parent, _ = split_stop_direction(updates[-1].stop_id)
                term_st = stations_by_gtfs.get(last_parent)
                terminal_name = term_st.name if term_st else ""
                trip_id = tu.trip.trip_id if tu.trip.HasField("trip_id") else ""

                for stu in updates:
                    if not stu.HasField("stop_id"):
                        continue
                    parent_id, direction = split_stop_direction(stu.stop_id)
                    if parent_id != station.gtfs_stop_id:
                        continue
                    if direction_filter and direction and direction != direction_filter:
                        continue

                    arr_ts: int | None = None
                    if stu.HasField("arrival") and stu.arrival.HasField("time") and stu.arrival.time > 0:
                        arr_ts = int(stu.arrival.time)
                    elif (
                        stu.HasField("departure")
                        and stu.departure.HasField("time")
                        and stu.departure.time > 0
                    ):
                        arr_ts = int(stu.departure.time)
                    if arr_ts is None:
                        continue

                    delta = arr_ts - now
                    if delta < -45 or delta > max_minutes * 60:
                        continue

                    key = (route_id, direction, arr_ts)
                    if key in seen:
                        continue
                    seen.add(key)

                    bg, fg = line_color_pair(route_id)
                    dir_label = (
                        station.north_label
                        if direction == "N"
                        else station.south_label
                        if direction == "S"
                        else "Train"
                    )
                    arrivals.append(
                        Arrival(
                            route_id=route_id,
                            base_route_id=base_rid,
                            minutes_away=max(0, int(round(delta / 60.0))),
                            arrival_time=format_clock_nyc(datetime.fromtimestamp(arr_ts, tz=NYC_TZ)),
                            arrival_timestamp=arr_ts,
                            direction=direction,
                            direction_label=dir_label,
                            destination=terminal_name or dir_label,
                            trip_id=trip_id,
                            stop_id=stu.stop_id,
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
        """Inspect live trips on `line_id` for exact direction ('N'/'S') and real travel time."""
        base_line = base_route_id(line_id)
        fp = LINE_TO_FEED.get(base_line)
        if not fp:
            return None, None
        feed = await self.fetch_feed(fp)
        if feed is None:
            return None, None

        detected_dir: str | None = None
        best_dur: int | None = None

        for entity in feed.entity:
            if not entity.HasField("trip_update"):
                continue
            tu = entity.trip_update
            rid = (
                normalize_route_id(tu.trip.route_id)
                if tu.HasField("trip") and tu.trip.HasField("route_id")
                else ""
            )
            if base_route_id(rid) != base_line:
                continue
            trip_id = tu.trip.trip_id if tu.trip.HasField("trip_id") else ""

            orig_idx = -1
            dest_idx = -1
            orig_ts: int | None = None
            dest_ts: int | None = None
            orig_dir = ""

            for idx, stu in enumerate(tu.stop_time_update):
                parent, direction = split_stop_direction(stu.stop_id)
                if parent == origin_gtfs_id and orig_idx == -1:
                    orig_idx = idx
                    orig_dir = direction
                    if stu.HasField("departure") and stu.departure.HasField("time"):
                        orig_ts = int(stu.departure.time)
                    elif stu.HasField("arrival") and stu.arrival.HasField("time"):
                        orig_ts = int(stu.arrival.time)
                elif parent == dest_gtfs_id and orig_idx != -1:
                    dest_idx = idx
                    if stu.HasField("arrival") and stu.arrival.HasField("time"):
                        dest_ts = int(stu.arrival.time)
                    elif stu.HasField("departure") and stu.departure.HasField("time"):
                        dest_ts = int(stu.departure.time)
                    break

            if orig_idx != -1 and dest_idx > orig_idx:
                if orig_dir and not detected_dir:
                    detected_dir = orig_dir
                if orig_ts and dest_ts and dest_ts > orig_ts:
                    dur_min = max(1, int(round((dest_ts - orig_ts) / 60.0)))
                    if 1 <= dur_min <= 120:
                        if preferred_trip_id and trip_id == preferred_trip_id:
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
            order_index = {line: idx for idx, line in enumerate(CANONICAL_LINE_ORDER)}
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
                sorted_lines = sorted(lines_set, key=lambda line: (order_index.get(line, 999), line))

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
                results.append(alert_obj.model_copy(update={"is_active": active_now}))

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
                lines = sorted({tok.strip().upper() for tok in re.split(r"[/,\s-]+", trainno) if tok.strip()})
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

    async def fetch_live_trains(self, stations_by_gtfs: dict[str, Station]) -> list[LiveTrain]:
        """Concurrently fetch all 8 GTFS-RT feeds and map vehicle stop_ids onto NYC stations."""
        if not self.allow_remote:
            return []

        feeds = await asyncio.gather(*(self.fetch_feed(fp) for fp in ALL_SUBWAY_FEEDS))
        trains: list[LiveTrain] = []
        seen_ids: set[str] = set()
        occupancy: dict[str, int] = {}

        for feed in feeds:
            if feed is None:
                continue
            for entity in feed.entity:
                if not entity.HasField("vehicle"):
                    continue
                veh = entity.vehicle
                if not veh.HasField("stop_id"):
                    continue
                parent_id, direction = split_stop_direction(veh.stop_id)
                st = stations_by_gtfs.get(parent_id)
                if st is None:
                    continue

                vid = entity.id or f"{parent_id}_{veh.trip.trip_id}"
                if vid in seen_ids:
                    continue
                seen_ids.add(vid)

                route_id = (
                    normalize_route_id(veh.trip.route_id)
                    if veh.HasField("trip") and veh.trip.HasField("route_id")
                    else "?"
                )
                base_rid = base_route_id(route_id) or "?"
                bg, fg = line_color_pair(route_id)

                slot = occupancy.get(parent_id, 0)
                occupancy[parent_id] = slot + 1
                lat_off = 0.00012 * (1 if direction == "N" else -1) + (slot % 3) * 0.00005
                lon_off = 0.00012 * (1 if slot % 2 == 0 else -1)

                status_txt = (
                    VEHICLE_STATUS_TEXT.get(int(veh.current_status), "In transit to")
                    if veh.HasField("current_status")
                    else "At station"
                )
                dir_label = st.north_label if direction == "N" else st.south_label

                trains.append(
                    LiveTrain(
                        id=vid,
                        route_id=route_id,
                        base_route_id=base_rid,
                        station_id=st.id,
                        station_name=st.name,
                        gtfs_stop_id=parent_id,
                        direction=direction,
                        direction_label=dir_label,
                        status=status_txt,
                        latitude=round(st.latitude + lat_off, 6),
                        longitude=round(st.longitude + lon_off, 6),
                        color=bg,
                        text_color=fg,
                        timestamp=int(veh.timestamp) if veh.HasField("timestamp") else None,
                    )
                )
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
