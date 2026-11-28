"""Async NYC geocoding, reverse geocoding, autocomplete, and GeoJSON walking route client."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.domain.routing import GeoPoint, LocationSuggestion
from app.domain.transit import Station
from app.engine.geo import (
    MANHATTAN_GRID_FACTOR,
    NYC_BBOX,
    WALKING_SPEED_MPS,
    haversine_meters,
    is_in_nyc,
    shorten_nyc_address,
)
from app.engine.matcher import search_local_places
from app.infrastructure.cache import AsyncTTLCache

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WalkingRouteResult:
    distance_m: float
    duration_min: int
    geometry: list[list[float]]  # GeoJSON [[lon, lat], ...]
    source: str


def heuristic_walk(start_lat: float, start_lon: float, end_lat: float, end_lon: float) -> WalkingRouteResult:
    straight = haversine_meters(start_lat, start_lon, end_lat, end_lon)
    dist = round(straight * MANHATTAN_GRID_FACTOR, 1)
    dur = max(1, int(round((dist / WALKING_SPEED_MPS) / 60.0))) if dist > 25 else 0
    return WalkingRouteResult(
        distance_m=dist,
        duration_min=dur,
        geometry=[[round(start_lon, 5), round(start_lat, 5)], [round(end_lon, 5), round(end_lat, 5)]],
        source="estimated",
    )


class GeocodingClient:
    """Async geocoder and pedestrian router with TTL caching and graceful offline fallback."""

    def __init__(
        self,
        *,
        allow_remote: bool = True,
        ors_api_key: str = "",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.allow_remote = allow_remote
        self._ors_key = ors_api_key.strip()
        self._owns_client = http_client is None
        self._http = http_client or httpx.AsyncClient(
            headers={"User-Agent": "AlwaysOnTime/3.0 (NYC Subway Reliability Planner)"},
            timeout=4.0,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            follow_redirects=True,
        )
        self._search_cache: AsyncTTLCache[list[LocationSuggestion]] = AsyncTTLCache(ttl_seconds=300.0)
        self._geocode_cache: AsyncTTLCache[GeoPoint] = AsyncTTLCache(ttl_seconds=3600.0)
        self._reverse_cache: AsyncTTLCache[str] = AsyncTTLCache(ttl_seconds=3600.0)
        self._walk_cache: AsyncTTLCache[WalkingRouteResult] = AsyncTTLCache(ttl_seconds=3600.0)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def search(self, query: str, stations: list[Station], limit: int = 10) -> list[LocationSuggestion]:
        q = query.strip()
        if len(q) < 2:
            return []

        results = search_local_places(q, stations, limit=6)
        if not self.allow_remote:
            return results[:limit]

        async def _load_remote() -> list[LocationSuggestion]:
            resp = await self._http.get(
                "https://photon.komoot.io/api/",
                params={
                    "q": q,
                    "limit": 6,
                    "bbox": f"{NYC_BBOX[0]},{NYC_BBOX[1]},{NYC_BBOX[2]},{NYC_BBOX[3]}",
                    "lang": "en",
                },
                timeout=2.0,
            )
            if resp.status_code != 200:
                return []
            remote_items: list[LocationSuggestion] = []
            for feat in resp.json().get("features", []):
                props = feat.get("properties") or {}
                coords = (feat.get("geometry") or {}).get("coordinates") or []
                if len(coords) < 2:
                    continue
                lon, lat = float(coords[0]), float(coords[1])
                if not is_in_nyc(lat, lon):
                    continue

                name = str(props.get("name") or "").strip()
                housenumber = str(props.get("housenumber") or "").strip()
                street = str(props.get("street") or "").strip()
                district = str(
                    props.get("district") or props.get("city") or props.get("town") or ""
                ).strip()

                addr_parts: list[str] = []
                if housenumber and street:
                    addr_parts.append(f"{housenumber} {street}")
                elif street:
                    addr_parts.append(street)
                if district and district.lower() != name.lower():
                    addr_parts.append(district)

                if not name and addr_parts:
                    name = addr_parts[0]
                    addr_parts = addr_parts[1:]
                if not name:
                    continue

                subtitle = ", ".join(addr_parts) or "New York, NY"
                display = f"{name}, {subtitle}" if addr_parts else name
                remote_items.append(
                    LocationSuggestion(
                        display_name=display,
                        name=name,
                        subtitle=subtitle,
                        latitude=lat,
                        longitude=lon,
                        kind="address",
                    )
                )
            return remote_items

        try:
            remote = await self._search_cache.get_or_load(q.lower(), _load_remote)
            existing = {r.name.lower() for r in results}
            for item in remote:
                if item.name.lower() not in existing:
                    existing.add(item.name.lower())
                    results.append(item)
        except Exception as exc:
            logger.debug("Photon autocomplete unavailable: %s", exc)

        return results[:limit]

    async def reverse_geocode(self, lat: float, lon: float) -> str:
        fallback = f"{lat:.4f}, {lon:.4f}"
        if not self.allow_remote:
            return fallback

        key = f"{round(lat, 4)},{round(lon, 4)}"

        async def _load() -> str:
            resp = await self._http.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"lat": lat, "lon": lon, "format": "json", "addressdetails": 1},
                timeout=5.0,
            )
            resp.raise_for_status()
            return shorten_nyc_address(resp.json().get("display_name")) or fallback

        try:
            return await self._reverse_cache.get_or_load(key, _load)
        except Exception:
            return fallback

    async def geocode(self, query: str, stations: list[Station]) -> GeoPoint | None:
        q = query.strip()
        if not q:
            return None

        # Direct "lat,lon" input
        if q.count(",") == 1:
            p0, p1 = q.split(",")
            try:
                lat, lon = float(p0.strip()), float(p1.strip())
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    label = await self.reverse_geocode(lat, lon)
                    return GeoPoint(latitude=lat, longitude=lon, display_name=label)
            except ValueError:
                pass

        local_hits = search_local_places(q, stations, limit=3)
        q_low = q.lower()
        if local_hits and (
            local_hits[0].name.lower() == q_low or local_hits[0].display_name.lower() == q_low
        ):
            top = local_hits[0]
            return GeoPoint(latitude=top.latitude, longitude=top.longitude, display_name=top.display_name)

        if self.allow_remote:

            async def _load() -> GeoPoint:
                resp = await self._http.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={
                        "q": q,
                        "format": "json",
                        "limit": 1,
                        "addressdetails": 1,
                        "bounded": 1,
                        "viewbox": f"{NYC_BBOX[0]},{NYC_BBOX[1]},{NYC_BBOX[2]},{NYC_BBOX[3]}",
                        "countrycodes": "us",
                    },
                    timeout=6.0,
                )
                resp.raise_for_status()
                items = resp.json()
                if not items:
                    raise LookupError("No geocode results")
                return GeoPoint(
                    latitude=float(items[0]["lat"]),
                    longitude=float(items[0]["lon"]),
                    display_name=shorten_nyc_address(items[0].get("display_name")) or q,
                )

            try:
                return await self._geocode_cache.get_or_load(q_low, _load)
            except Exception:
                pass

        if local_hits:
            top = local_hits[0]
            return GeoPoint(latitude=top.latitude, longitude=top.longitude, display_name=top.display_name)
        return None

    async def walking_route(
        self, start_lat: float, start_lon: float, end_lat: float, end_lon: float
    ) -> WalkingRouteResult:
        straight = haversine_meters(start_lat, start_lon, end_lat, end_lon)
        if straight < 25.0:
            return WalkingRouteResult(
                distance_m=round(straight, 1),
                duration_min=0,
                geometry=[[round(start_lon, 5), round(start_lat, 5)], [round(end_lon, 5), round(end_lat, 5)]],
                source="direct",
            )
        if not self.allow_remote:
            return heuristic_walk(start_lat, start_lon, end_lat, end_lon)

        key = f"{round(start_lat, 4)},{round(start_lon, 4)}-{round(end_lat, 4)},{round(end_lon, 4)}"

        async def _load() -> WalkingRouteResult:
            if self._ors_key:
                try:
                    resp = await self._http.get(
                        "https://api.openrouteservice.org/v2/directions/foot-walking",
                        headers={"Authorization": self._ors_key},
                        params={"start": f"{start_lon},{start_lat}", "end": f"{end_lon},{end_lat}"},
                        timeout=3.5,
                    )
                    if resp.status_code == 200:
                        feats = resp.json().get("features") or []
                        if feats:
                            seg = (feats[0].get("properties", {}).get("segments") or [{}])[0]
                            dist = float(seg.get("distance", 0))
                            dur = max(1, int(round(float(seg.get("duration", 0)) / 60.0)))
                            coords = [
                                [round(float(c[0]), 5), round(float(c[1]), 5)]
                                for c in feats[0]["geometry"]["coordinates"]
                            ]
                            if not (straight < 900 and dist > max(straight * 2.2, 250)):
                                return WalkingRouteResult(dist, dur, coords, "ors")
                except Exception:
                    pass

            try:
                url = f"https://router.project-osrm.org/route/v1/foot/{start_lon},{start_lat};{end_lon},{end_lat}"
                resp = await self._http.get(
                    url, params={"overview": "full", "geometries": "geojson"}, timeout=1.8
                )
                if resp.status_code == 200:
                    routes = resp.json().get("routes") or []
                    if routes:
                        dist = float(routes[0]["distance"])
                        dur = max(1, int(round((dist / WALKING_SPEED_MPS) / 60.0)))
                        coords = [
                            [round(float(c[0]), 5), round(float(c[1]), 5)]
                            for c in routes[0]["geometry"]["coordinates"]
                        ]
                        if not (straight < 900 and dist > max(straight * 2.2, 250)):
                            return WalkingRouteResult(dist, dur, coords, "osrm")
            except Exception:
                pass

            return heuristic_walk(start_lat, start_lon, end_lat, end_lon)

        return await self._walk_cache.get_or_load(key, _load)
