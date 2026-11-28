"""Pure reliability scoring, catchability analysis, Arrive-By solver, and strategy ranking."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from app.domain.realtime import Arrival
from app.domain.routing import (
    CatchabilityInfo,
    HeadwayStats,
    LeaveByPlan,
    RouteDelayNotice,
    RouteElevatorNotice,
    RouteOption,
)
from app.domain.transit import line_color_pair
from app.engine.router import HIGH_FREQ_LINES, MED_FREQ_LINES

NYC_TZ = ZoneInfo("America/New_York")


def format_clock_nyc(dt: datetime) -> str:
    return dt.astimezone(NYC_TZ).strftime("%-I:%M %p")


def parse_arrive_by_target(arrive_by: str | None, now_nyc: datetime) -> datetime | None:
    """Parse `HH:MM` (24-hour) target into the next upcoming NYC datetime."""
    if not arrive_by:
        return None
    parts = arrive_by.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = int(parts[0]), int(parts[1])
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
    except ValueError:
        return None

    candidate = now_nyc.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now_nyc + timedelta(minutes=2):
        candidate += timedelta(days=1)
    return candidate


def compute_headway(arrivals: list[Arrival], line_id: str) -> HeadwayStats:
    if len(arrivals) >= 2:
        gaps = []
        for idx in range(len(arrivals) - 1):
            gap = (arrivals[idx + 1].arrival_timestamp - arrivals[idx].arrival_timestamp) / 60.0
            if 0.5 <= gap <= 45.0:
                gaps.append(gap)
        if gaps:
            return HeadwayStats(
                avg_gap_min=round(sum(gaps) / len(gaps), 1),
                max_gap_min=round(max(gaps), 1),
            )
    if line_id in HIGH_FREQ_LINES:
        return HeadwayStats(avg_gap_min=6.0, max_gap_min=10.0)
    if line_id in MED_FREQ_LINES:
        return HeadwayStats(avg_gap_min=9.0, max_gap_min=14.0)
    return HeadwayStats(avg_gap_min=12.0, max_gap_min=18.0)


def select_catchable_trains(
    arrivals: list[Arrival],
    walk_to_min: int,
    line_id: str,
    direction_label: str,
    now_nyc: datetime,
) -> tuple[list[Arrival], CatchabilityInfo]:
    """Select the best catchable live train + backup train and compute catchability margin."""
    bg, fg = line_color_pair(line_id)

    if not arrivals:
        est_wait = walk_to_min + (5 if line_id in HIGH_FREQ_LINES else 8)
        est_backup = est_wait + (6 if line_id in HIGH_FREQ_LINES else 10)
        p_dt = now_nyc + timedelta(minutes=est_wait)
        b_dt = now_nyc + timedelta(minutes=est_backup)
        return (
            [
                Arrival(
                    route_id=line_id,
                    base_route_id=line_id,
                    minutes_away=est_wait,
                    arrival_time=format_clock_nyc(p_dt),
                    arrival_timestamp=int(p_dt.timestamp()),
                    direction_label=direction_label,
                    destination=direction_label,
                    color=bg,
                    text_color=fg,
                    estimated=True,
                ),
                Arrival(
                    route_id=line_id,
                    base_route_id=line_id,
                    minutes_away=est_backup,
                    arrival_time=format_clock_nyc(b_dt),
                    arrival_timestamp=int(b_dt.timestamp()),
                    direction_label=direction_label,
                    destination=direction_label,
                    color=bg,
                    text_color=fg,
                    estimated=True,
                ),
            ],
            CatchabilityInfo(
                status="estimated", label="Schedule estimate", buffer_min=est_wait - walk_to_min
            ),
        )

    comfortable = [a for a in arrivals if a.minutes_away >= walk_to_min + 1]
    tight = [a for a in arrivals if a.minutes_away == walk_to_min]

    chosen: list[Arrival] = []
    if comfortable:
        primary = comfortable[0]
        chosen.append(primary)
        buf = primary.minutes_away - walk_to_min
        if buf >= 3:
            info = CatchabilityInfo(status="comfortable", label=f"+{buf} min catch buffer", buffer_min=buf)
        else:
            info = CatchabilityInfo(status="brisk", label=f"Leave now (+{buf} min)", buffer_min=buf)
        backups = [a for a in comfortable[1:] if a.minutes_away >= primary.minutes_away + 2]
        if backups:
            chosen.append(backups[0])
    elif tight:
        primary = tight[0]
        chosen.append(primary)
        info = CatchabilityInfo(status="tight", label="Tight (0 min margin)", buffer_min=0)
        after = [a for a in arrivals if a.minutes_away > primary.minutes_away + 1]
        if after:
            chosen.append(after[0])
    else:
        primary = arrivals[-1]
        chosen.append(primary)
        info = CatchabilityInfo(
            status="risk",
            label="Next train departs before arrival",
            buffer_min=primary.minutes_away - walk_to_min,
        )

    return chosen, info


def compute_leave_by_plan(
    *,
    mode: Literal["leave_now", "arrive_by"],
    buffer_profile: Literal["tight", "standard", "zero_risk"],
    arrive_by: str | None,
    now_nyc: datetime,
    origin_walk_min: int,
    wait_min: int,
    subway_min: int,
    dest_walk_min: int,
    trains: list[Arrival],
    headway: HeadwayStats,
) -> LeaveByPlan:
    """Solve exact leave-by time, arrival ETA, missed-train backup ETA, and exact epochs."""
    total_min = origin_walk_min + wait_min + subway_min + dest_walk_min
    backup_extra_min = (
        max(3, trains[1].minutes_away - trains[0].minutes_away)
        if len(trains) >= 2
        else max(4, int(round(headway.avg_gap_min)))
    )

    if mode == "arrive_by":
        target_dt = parse_arrive_by_target(arrive_by, now_nyc)
        if target_dt is not None:
            core_trip_min = origin_walk_min + subway_min + dest_walk_min
            typical_wait = max(3, int(round(headway.avg_gap_min / 2.0)))
            if buffer_profile == "zero_risk":
                extra_cushion = int(round(headway.avg_gap_min)) + 4
            elif buffer_profile == "tight":
                extra_cushion = 1
            else:
                extra_cushion = 5
            planned_budget_min = core_trip_min + typical_wait + extra_cushion
            leave_dt = target_dt - timedelta(minutes=planned_budget_min)

            if leave_dt < now_nyc:
                leave_dt = now_nyc
                est_arr_dt = now_nyc + timedelta(minutes=total_min)
                slip_min = backup_extra_min
                backup_arr_dt = est_arr_dt + timedelta(minutes=slip_min)
            else:
                est_arr_dt = leave_dt + timedelta(minutes=core_trip_min + typical_wait)
                slip_min = max(3, int(round(headway.avg_gap_min)))
                backup_arr_dt = est_arr_dt + timedelta(minutes=slip_min)

            early_margin = int(round((target_dt - est_arr_dt).total_seconds() / 60.0))
            return LeaveByPlan(
                mode="arrive_by",
                leave_by_time="Now"
                if leave_dt <= now_nyc + timedelta(minutes=1)
                else format_clock_nyc(leave_dt),
                estimated_arrival_time=format_clock_nyc(est_arr_dt),
                backup_arrival_time=format_clock_nyc(backup_arr_dt),
                target_arrival_time=format_clock_nyc(target_dt),
                early_margin_min=early_margin,
                backup_meets_target=backup_arr_dt <= target_dt,
                buffer_applied_min=extra_cushion,
                missed_train_slip_min=slip_min,
                leave_by_epoch=int(leave_dt.timestamp()),
                estimated_arrival_epoch=int(est_arr_dt.timestamp()),
                backup_arrival_epoch=int(backup_arr_dt.timestamp()),
                target_arrival_epoch=int(target_dt.timestamp()),
            )

    # Default: Leave Now mode
    est_arr_dt = now_nyc + timedelta(minutes=total_min)
    backup_arr_dt = est_arr_dt + timedelta(minutes=backup_extra_min)
    ideal_leave_offset = (
        max(0, (trains[0].minutes_away - origin_walk_min - 2)) if trains and not trains[0].estimated else 0
    )
    leave_dt = now_nyc + timedelta(minutes=ideal_leave_offset)
    leave_str = "Now" if ideal_leave_offset <= 1 else format_clock_nyc(leave_dt)

    return LeaveByPlan(
        mode="leave_now",
        leave_by_time=leave_str,
        estimated_arrival_time=format_clock_nyc(est_arr_dt),
        backup_arrival_time=format_clock_nyc(backup_arr_dt),
        buffer_applied_min=2,
        missed_train_slip_min=backup_extra_min,
        leave_by_epoch=int(leave_dt.timestamp()),
        estimated_arrival_epoch=int(est_arr_dt.timestamp()),
        backup_arrival_epoch=int(backup_arr_dt.timestamp()),
    )


def compute_reliability_score(
    *,
    delays: list[RouteDelayNotice],
    elevator_alerts: list[RouteElevatorNotice],
    headway: HeadwayStats,
    transfer_count: int,
    trains: list[Arrival],
    catchability: CatchabilityInfo,
    accessible_only: bool,
) -> tuple[int, list[str]]:
    """Compute a transparent 0-100 reliability score with human-readable factors."""
    score = 100
    reasons: list[str] = []

    if any(d.category == "SUSPENDED" for d in delays):
        score -= 45
        reasons.append("Service suspension on corridor")
    elif any(d.category == "DELAYS" for d in delays):
        score -= 25
        reasons.append("Active MTA delays reported")
    elif any(d.category in ("SERVICE CHANGE", "PLANNED WORK") for d in delays):
        score -= 10
        reasons.append("Planned work / service change")

    if headway.avg_gap_min >= 14.0:
        score -= 18
        reasons.append(f"Infrequent trains (~{headway.avg_gap_min:.0f}m headway)")
    elif headway.avg_gap_min >= 10.0:
        score -= 8
        reasons.append(f"Moderate headway (~{headway.avg_gap_min:.0f}m)")

    if transfer_count == 1:
        score -= 8
        reasons.append("1 transfer")
    elif transfer_count >= 2:
        score -= 16
        reasons.append(f"{transfer_count} transfers")

    if not trains or trains[0].estimated:
        score -= 10
        reasons.append("Schedule estimate (sparse live feed)")
    elif catchability.status == "risk":
        score -= 12
        reasons.append("Next live train leaves before arrival")
    elif catchability.status == "tight":
        score -= 6
        reasons.append("Tight catch margin")

    if (
        len(trains) >= 2
        and not trains[1].estimated
        and (trains[1].minutes_away - trains[0].minutes_away) <= 8
    ):
        score += 4

    if accessible_only and elevator_alerts:
        score -= 25
        reasons.append("ADA elevator outage on corridor")

    if not reasons:
        reasons.append("Good service & strong live headway")

    return max(10, min(100, score)), reasons


def rank_and_deduplicate_routes(evaluated: list[RouteOption]) -> list[RouteOption]:
    """Assign Safest Bet / Fastest / Least Walking strategies without duplicate route cards."""
    if not evaluated:
        return []

    safest = max(
        evaluated,
        key=lambda r: (
            r.reliability_score,
            1 if r.direct_line else 0,
            -r.time_breakdown.total_min,
            -r.headway.avg_gap_min,
        ),
    )
    fastest = min(
        evaluated,
        key=lambda r: (
            r.time_breakdown.total_min,
            r.transfer_count,
            r.total_walking_m,
        ),
    )
    least_walk = min(
        evaluated,
        key=lambda r: (
            r.total_walking_m,
            r.time_breakdown.total_min,
        ),
    )

    ordered: list[RouteOption] = []
    by_id: dict[str, RouteOption] = {}

    def _assign(
        pick: RouteOption,
        strategy: Literal["safest", "fastest", "least_walking", "alternative"],
        label: str,
    ) -> None:
        if pick.id in by_id:
            existing = by_id[pick.id]
            if label not in existing.strategy_badges:
                existing.strategy_badges.append(label)
            return
        cloned = pick.model_copy(
            update={
                "strategy": strategy,
                "strategy_name": label,
                "strategy_badges": [label],
            }
        )
        by_id[cloned.id] = cloned
        ordered.append(cloned)

    _assign(safest, "safest", "Safest Bet")
    _assign(fastest, "fastest", "Fastest")
    _assign(least_walk, "least_walking", "Least Walking")

    for cand in sorted(evaluated, key=lambda r: (r.time_breakdown.total_min, -r.reliability_score)):
        if len(ordered) >= 3:
            break
        if cand.id not in by_id:
            _assign(cand, "alternative", "Alternative")

    return ordered
