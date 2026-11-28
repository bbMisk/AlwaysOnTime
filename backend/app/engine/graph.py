"""In-memory directed NYC Subway transit graph and GTFS shape geometry slicer."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from app.domain.transit import Station, TrackEdge, TrackShape, TransferConnection
from app.engine.geo import (
    MANHATTAN_GRID_FACTOR,
    haversine_meters,
    slice_shape_between_points,
)


class TransitGraph:
    """Pure in-memory directed subway graph built from static transit records."""

    def __init__(
        self,
        stations: list[Station],
        track_edges: list[TrackEdge],
        transfers: list[TransferConnection],
        track_shapes: list[TrackShape] | None = None,
    ) -> None:
        self.stations: list[Station] = stations
        self.by_gtfs: dict[str, Station] = {s.gtfs_stop_id: s for s in stations}
        self.by_id: dict[int, Station] = {s.id: s for s in stations}

        self.rail_adj: dict[tuple[str, str], list[tuple[str, int]]] = defaultdict(list)
        self.lines_at_stop: dict[str, set[str]] = defaultdict(set)

        for edge in track_edges:
            if edge.from_stop_id in self.by_gtfs and edge.to_stop_id in self.by_gtfs:
                self.rail_adj[(edge.from_stop_id, edge.line_id)].append(
                    (edge.to_stop_id, edge.travel_seconds)
                )
                self.lines_at_stop[edge.from_stop_id].add(edge.line_id)
                self.lines_at_stop[edge.to_stop_id].add(edge.line_id)

        self.transfers: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for tr in transfers:
            if (
                tr.from_stop_id in self.by_gtfs
                and tr.to_stop_id in self.by_gtfs
                and tr.from_stop_id != tr.to_stop_id
            ):
                self.transfers[tr.from_stop_id].append((tr.to_stop_id, tr.min_transfer_time))

        self.track_shapes: list[TrackShape] = track_shapes or []
        self._shapes_by_line: dict[str, list[TrackShape]] = defaultdict(list)
        for shp in self.track_shapes:
            self._shapes_by_line[shp.line_id].append(shp)

    def nearby_stations(
        self,
        lat: float,
        lon: float,
        *,
        max_distance_m: float = 2400.0,
        limit: int = 10,
        accessible_only: bool = False,
        excluded_stops: set[str] | None = None,
    ) -> list[tuple[Station, float]]:
        """Return nearest routable stations with estimated urban walking distance in meters."""
        candidates: list[tuple[Station, float]] = []
        for st in self.stations:
            sid = st.gtfs_stop_id
            if sid not in self.lines_at_stop:
                continue
            if accessible_only and st.accessible < 1:
                continue
            if excluded_stops and sid in excluded_stops:
                continue
            straight = haversine_meters(lat, lon, st.latitude, st.longitude)
            if straight <= max_distance_m:
                candidates.append((st, straight * MANHATTAN_GRID_FACTOR))

        candidates.sort(key=lambda pair: pair[1])
        return candidates[:limit]

    def equivalent_lines_for_leg(self, from_stop_id: str, to_stop_id: str, max_hops: int = 28) -> set[str]:
        """Return all subway lines that directly connect `from_stop_id` to `to_stop_id`."""
        shared = self.lines_at_stop.get(from_stop_id, set()) & self.lines_at_stop.get(to_stop_id, set())
        valid: set[str] = set()
        for line in shared:
            visited = {from_stop_id}
            queue: deque[tuple[str, int]] = deque([(from_stop_id, 0)])
            while queue:
                cur, depth = queue.popleft()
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

    def leg_geometry(self, line_id: str, stop_ids: list[str]) -> list[list[float]]:
        """Build smooth real-world `[lon, lat]` polyline for a subway leg by slicing GTFS track shapes."""
        stations = [self.by_gtfs[sid] for sid in stop_ids if sid in self.by_gtfs]
        if len(stations) < 2:
            return [[round(s.longitude, 5), round(s.latitude, 5)] for s in stations]

        shapes = self._shapes_by_line.get(line_id, [])
        if not shapes:
            return [[round(s.longitude, 5), round(s.latitude, 5)] for s in stations]

        # Try slicing one continuous shape for the entire leg first (cleanest continuous curve)
        start_pt = (stations[0].longitude, stations[0].latitude)
        end_pt = (stations[-1].longitude, stations[-1].latitude)
        best_slice: list[list[float]] | None = None
        best_err = float("inf")
        for shp in shapes:
            result = slice_shape_between_points(shp.coordinates, start_pt, end_pt)
            if result is not None:
                sliced, err = result
                if best_slice is None or err < best_err:
                    best_slice = sliced
                    best_err = err
        if best_slice is not None:
            return best_slice

        # Fallback: stitch per-hop slices or straight segments between adjacent stops
        stitched: list[list[float]] = []
        for idx in range(len(stations) - 1):
            p1 = (stations[idx].longitude, stations[idx].latitude)
            p2 = (stations[idx + 1].longitude, stations[idx + 1].latitude)
            hop: list[list[float]] | None = None
            hop_err = float("inf")
            for shp in shapes:
                res = slice_shape_between_points(shp.coordinates, p1, p2)
                if res is not None and res[1] < hop_err:
                    hop, hop_err = res
            pts = hop or [[round(p1[0], 5), round(p1[1], 5)], [round(p2[0], 5), round(p2[1], 5)]]
            if stitched:
                stitched.extend(pts[1:])
            else:
                stitched.extend(pts)
        return stitched

    def network_shapes_geojson(self) -> dict[str, Any]:
        """Return all simplified NYC subway shapes as a MapLibre-ready GeoJSON FeatureCollection."""
        return {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "shape_id": shp.shape_id,
                        "line_id": shp.line_id,
                        "color": shp.color,
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": shp.coordinates,
                    },
                }
                for shp in self.track_shapes
            ],
        }
