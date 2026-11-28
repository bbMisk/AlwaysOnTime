"""Unit tests for MTARealtimeClient station-filtered arrivals & live stop_id train mapping."""

from __future__ import annotations

from google.transit import gtfs_realtime_pb2

from app.domain.transit import Station
from app.infrastructure.mta_realtime import MTARealtimeClient


def _sample_feed(now_ts: int) -> gtfs_realtime_pb2.FeedMessage:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = now_ts

    # Uptown 1 train stopping at 127N in 4m and 125N in 8m
    e1 = feed.entity.add()
    e1.id = "t-up"
    e1.trip_update.trip.trip_id = "TRIP_UP"
    e1.trip_update.trip.route_id = "1"
    s1 = e1.trip_update.stop_time_update.add()
    s1.stop_id = "127N"
    s1.arrival.time = now_ts + 240
    s1.departure.time = now_ts + 240
    s2 = e1.trip_update.stop_time_update.add()
    s2.stop_id = "125N"
    s2.arrival.time = now_ts + 480

    # Other station (103N) must NOT leak into 127
    e2 = feed.entity.add()
    e2.id = "t-other"
    e2.trip_update.trip.trip_id = "TRIP_OTHER"
    e2.trip_update.trip.route_id = "1"
    so = e2.trip_update.stop_time_update.add()
    so.stop_id = "103N"
    so.arrival.time = now_ts + 120

    # Vehicle at 127N
    ev = feed.entity.add()
    ev.id = "veh-127"
    ev.vehicle.trip.trip_id = "TRIP_UP"
    ev.vehicle.trip.route_id = "1"
    ev.vehicle.stop_id = "127N"
    ev.vehicle.current_status = 1
    ev.vehicle.timestamp = now_ts

    return feed


async def test_arrivals_and_live_trains_from_gtfs_rt() -> None:
    now_ts = 1_750_000_000
    feed = _sample_feed(now_ts)
    mta = MTARealtimeClient(allow_remote=True)

    async def fake_fetch(fp: str):
        return feed if fp == "nyct%2Fgtfs" else None

    mta.fetch_feed = fake_fetch  # type: ignore[method-assign]

    tsq = Station(id=1, gtfs_stop_id="127", name="Times Sq-42 St", latitude=40.755, longitude=-73.987, lines=["1"])
    by_gtfs = {"127": tsq}

    arrivals = await mta.fetch_station_arrivals(tsq, by_gtfs, now_ts=now_ts)
    assert len(arrivals) == 1
    assert arrivals[0].stop_id == "127N"
    assert arrivals[0].minutes_away == 4

    direction, dur = await mta.detect_leg_direction_and_duration("127", "125", "1", preferred_trip_id="TRIP_UP")
    assert direction == "N"
    assert dur == 4

    trains = await mta.fetch_live_trains(by_gtfs)
    assert len(trains) == 1
    assert trains[0].route_id == "1"
    assert trains[0].station_name == "Times Sq-42 St"

    await mta.aclose()
