"""Real-time MTA elevator and escalator outage tracking and station matching."""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)

ELEVATOR_STATUS_URL = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fnyct_ene.json"
CACHE_TTL_SECONDS = 120

_lock = threading.Lock()
_cache: tuple[list[dict[str, Any]], float] | None = None

_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; AlwaysOnTime/2.0; +https://github.com/bbMisk/AlwaysOnTime)"
})


def clear_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def normalize_station_name(name: str) -> str:
    """Normalize NYC subway station names for reliable cross-feed matching."""
    text = (name or "").lower().strip()
    text = re.sub(r"\bavenue\b|\bave\b", "av", text)
    text = re.sub(r"\bstreet\b|\bstr\b", "st", text)
    text = re.sub(r"\bsquare\b", "sq", text)
    text = re.sub(r"\bboulevard\b", "blvd", text)
    text = re.sub(r"\bheights\b", "hts", text)
    text = re.sub(r"\bparkway\b", "pkwy", text)
    text = re.sub(r"\bcenter\b|\bcentre\b", "ctr", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return " ".join(text.split())


def _parse_trainno(trainno: str) -> set[str]:
    if not trainno:
        return set()
    tokens = re.split(r"[/,\s-]+", trainno.upper())
    return {t.strip() for t in tokens if t.strip()}


def fetch_elevator_outages(include_upcoming: bool = False, timeout: int = 12) -> list[dict[str, Any]]:
    """Fetch MTA elevator & escalator outages with thread-safe TTL cache."""
    global _cache
    now = time.time()
    stale: list[dict[str, Any]] | None = None

    with _lock:
        if _cache is not None:
            items, ts = _cache
            if now - ts < CACHE_TTL_SECONDS:
                return items if include_upcoming else [o for o in items if not o["upcoming"]]
            stale = items

    try:
        resp = _SESSION.get(ELEVATOR_STATUS_URL, timeout=timeout)
        resp.raise_for_status()
        raw = resp.json()
        parsed: list[dict[str, Any]] = []
        for item in raw:
            station_name = (item.get("station") or "").strip()
            if not station_name:
                continue
            eq_type = (item.get("equipmenttype") or "EL").strip().upper()
            trainno = (item.get("trainno") or "").strip()
            parsed.append({
                "station": station_name,
                "normalized_station": normalize_station_name(station_name),
                "lines": sorted(_parse_trainno(trainno)),
                "trainno": trainno,
                "equipment": (item.get("equipment") or "").strip(),
                "equipment_type": "Elevator" if eq_type == "EL" else "Escalator" if eq_type == "ES" else eq_type,
                "is_elevator": eq_type == "EL",
                "ada": (item.get("ADA") or "").strip().upper() == "Y",
                "serving": (item.get("serving") or "").strip(),
                "reason": (item.get("reason") or "Out of service").strip(),
                "outage_date": (item.get("outagedate") or "").strip(),
                "estimated_return": (item.get("estimatedreturntoservice") or "TBD").strip(),
                "upcoming": (item.get("isupcomingoutage") or "").strip().upper() == "Y",
                "maintenance": (item.get("ismaintenanceoutage") or "").strip().upper() == "Y",
            })
        with _lock:
            _cache = (parsed, time.time())
        return parsed if include_upcoming else [o for o in parsed if not o["upcoming"]]
    except Exception as exc:
        logger.warning("Failed to fetch MTA elevator outages: %s", exc)
        fallback = stale or []
        return fallback if include_upcoming else [o for o in fallback if not o["upcoming"]]


def match_outages_for_station(
    station_name: str,
    station_lines: list[str] | str,
    outages: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Match active elevator/escalator outages to a specific station using both name and line overlap."""
    if outages is None:
        outages = fetch_elevator_outages(include_upcoming=False)
    if not outages:
        return []

    norm_target = normalize_station_name(station_name)
    if isinstance(station_lines, str):
        line_set = {line.strip().upper() for line in station_lines.split(",") if line.strip()}
    else:
        line_set = {line.strip().upper() for line in station_lines if line and line.strip()}

    matched: list[dict[str, Any]] = []
    for outage in outages:
        norm_out = outage["normalized_station"]
        name_matches = (
            norm_out == norm_target
            or (len(norm_out) >= 4 and norm_out in norm_target)
            or (len(norm_target) >= 4 and norm_target in norm_out)
        )
        if not name_matches:
            continue
        outage_lines = set(outage.get("lines") or [])
        if outage_lines and line_set and not (outage_lines & line_set):
            continue
        matched.append(outage)
    return matched


def build_ada_outage_stop_set(
    stations: list[dict[str, Any]],
    outages: list[dict[str, Any]] | None = None,
) -> set[str]:
    """Return set of gtfs_stop_ids currently experiencing an active ADA elevator outage."""
    if outages is None:
        outages = fetch_elevator_outages(include_upcoming=False)
    ada_elevator_outages = [o for o in outages if o.get("is_elevator") and o.get("ada")]
    if not ada_elevator_outages:
        return set()

    impacted: set[str] = set()
    for st in stations:
        if match_outages_for_station(st["name"], st.get("lines", ""), ada_elevator_outages):
            impacted.add(st["gtfs_stop_id"])
    return impacted
