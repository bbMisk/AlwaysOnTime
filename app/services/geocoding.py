"""NYC location search, geocoding, reverse geocoding, and walking directions."""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any

import requests

from app.models import Station, haversine_meters

logger = logging.getLogger(__name__)

# NYC metro bounding box: lon_min, lat_min, lon_max, lat_max
NYC_BBOX = (-74.30, 40.47, -73.68, 40.95)
WALKING_SPEED_MPS = 1.32  # ~4.75 km/h urban NYC walking pace
MANHATTAN_GRID_FACTOR = 1.28

_cache_lock = threading.Lock()
_geocode_cache: dict[str, tuple[Any, float]] = {}
_reverse_cache: dict[str, tuple[str | None, float]] = {}
_walk_cache: dict[str, tuple[dict[str, Any], float]] = {}

_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": "AlwaysOnTime/2.0 (NYC Transit Reliability Planner)"})

# Well-known NYC landmarks for instant zero-latency local matches
NYC_LANDMARKS: list[dict[str, Any]] = [
    {"name": "NYU Stern School of Business", "address": "44 W 4th St, Manhattan", "latitude": 40.7290, "longitude": -73.9965},
    {"name": "Washington Square Park", "address": "Manhattan, NY", "latitude": 40.7308, "longitude": -73.9973},
    {"name": "Times Square", "address": "Midtown Manhattan, NY", "latitude": 40.7580, "longitude": -73.9855},
    {"name": "Central Park", "address": "Manhattan, NY", "latitude": 40.7812, "longitude": -73.9665},
    {"name": "Empire State Building", "address": "350 5th Ave, Manhattan", "latitude": 40.7484, "longitude": -73.9857},
    {"name": "Grand Central Terminal", "address": "89 E 42nd St, Manhattan", "latitude": 40.7527, "longitude": -73.9772},
    {"name": "Penn Station", "address": "Midtown West, Manhattan", "latitude": 40.7506, "longitude": -73.9935},
    {"name": "World Trade Center / Oculus", "address": "Lower Manhattan, NY", "latitude": 40.7115, "longitude": -74.0113},
    {"name": "Brooklyn Bridge", "address": "New York, NY", "latitude": 40.7061, "longitude": -73.9969},
    {"name": "DUMBO", "address": "Brooklyn, NY", "latitude": 40.7033, "longitude": -73.9881},
    {"name": "Williamsburg", "address": "Brooklyn, NY", "latitude": 40.7145, "longitude": -73.9570},
    {"name": "Barclays Center", "address": "620 Atlantic Ave, Brooklyn", "latitude": 40.6826, "longitude": -73.9754},
    {"name": "Columbia University", "address": "116th St & Broadway, Manhattan", "latitude": 40.8075, "longitude": -73.9626},
    {"name": "NYU Tandon School of Engineering", "address": "6 MetroTech Ctr, Brooklyn", "latitude": 40.6942, "longitude": -73.9866},
    {"name": "SoHo", "address": "Lower Manhattan, NY", "latitude": 40.7233, "longitude": -74.0030},
    {"name": "Hudson Yards", "address": "West Side, Manhattan", "latitude": 40.7538, "longitude": -74.0022},
    {"name": "Yankee Stadium", "address": "1 E 161 St, Bronx", "latitude": 40.8296, "longitude": -73.9262},
    {"name": "Citi Field", "address": "41 Seaver Way, Queens", "latitude": 40.7571, "longitude": -73.8458},
    {"name": "JFK Airport (AirTrain / Jamaica)", "address": "Queens, NY", "latitude": 40.7005, "longitude": -73.8080},
    {"name": "Metropolitan Museum of Art", "address": "1000 5th Ave, Manhattan", "latitude": 40.7794, "longitude": -73.9632},
    {"name": "Wall Street", "address": "Financial District, Manhattan", "latitude": 40.7074, "longitude": -74.0113},
    {"name": "Chinatown", "address": "Manhattan, NY", "latitude": 40.7158, "longitude": -73.9970},
    {"name": "Bryant Park", "address": "Midtown Manhattan, NY", "latitude": 40.7536, "longitude": -73.9832},
]


