"""Pure matching engine: local NYC station/landmark search and station-line elevator outage matching."""

from __future__ import annotations

import re
from functools import lru_cache

from app.domain.realtime import ElevatorOutage
from app.domain.routing import LocationSuggestion
from app.domain.transit import Station

_ABBREV_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bavenue\b|\bave\b"), "av"),
    (re.compile(r"\bstreet\b|\bstr\b"), "st"),
    (re.compile(r"\bsquare\b"), "sq"),
    (re.compile(r"\bboulevard\b"), "blvd"),
    (re.compile(r"\bheights\b"), "hts"),
    (re.compile(r"\bparkway\b"), "pkwy"),
    (re.compile(r"\bcenter\b|\bcentre\b"), "ctr"),
    (re.compile(r"[^a-z0-9\s]"), " "),
)
_WORD_SPLIT_RE = re.compile(r"[\s\-/]+")
_LINE_NOISE_RE = re.compile(r"\b(train|line|subway)\b")

NYC_LANDMARKS: tuple[tuple[str, str, float, float], ...] = (
    ("NYU Stern School of Business", "44 W 4th St, Manhattan", 40.7290, -73.9965),
    ("Washington Square Park", "Greenwich Village, Manhattan", 40.7308, -73.9973),
    ("Times Square", "Midtown, Manhattan", 40.7580, -73.9855),
    ("Grand Central Terminal", "89 E 42nd St, Manhattan", 40.7527, -73.9772),
    ("Penn Station", "Midtown West, Manhattan", 40.7506, -73.9935),
    ("Empire State Building", "350 5th Ave, Manhattan", 40.7484, -73.9857),
    ("Central Park", "Manhattan, NY", 40.7812, -73.9665),
    ("World Trade Center / Oculus", "Financial District, Manhattan", 40.7115, -74.0113),
    ("Wall Street", "Financial District, Manhattan", 40.7074, -74.0113),
    ("Brooklyn Bridge", "Lower Manhattan / Brooklyn", 40.7061, -73.9969),
    ("DUMBO", "Brooklyn, NY", 40.7033, -73.9881),
    ("Williamsburg", "Brooklyn, NY", 40.7145, -73.9570),
    ("Barclays Center", "620 Atlantic Ave, Brooklyn", 40.6826, -73.9754),
    ("NYU Tandon School of Engineering", "6 MetroTech Ctr, Brooklyn", 40.6942, -73.9866),
    ("Columbia University", "116th St & Broadway, Manhattan", 40.8075, -73.9626),
    ("SoHo", "Lower Manhattan, NY", 40.7233, -74.0030),
    ("Hudson Yards", "West Side, Manhattan", 40.7538, -74.0022),
    ("Bryant Park", "Midtown, Manhattan", 40.7536, -73.9832),
    ("Union Square", "Manhattan, NY", 40.7359, -73.9911),
    ("Yankee Stadium", "1 E 161 St, Bronx", 40.8296, -73.9262),
    ("Citi Field", "41 Seaver Way, Queens", 40.7571, -73.8458),
    ("Metropolitan Museum of Art", "1000 5th Ave, Manhattan", 40.7794, -73.9632),
    ("JFK AirTrain (Jamaica Station)", "Jamaica, Queens", 40.7005, -73.8080),
)


@lru_cache(maxsize=1024)
def normalize_station_name(name: str) -> str:
    text = (name or "").lower().strip()
    for pattern, repl in _ABBREV_RULES:
        text = pattern.sub(repl, text)
    return " ".join(text.split())


def match_outages_for_station(
    station_name: str,
    station_lines: list[str],
    outages: list[ElevatorOutage],
) -> list[ElevatorOutage]:
    """Match active elevator/escalator outages using both normalized name and line overlap."""
    if not outages:
        return []
    norm_target = normalize_station_name(station_name)
    line_set = {line.strip().upper() for line in station_lines if line.strip()}

    matched: list[ElevatorOutage] = []
    for outage in outages:
        norm_out = outage.normalized_station
        name_ok = (
            norm_out == norm_target
            or (len(norm_out) >= 4 and norm_out in norm_target)
            or (len(norm_target) >= 4 and norm_target in norm_out)
        )
        if not name_ok:
            continue
        out_lines = {line.upper() for line in outage.lines}
        if out_lines and line_set and not (out_lines & line_set):
            continue
        matched.append(outage)
    return matched


def build_ada_outage_stop_set(stations: list[Station], outages: list[ElevatorOutage]) -> set[str]:
    """Return GTFS stop IDs currently experiencing an active ADA elevator outage."""
    ada_elev = [o for o in outages if o.is_elevator and o.ada and not o.upcoming]
    if not ada_elev:
        return set()
    return {st.gtfs_stop_id for st in stations if match_outages_for_station(st.name, st.lines, ada_elev)}


def _score_match(q_lower: str, q_words: list[str], candidate: str) -> int:
    cand = candidate.lower()
    if cand == q_lower:
        return 1000
    if cand.startswith(q_lower):
        return 900
    words = _WORD_SPLIT_RE.split(cand)
    if any(w.startswith(q_lower) for w in words):
        return 800
    if q_lower in cand:
        return 700
    if q_words and all(any(qw in cw for cw in words) for qw in q_words):
        return 620
    return 0


def search_local_places(
    query: str,
    stations: list[Station],
    limit: int = 8,
) -> list[LocationSuggestion]:
    """Rank local NYC subway stations and iconic landmarks with zero network latency."""
    q = (query or "").strip()
    if len(q) < 2:
        return []
    q_lower = q.lower()
    q_words = [w for w in _WORD_SPLIT_RE.split(q_lower) if w]

    scored: list[tuple[int, LocationSuggestion]] = []
    seen_complex_names: set[tuple[str, str]] = set()

    for st in stations:
        score = _score_match(q_lower, q_words, st.name)
        if score == 0 and st.lines:
            q_line = _LINE_NOISE_RE.sub("", q_lower).strip().upper()
            if q_line and q_line in st.lines:
                score = 520
        if score == 0 and st.borough and q_lower in f"{st.name} {st.borough}".lower():
            score = 480

        if score <= 0:
            continue

        dedup = (st.complex_id or st.gtfs_stop_id, st.name.lower())
        if dedup in seen_complex_names:
            continue
        seen_complex_names.add(dedup)

        score += max(0, 120 - len(st.name)) + len(st.lines) * 8
        subtitle_parts = ["Subway Station"]
        if st.borough:
            subtitle_parts.append(st.borough)

        scored.append(
            (
                score,
                LocationSuggestion(
                    display_name=st.name,
                    name=st.name,
                    subtitle=" · ".join(subtitle_parts),
                    latitude=st.latitude,
                    longitude=st.longitude,
                    kind="station",
                    station_id=st.id,
                    lines=st.lines,
                    accessible=st.accessible >= 1,
                ),
            )
        )

    for name, addr, lat, lon in NYC_LANDMARKS:
        score = _score_match(q_lower, q_words, name) or _score_match(q_lower, q_words, f"{name} {addr}")
        if score > 0:
            scored.append(
                (
                    score + 40,
                    LocationSuggestion(
                        display_name=name,
                        name=name,
                        subtitle=addr,
                        latitude=lat,
                        longitude=lon,
                        kind="landmark",
                    ),
                )
            )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:limit]]
