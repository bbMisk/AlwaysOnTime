"""Unit tests for GTFS-RT station-filtered arrivals, Mercury alerts, live vehicles, and elevator matching."""

from __future__ import annotations

from google.transit import gtfs_realtime_pb2

from app.services import accessibility, mta_feeds


def _build_mock_feed(now_ts: int) -> gtfs_realtime_pb2.FeedMessage:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = now_ts

    # Trip 1: Uptown 1 train stopping at 127N (Times Sq) in 4 min, then 125N (59 St) in 8 min, terminal 101N
    e1 = feed.entity.add()
    e1.id = "trip-1-n"
    e1.trip_update.trip.trip_id = "T1_UPTOWN"
    e1.trip_update.trip.route_id = "1"
    s1 = e1.trip_update.stop_time_update.add()
    s1.stop_id = "127N"
    s1.arrival.time = now_ts + 240
    s1.departure.time = now_ts + 240
    s2 = e1.trip_update.stop_time_update.add()
    s2.stop_id = "125N"
    s2.arrival.time = now_ts + 480
    s3 = e1.trip_update.stop_time_update.add()
    s3.stop_id = "101N"
    s3.arrival.time = now_ts + 1800

    # Trip 2: Downtown 1 train stopping at 127S in 6 min
    e2 = feed.entity.add()
    e2.id = "trip-1-s"
    e2.trip_update.trip.trip_id = "T1_DOWNTOWN"
    e2.trip_update.trip.route_id = "1"
    sd1 = e2.trip_update.stop_time_update.add()
    sd1.stop_id = "127S"
    sd1.arrival.time = now_ts + 360

    # Trip 3: 1 train ONLY at another station (103N) — must NOT leak into station 127 arrivals!
    e3 = feed.entity.add()
    e3.id = "trip-other"
    e3.trip_update.trip.trip_id = "T1_OTHER"
    e3.trip_update.trip.route_id = "1"
    so = e3.trip_update.stop_time_update.add()
    so.stop_id = "103N"
    so.arrival.time = now_ts + 120

    # Vehicle entity with stop_id (MTA subway standard)
    ev = feed.entity.add()
    ev.id = "veh-1"
    ev.vehicle.trip.trip_id = "T1_UPTOWN"
    ev.vehicle.trip.route_id = "1"
    ev.vehicle.stop_id = "127N"
    ev.vehicle.current_status = 1  # STOPPED_AT
    ev.vehicle.timestamp = now_ts

    return feed


def test_arrivals_strictly_filtered_by_station_and_direction(monkeypatch):
    now_ts = 1_750_000_000
    mock_feed = _build_mock_feed(now_ts)
    monkeypatch.setattr(mta_feeds, "fetch_gtfs_feed", lambda fp: mock_feed if fp == "nyct%2Fgtfs" else None)

    stations_by_gtfs = {
        "127": {"id": 1, "name": "Times Sq-42 St", "latitude": 40.755, "longitude": -73.987, "north_label": "Uptown", "south_label": "Downtown"},
        "101": {"id": 2, "name": "Van Cortlandt Park-242 St", "latitude": 40.889, "longitude": -73.898},
    }

    all_at_127 = mta_feeds.fetch_station_arrivals(
        "127", ["1"], stations_by_gtfs=stations_by_gtfs, now_ts=now_ts
    )
    # Must contain ONLY the two 127 stops, NOT 103N or 125N or 101N!
    assert len(all_at_127) == 2
    assert {a["stop_id"] for a in all_at_127} == {"127N", "127S"}
    assert all_at_127[0]["minutes_away"] == 4
    assert all_at_127[0]["destination"] == "Van Cortlandt Park-242 St"

    # Northbound filter returns only 127N
    nb = mta_feeds.fetch_station_arrivals(
        "127", ["1"], stations_by_gtfs=stations_by_gtfs, direction_filter="N", now_ts=now_ts
    )
    assert len(nb) == 1
    assert nb[0]["direction"] == "N"

    # Direction & exact live duration between 127 and 125 = (480 - 240) / 60 = 4 min
    direction, dur_min = mta_feeds.detect_leg_direction_and_duration("127", "125", "1", preferred_trip_id="T1_UPTOWN")
    assert direction == "N"
    assert dur_min == 4


def test_live_trains_mapped_from_vehicle_stop_id(monkeypatch):
    now_ts = 1_750_000_000
    mock_feed = _build_mock_feed(now_ts)
    monkeypatch.setattr(mta_feeds, "fetch_gtfs_feed", lambda fp: mock_feed if fp == "nyct%2Fgtfs" else None)

    stations_by_gtfs = {
        "127": {"id": 1, "name": "Times Sq-42 St", "latitude": 40.755, "longitude": -73.987, "north_label": "Uptown", "south_label": "Downtown"}
    }
    trains = mta_feeds.fetch_live_trains(stations_by_gtfs)
    assert len(trains) == 1
    assert trains[0]["route_id"] == "1"
    assert trains[0]["station_name"] == "Times Sq-42 St"
    assert trains[0]["status"] == "Stopped at"


def test_elevator_outage_matching_respects_lines():
    outages = [
        {
            "station": "125 St",
            "normalized_station": accessibility.normalize_station_name("125 St"),
            "lines": ["A", "B", "C", "D"],
            "equipment": "EL142",
            "equipment_type": "Elevator",
            "is_elevator": True,
            "ada": True,
            "serving": "Street to mezzanine",
            "reason": "Repair",
            "estimated_return": "Tomorrow",
            "upcoming": False,
        }
    ]
    # Matches 125 St on A/C/B/D
    assert len(accessibility.match_outages_for_station("125 St", "A,B,C,D", outages)) == 1
    # Does NOT falsely match 125 St on 4/5/6!
    assert len(accessibility.match_outages_for_station("125 St", "4,5,6", outages)) == 0