def shorten_address(address: str | None) -> str:
    """Clean verbose OSM display names into concise NYC addresses."""
    if not address:
        return ""
    skip_phrases = (
        "county",
        "united states",
        "usa",
        "new york state",
        "city of new york",
        "village",
    )
    parts = [p.strip() for p in address.split(",") if p.strip()]
    cleaned: list[str] = []
    for part in parts:
        lower = part.lower()
        if any(s in lower for s in skip_phrases):
            continue
        if re.fullmatch(r"\d{5}(-\d{4})?", part):
            continue
        if lower == "new york":
            continue
        if part not in cleaned:
            cleaned.append(part)
    return ", ".join(cleaned[:4]) if cleaned else address


def _score_text_match(query_lower: str, query_words: list[str], candidate: str) -> int:
    cand = candidate.lower()
    if cand == query_lower:
        return 1000
    if cand.startswith(query_lower):
        return 900
    cand_words = re.split(r"[\s\-/]+", cand)
    if any(w.startswith(query_lower) for w in cand_words):
        return 800
    if query_lower in cand:
        return 700
    if query_words and all(any(qw in cw for cw in cand_words) for qw in query_words):
        return 620
    return 0


def search_local_stations_and_landmarks(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Search local NYC subway stations and landmarks with relevance scoring."""
    q = (query or "").strip()
    if len(q) < 2:
        return []
    q_lower = q.lower()
    q_words = [w for w in re.split(r"[\s\-/]+", q_lower) if w]

    scored: list[tuple[int, dict[str, Any]]] = []

    # 1. Local subway stations (grouped by complex or individual station)
    stations = Station.get_all()
    seen_complex_names: set[tuple[str, str]] = set()

    for st in stations:
        name = st["name"]
        lines_str = st.get("lines") or ""
        borough = st.get("borough") or ""
        score = _score_text_match(q_lower, q_words, name)

        # Also check "name + lines" or "L train" / "A line" queries
        if score == 0 and lines_str:
            line_tokens = [line.strip().lower() for line in lines_str.split(",") if line.strip()]
            q_line = re.sub(r"\b(train|line|subway)\b", "", q_lower).strip()
            if q_line and q_line in line_tokens:
                score = 520
        if score == 0 and borough and q_lower in f"{name} {borough}".lower():
            score = 480

        if score > 0:
            # Prefer shorter names and hub stations with more lines
            line_count = len([line for line in lines_str.split(",") if line.strip()])
            score += max(0, 120 - len(name)) + line_count * 8

            dedup_key = (st.get("complex_id") or st["gtfs_stop_id"], name.lower())
            if dedup_key in seen_complex_names:
                continue
            seen_complex_names.add(dedup_key)

            subtitle_parts = ["Subway Station"]
            if borough:
                subtitle_parts.append(borough)
            if lines_str:
                subtitle_parts.append(f"Lines: {lines_str.replace(',', ' ')}")

            scored.append((
                score,
                {
                    "display_name": f"{name} ({lines_str.replace(',', '/')})" if lines_str else name,
                    "name": name,
                    "address": " • ".join(subtitle_parts),
                    "latitude": st["latitude"],
                    "longitude": st["longitude"],
                    "type": "station",
                    "station_id": st["id"],
                    "lines": [line.strip() for line in lines_str.split(",") if line.strip()],
                    "accessible": bool(st.get("accessible", 0)),
                },
            ))

    # 2. Iconic NYC landmarks
    for lm in NYC_LANDMARKS:
        score = _score_text_match(q_lower, q_words, lm["name"])
        if score == 0:
            score = _score_text_match(q_lower, q_words, f"{lm['name']} {lm['address']}")
        if score > 0:
            scored.append((
                score + 40,
                {
                    "display_name": f"{lm['name']}, {lm['address']}",
                    "name": lm["name"],
                    "address": lm["address"],
                    "latitude": lm["latitude"],
                    "longitude": lm["longitude"],
                    "type": "landmark",
                },
            ))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:limit]]


def search_locations(query: str, include_remote: bool = True, limit: int = 10) -> list[dict[str, Any]]:
    """Autocomplete NYC stations, landmarks, and street addresses."""
    q = (query or "").strip()
    if len(q) < 2:
        return []

    results = search_local_stations_and_landmarks(q, limit=6)

    if include_remote:
        try:
            url = "https://photon.komoot.io/api/"
            params = {
                "q": q,
                "limit": 6,
                "bbox": f"{NYC_BBOX[0]},{NYC_BBOX[1]},{NYC_BBOX[2]},{NYC_BBOX[3]}",
                "lang": "en",
            }
            resp = _SESSION.get(url, params=params, timeout=3)
            if resp.status_code == 200:
                existing_names = {r["name"].lower() for r in results}
                for feat in resp.json().get("features", []):
                    props = feat.get("properties") or {}
                    coords = (feat.get("geometry") or {}).get("coordinates") or []
                    if len(coords) < 2:
                        continue
                    lon, lat = float(coords[0]), float(coords[1])
                    if not (NYC_BBOX[1] <= lat <= NYC_BBOX[3] and NYC_BBOX[0] <= lon <= NYC_BBOX[2]):
                        continue

                    name = (props.get("name") or "").strip()
                    housenumber = (props.get("housenumber") or "").strip()
                    street = (props.get("street") or "").strip()
                    district = (props.get("district") or props.get("city") or props.get("town") or "").strip()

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
                    if name.lower() in existing_names:
                        continue

                    existing_names.add(name.lower())
                    address_str = ", ".join(addr_parts)
                    display = f"{name}, {address_str}" if address_str else name
                    results.append({
                        "display_name": display,
                        "name": name,
                        "address": address_str or "New York, NY",
                        "latitude": lat,
                        "longitude": lon,
                        "type": "address",
                    })
        except Exception as exc:
            logger.debug("Photon autocomplete unavailable: %s", exc)

    return results[:limit]


def geocode_address(query: str) -> dict[str, Any] | None:
    """Resolve an address, landmark, or station name into NYC coordinates."""
    q = (query or "").strip()
    if not q:
        return None

    # First check direct "lat,lon" input
    if q.count(",") == 1:
        parts = q.split(",")
        try:
            lat, lon = float(parts[0].strip()), float(parts[1].strip())
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                label = reverse_geocode(lat, lon) or f"Pinned Location ({lat:.4f}, {lon:.4f})"
                return {"latitude": lat, "longitude": lon, "display_name": label}
        except ValueError:
            pass

    cache_key = q.lower()
    now = time.time()
    with _cache_lock:
        cached = _geocode_cache.get(cache_key)
        if cached and now - cached[1] < 3600:
            return cached[0]

    # Check strong local match first (exact landmark or station name)
    local_hits = search_local_stations_and_landmarks(q, limit=3)
    if local_hits:
        top = local_hits[0]
        if top["name"].lower() == cache_key or top["display_name"].lower() == cache_key:
            result = {
                "latitude": top["latitude"],
                "longitude": top["longitude"],
                "display_name": top["display_name"],
            }
            with _cache_lock:
                _geocode_cache[cache_key] = (result, now)
            return result

    # Try Nominatim bounded to NYC
    try:
        resp = _SESSION.get(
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
            timeout=8,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data:
                result = {
                    "latitude": float(data[0]["lat"]),
                    "longitude": float(data[0]["lon"]),
                    "display_name": shorten_address(data[0].get("display_name", q)),
                }
                with _cache_lock:
                    _geocode_cache[cache_key] = (result, now)
                return result
    except Exception as exc:
        logger.warning("Nominatim geocoding failed for '%s': %s", q, exc)

    # Fallback to Photon or best local station/landmark match
    if local_hits:
        top = local_hits[0]
        return {
            "latitude": top["latitude"],
            "longitude": top["longitude"],
            "display_name": top["display_name"],
        }

    return None


def reverse_geocode(lat: float, lon: float) -> str | None:
    """Reverse geocode coordinates to a concise NYC address via Nominatim (cached)."""
    key = f"{round(lat, 4)},{round(lon, 4)}"
    now = time.time()
    with _cache_lock:
        cached = _reverse_cache.get(key)
        if cached and now - cached[1] < 3600:
            return cached[0]

    try:
        resp = _SESSION.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "json", "addressdetails": 1},
            timeout=6,
        )
        if resp.status_code == 200:
            display = shorten_address(resp.json().get("display_name", ""))
            with _cache_lock:
                _reverse_cache[key] = (display or None, now)
            return display or None
    except Exception as exc:
        logger.debug("Reverse geocode failed for %s: %s", key, exc)
    return None


def _heuristic_walk(start_lat: float, start_lon: float, end_lat: float, end_lon: float) -> dict[str, Any]:
    straight = haversine_meters(start_lat, start_lon, end_lat, end_lon)
    dist = round(straight * MANHATTAN_GRID_FACTOR, 1)
    duration_min = max(1, int(round((dist / WALKING_SPEED_MPS) / 60))) if dist > 20 else 0
    return {
        "distance": dist,
        "duration": duration_min,
        "route": [[start_lat, start_lon], [end_lat, end_lon]],
        "source": "estimated",
    }


def get_walking_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    allow_remote: bool = True,
) -> dict[str, Any]:
    """Get walking distance (meters), duration (minutes), and polyline coordinates."""
    straight = haversine_meters(start_lat, start_lon, end_lat, end_lon)
    if straight < 25:
        return {
            "distance": round(straight, 1),
            "duration": 0,
            "route": [[start_lat, start_lon], [end_lat, end_lon]],
            "source": "direct",
        }

    key = f"{round(start_lat, 4)},{round(start_lon, 4)}-{round(end_lat, 4)},{round(end_lon, 4)}"
    now = time.time()
    with _cache_lock:
        cached = _walk_cache.get(key)
        if cached and now - cached[1] < 3600:
            return cached[0]

    result: dict[str, Any] | None = None
    ors_key = os.getenv("ORS_API_KEY", "").strip()

    if allow_remote and ors_key:
        try:
            resp = _SESSION.get(
                "https://api.openrouteservice.org/v2/directions/foot-walking",
                headers={"Authorization": ors_key},
                params={"start": f"{start_lon},{start_lat}", "end": f"{end_lon},{end_lat}"},
                timeout=4,
            )
            if resp.status_code == 200:
                feats = resp.json().get("features") or []
                if feats:
                    feat = feats[0]
                    seg = (feat.get("properties", {}).get("segments") or [{}])[0]
                    dist = float(seg.get("distance", 0))
                    dur = max(1, int(round(float(seg.get("duration", 0)) / 60)))
                    coords = [[c[1], c[0]] for c in feat["geometry"]["coordinates"]]
                    result = {"distance": round(dist, 1), "duration": dur, "route": coords, "source": "ors"}
        except Exception as exc:
            logger.debug("ORS walking route error: %s", exc)

    if allow_remote and result is None:
        try:
            url = f"https://router.project-osrm.org/route/v1/foot/{start_lon},{start_lat};{end_lon},{end_lat}"
            resp = _SESSION.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=3)
            if resp.status_code == 200:
                routes = resp.json().get("routes") or []
                if routes:
                    r0 = routes[0]
                    dist = float(r0["distance"])
                    dur = max(1, int(round((dist / WALKING_SPEED_MPS) / 60)))
                    coords = [[c[1], c[0]] for c in r0["geometry"]["coordinates"]]
                    result = {"distance": round(dist, 1), "duration": dur, "route": coords, "source": "osrm"}
        except Exception as exc:
            logger.debug("OSRM walking route error: %s", exc)

    # Sanity check against bad bridge/tunnel snapping detours on short walks
    if result is None or (straight < 900 and result["distance"] > max(straight * 2.2, 250)):
        result = _heuristic_walk(start_lat, start_lon, end_lat, end_lon)

    with _cache_lock:
        _walk_cache[key] = (result, now)
    return result
