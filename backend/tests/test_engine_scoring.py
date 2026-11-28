"""Pure unit tests for Arrive-By / Leave-By solver, catchability margins, and reliability scoring."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.domain.realtime import Arrival
from app.domain.routing import HeadwayStats, RouteDelayNotice
from app.engine.scoring import (
    NYC_TZ,
    compute_leave_by_plan,
    compute_reliability_score,
    select_catchable_trains,
)


def _arrival(minutes_away: int, now: datetime, route: str = "A") -> Arrival:
    dt = now + timedelta(minutes=minutes_away)
    return Arrival(
        route_id=route,
        base_route_id=route,
        minutes_away=minutes_away,
        arrival_time=dt.strftime("%-I:%M %p"),
        arrival_timestamp=int(dt.timestamp()),
        direction="N",
        direction_label="Uptown",
        destination="Inwood-207 St",
        trip_id=f"T_{minutes_away}",
        stop_id="A32N",
        estimated=False,
    )


def test_catchable_train_selects_comfortable_primary_and_backup() -> None:
    now = datetime(2026, 11, 28, 8, 0, tzinfo=NYC_TZ)
    arrivals = [_arrival(3, now), _arrival(9, now), _arrival(15, now)]

    # User walk is 5 min -> cannot catch 3m train, picks 9m (+4m buffer) and backup 15m
    trains, catch = select_catchable_trains(arrivals, walk_to_min=5, line_id="A", direction_label="Uptown", now_nyc=now)
    assert len(trains) == 2
    assert trains[0].minutes_away == 9
    assert trains[1].minutes_away == 15
    assert catch.status == "comfortable"
    assert catch.buffer_min == 4


def test_arrive_by_zero_risk_guarantees_backup_meets_target() -> None:
    now = datetime(2026, 11, 28, 7, 0, tzinfo=NYC_TZ)
    trains = [_arrival(8, now), _arrival(14, now)]
    headway = HeadwayStats(avg_gap_min=6.0, max_gap_min=8.0)

    plan = compute_leave_by_plan(
        mode="arrive_by",
        buffer_profile="zero_risk",
        arrive_by="09:00",
        now_nyc=now,
        origin_walk_min=5,
        wait_min=3,
        subway_min=30,
        dest_walk_min=5,
        trains=trains,
        headway=headway,
    )
    assert plan.mode == "arrive_by"
    assert plan.target_arrival_time == "9:00 AM"
    assert plan.backup_meets_target is True
    assert plan.early_margin_min is not None and plan.early_margin_min >= 6


def test_reliability_score_penalizes_suspensions_and_transfers() -> None:
    now = datetime(2026, 11, 28, 8, 0, tzinfo=NYC_TZ)
    trains, catch = select_catchable_trains([_arrival(8, now), _arrival(13, now)], 4, "A", "Uptown", now)
    headway = HeadwayStats(avg_gap_min=5.0, max_gap_min=6.0)

    clean_score, _ = compute_reliability_score(
        delays=[], elevator_alerts=[], headway=headway, transfer_count=0,
        trains=trains, catchability=catch, accessible_only=False,
    )
    assert clean_score >= 95

    suspended = [
        RouteDelayNotice(
            line="A", status="Suspended", category="SUSPENDED", severity="error", header="Suspended"
        )
    ]
    bad_score, reasons = compute_reliability_score(
        delays=suspended, elevator_alerts=[], headway=headway, transfer_count=2,
        trains=trains, catchability=catch, accessible_only=False,
    )
    assert bad_score < 50
    assert any("suspension" in r.lower() for r in reasons)
