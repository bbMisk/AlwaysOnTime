"""Station directory, detailed station profile, and exact live departure boards."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from app.domain.realtime import StationBoard
from app.domain.transit import Station
from app.engine.graph import TransitGraph
from app.engine.matcher import match_outages_for_station
from app.engine.scoring import NYC_TZ, format_clock_nyc
from app.infrastructure.database import TransitRepository
from app.infrastructure.mta_realtime import MTARealtimeClient


class StationService:
    def __init__(self, repo: TransitRepository, graph: TransitGraph, mta: MTARealtimeClient) -> None:
        self._repo = repo
        self._graph = graph
        self._mta = mta

    def list_stations(
        self, *, line: str | None = None, accessible_only: bool = False, query: str | None = None
    ) -> list[Station]:
        q = (query or "").strip().lower()
        line_norm = (line or "").strip().upper()
        out: list[Station] = []
        for st in self._graph.stations:
            if line_norm and line_norm not in st.lines:
                continue
            if accessible_only and st.accessible < 1:
                continue
            if q and q not in st.name.lower() and q not in st.borough.lower():
                continue
            out.append(st)
        return out

    async def get_station_detail(self, station_id: int) -> dict[str, Any] | None:
        station = self._graph.by_id.get(station_id)
        if station is None:
            return None

        entrances = self._repo.list_entrances(station_id)
        siblings = self._repo.get_complex_siblings(station.complex_id, exclude_station_id=station_id)
        arrivals_task = self.get_departure_board(station_id)
        alerts_task = self._mta.fetch_alerts(include_upcoming=False)
        outages_task = self._mta.fetch_elevator_outages(include_upcoming=False)
        board, all_alerts, all_outages = await asyncio.gather(arrivals_task, alerts_task, outages_task)

        line_set = set(station.lines)
        station_alerts = [a for a in all_alerts if line_set & set(a.lines)][:8]
        station_outages = match_outages_for_station(station.name, station.lines, all_outages)

        return {
            "station": station,
            "entrances": entrances,
            "siblings": siblings,
            "board": board,
            "alerts": station_alerts,
            "elevator_outages": station_outages,
        }

    async def get_departure_board(self, station_id: int) -> StationBoard | None:
        station = self._graph.by_id.get(station_id)
        if station is None:
            return None
        arrivals = await self._mta.fetch_station_arrivals(station, self._graph.by_gtfs, limit=30)
        return StationBoard(
            station_id=station.id,
            gtfs_stop_id=station.gtfs_stop_id,
            station_name=station.name,
            north_label=station.north_label,
            south_label=station.south_label,
            northbound=[a for a in arrivals if a.direction == "N"][:10],
            southbound=[a for a in arrivals if a.direction == "S"][:10],
            other=[a for a in arrivals if a.direction not in ("N", "S")][:10],
            updated_at=format_clock_nyc(datetime.now(tz=NYC_TZ)),
        )
