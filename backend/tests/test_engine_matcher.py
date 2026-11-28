"""Pure unit tests for station-line elevator outage matching and local fuzzy search."""

from __future__ import annotations

from app.domain.realtime import ElevatorOutage
from app.domain.transit import Station
from app.engine.matcher import (
    match_outages_for_station,
    normalize_station_name,
    search_local_places,
)


def test_elevator_matcher_requires_line_overlap() -> None:
    outage = ElevatorOutage(
        station="125 St",
        normalized_station=normalize_station_name("125 St"),
        lines=["A", "B", "C", "D"],
        equipment="EL142",
        ada=True,
        serving="Street to mezzanine",
        reason="Repair",
    )
    assert len(match_outages_for_station("125 St", ["A", "C", "B", "D"], [outage])) == 1
    assert len(match_outages_for_station("125 St", ["4", "5", "6"], [outage])) == 0


def test_local_search_ranks_exact_stations_and_landmarks() -> None:
    stations = [
        Station(id=1, gtfs_stop_id="127", complex_id="611", name="Times Sq-42 St", borough="Manhattan", latitude=40.755, longitude=-73.987, lines=["1", "2", "3"], accessible=1),
        Station(id=2, gtfs_stop_id="L06", name="1 Av", borough="Manhattan", latitude=40.730, longitude=-73.981, lines=["L"], accessible=1),
    ]
    hits = search_local_places("times", stations)
    assert any(h.kind == "station" and "Times Sq" in h.name for h in hits)
    assert any(h.kind == "landmark" and h.name == "Times Square" for h in hits)
