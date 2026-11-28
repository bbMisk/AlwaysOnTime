"""Pure geometric helpers: haversine, NYC bounds, Douglas-Peucker polyline simplification, address cleaning."""

from __future__ import annotations

import math
import re

# NYC 5-borough bounding box: (min_lon, min_lat, max_lon, max_lat)
NYC_BBOX: tuple[float, float, float, float] = (-74.30, 40.47, -73.68, 40.95)
WALKING_SPEED_MPS: float = 1.32
MANHATTAN_GRID_FACTOR: float = 1.28


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 coordinates."""
    earth_radius = 6_371_000.0
    lat1_r = math.radians(lat1)
    lat2_r = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlon / 2) ** 2
    return earth_radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def is_in_nyc(lat: float, lon: float) -> bool:
    return NYC_BBOX[1] <= lat <= NYC_BBOX[3] and NYC_BBOX[0] <= lon <= NYC_BBOX[2]


def _perp_distance(pt: tuple[float, float], start: tuple[float, float], end: tuple[float, float]) -> float:
    x0, y0 = pt
    x1, y1 = start
    x2, y2 = end
    dx, dy = x2 - x1, y2 - y1
    if dx == 0.0 and dy == 0.0:
        return math.hypot(x0 - x1, y0 - y1)
    t = max(0.0, min(1.0, ((x0 - x1) * dx + (y0 - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x0 - (x1 + t * dx), y0 - (y1 + t * dy))


def simplify_polyline(points: list[tuple[float, float]], epsilon: float = 0.00018) -> list[list[float]]:
    """Ramer-Douglas-Peucker simplification for compact, crisp GeoJSON `[lon, lat]` track curves."""
    if len(points) <= 2:
        return [[round(p[0], 5), round(p[1], 5)] for p in points]

    # Iterative stack implementation avoids recursion depth issues on long shapes
    keep = [False] * len(points)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(points) - 1)]

    while stack:
        start_idx, end_idx = stack.pop()
        max_dist = -1.0
        split_idx = -1
        for i in range(start_idx + 1, end_idx):
            d = _perp_distance(points[i], points[start_idx], points[end_idx])
            if d > max_dist:
                max_dist = d
                split_idx = i
        if max_dist > epsilon and split_idx != -1:
            keep[split_idx] = True
            stack.append((start_idx, split_idx))
            stack.append((split_idx, end_idx))

    return [[round(pt[0], 5), round(pt[1], 5)] for pt, kept in zip(points, keep, strict=True) if kept]


def _project_onto_polyline(
    shape_coords: list[list[float]],
    target: tuple[float, float],
) -> tuple[float, float]:
    """Project `target` (lon, lat) onto the nearest polyline segment.

    Returns `(arc_pos, dist_sq)` where `arc_pos = seg_idx + t` (`t` in `[0, 1]`)
    monotonically indexes along the polyline.
    """
    tx, ty = target
    best_pos = 0.0
    best_d = float("inf")
    for idx in range(len(shape_coords) - 1):
        x1, y1 = shape_coords[idx][0], shape_coords[idx][1]
        x2, y2 = shape_coords[idx + 1][0], shape_coords[idx + 1][1]
        dx, dy = x2 - x1, y2 - y1
        seg_len_sq = dx * dx + dy * dy
        if seg_len_sq <= 1e-18:
            t = 0.0
            px, py = x1, y1
        else:
            t = max(0.0, min(1.0, ((tx - x1) * dx + (ty - y1) * dy) / seg_len_sq))
            px, py = x1 + t * dx, y1 + t * dy
        d = (tx - px) ** 2 + (ty - py) ** 2
        if d < best_d:
            best_d = d
            best_pos = idx + t
    return best_pos, best_d


def slice_shape_between_points(
    shape_coords: list[list[float]],
    start_lon_lat: tuple[float, float],
    end_lon_lat: tuple[float, float],
) -> tuple[list[list[float]], float] | None:
    """Slice a track shape `[lon, lat]` polyline between projections of two stations.

    Returns `(coordinates, endpoint_error_sq)` or `None` if either station lies too far
    from the track shape.
    """
    if len(shape_coords) < 2:
        return None

    pos1, d1 = _project_onto_polyline(shape_coords, start_lon_lat)
    pos2, d2 = _project_onto_polyline(shape_coords, end_lon_lat)
    # Require both endpoints to lie within ~380m (~0.004 deg squared ~1.6e-5) of the track
    if d1 > 1.8e-5 or d2 > 1.8e-5 or abs(pos1 - pos2) < 1e-5:
        return None

    if pos1 < pos2:
        first_v = int(math.floor(pos1)) + 1
        last_v = int(math.ceil(pos2)) - 1
        middle = shape_coords[first_v : last_v + 1] if first_v <= last_v else []
    else:
        first_v = int(math.floor(pos2)) + 1
        last_v = int(math.ceil(pos1)) - 1
        middle = list(reversed(shape_coords[first_v : last_v + 1])) if first_v <= last_v else []

    coords: list[list[float]] = [
        [round(start_lon_lat[0], 5), round(start_lon_lat[1], 5)],
        *middle,
        [round(end_lon_lat[0], 5), round(end_lon_lat[1], 5)],
    ]
    return coords, d1 + d2


def shorten_nyc_address(address: str | None) -> str:
    """Clean verbose OSM/Nominatim labels into concise NYC addresses."""
    if not address:
        return ""
    skip_phrases = ("county", "united states", "usa", "new york state", "city of new york", "village")
    cleaned: list[str] = []
    for raw in address.split(","):
        part = raw.strip()
        if not part:
            continue
        low = part.lower()
        if any(s in low for s in skip_phrases):
            continue
        if re.fullmatch(r"\d{5}(-\d{4})?", part) or low == "new york":
            continue
        if part not in cleaned:
            cleaned.append(part)
    return ", ".join(cleaned[:4]) if cleaned else address
