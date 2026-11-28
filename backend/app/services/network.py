"""Network-wide live status, alerts, accessibility, live trains, and GeoJSON track shapes service."""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from app.domain.realtime import (
    AccessibilitySummary,
    LiveTrain,
    NetworkStatusSummary,
    ServiceAlert,
)
from app.engine.graph import TransitGraph
from app.infrastructure.mta_realtime import MTARealtimeClient

_LIVE_TRAINS_ADAPTER: TypeAdapter[list[LiveTrain]] = TypeAdapter(list[LiveTrain])


class NetworkService:
    def __init__(self, graph: TransitGraph, mta: MTARealtimeClient) -> None:
        self._graph = graph
        self._mta = mta

    async def get_status(self) -> NetworkStatusSummary:
        return await self._mta.build_network_status(stations_by_gtfs=self._graph.by_gtfs)

    async def get_alerts(
        self, *, line: str | None = None, include_upcoming: bool = False, limit: int = 40
    ) -> list[ServiceAlert]:
        alerts = await self._mta.fetch_alerts(include_upcoming=include_upcoming)
        if line:
            norm = line.strip().upper()
            alerts = [a for a in alerts if norm in a.lines]
        return alerts[:limit]

    async def get_live_trains_json(self, *, line: str | None = None) -> bytes:
        trains, cached_bytes = await self._mta.fetch_live_trains_bundle(self._graph.by_gtfs)
        if not line:
            return cached_bytes
        norm = line.strip().upper()
        filtered = [t for t in trains if t.base_route_id == norm or t.route_id == norm]
        return _LIVE_TRAINS_ADAPTER.dump_json(filtered)

    async def get_live_trains(self, *, line: str | None = None) -> list[LiveTrain]:
        trains = await self._mta.fetch_live_trains(self._graph.by_gtfs)
        if line:
            norm = line.strip().upper()
            trains = [t for t in trains if t.base_route_id == norm or t.route_id == norm]
        return trains

    async def get_accessibility(self) -> AccessibilitySummary:
        full = self._graph.fully_accessible_count
        partial = self._graph.partially_accessible_count
        outages = await self._mta.fetch_elevator_outages(include_upcoming=False)
        elev = [o for o in outages if o.is_elevator]
        esc = [o for o in outages if not o.is_elevator]
        return AccessibilitySummary(
            total_stations=len(self._graph.stations),
            accessible_stations=full + partial,
            fully_accessible=full,
            partially_accessible=partial,
            active_elevator_outages=len(elev),
            active_escalator_outages=len(esc),
            outages=elev[:30],
        )

    def get_track_shapes_geojson(self) -> dict[str, Any]:
        return self._graph.network_shapes_geojson()
