"""Saved recurring commutes with concurrent live departure preview."""

from __future__ import annotations

import asyncio
from typing import Literal

from app.domain.routing import RoutePlanRequest
from app.domain.user import CommuteCreateRequest, CommuteLiveSummary, SavedCommute
from app.infrastructure.database import TransitRepository
from app.services.planner import PlannerService


class CommuteService:
    """Manages user-saved commutes and computes concurrent live leave-by previews."""

    def __init__(self, repo: TransitRepository, planner: PlannerService) -> None:
        self._repo = repo
        self._planner = planner

    def list_commutes(self, user_id: str) -> list[SavedCommute]:
        return self._repo.list_commutes(user_id)

    def add_commute(self, user_id: str, payload: CommuteCreateRequest) -> SavedCommute:
        return self._repo.add_commute(user_id, payload)

    def remove_commute(self, user_id: str, commute_id: int) -> bool:
        return self._repo.remove_commute(user_id, commute_id)

    async def _preview_one(self, commute: SavedCommute) -> CommuteLiveSummary:
        req = RoutePlanRequest(
            origin=commute.origin_label,
            origin_lat=commute.origin_lat,
            origin_lon=commute.origin_lon,
            destination=commute.dest_label,
            dest_lat=commute.dest_lat,
            dest_lon=commute.dest_lon,
            mode=commute.mode,
            arrive_by=commute.arrive_by if commute.mode == "arrive_by" else None,
            buffer_profile=commute.buffer_profile,
            accessible_only=commute.accessible_only,
        )
        try:
            plan = await self._planner.plan(req)
        except Exception:
            return CommuteLiveSummary(commute=commute, status_tone="unavailable", headline="Live preview unavailable")

        if not plan.routes:
            return CommuteLiveSummary(commute=commute, status_tone="unavailable", headline="No route found")

        best = plan.routes[0]
        has_severe = any(d.category in ("SUSPENDED", "DELAYS") for d in best.delays)
        has_notice = bool(best.delays)
        tone: Literal["clear", "caution", "delayed", "unavailable"]
        if has_severe:
            tone = "delayed"
            headline = f"{best.delays[0].line}: {best.delays[0].status}"
        elif best.leave_by.backup_meets_target is False:
            tone = "caution"
            headline = "Backup train tight"
        elif has_notice:
            tone = "caution"
            headline = f"{best.delays[0].line}: {best.delays[0].status}"
        else:
            tone = "clear"
            headline = "All clear"

        return CommuteLiveSummary(
            commute=commute,
            leave_by_time=best.leave_by.leave_by_time,
            leave_by_epoch=best.leave_by.leave_by_epoch,
            estimated_arrival_time=best.leave_by.estimated_arrival_time,
            backup_arrival_time=best.leave_by.backup_arrival_time,
            backup_meets_target=best.leave_by.backup_meets_target,
            total_min=best.time_breakdown.total_min,
            reliability_score=best.reliability_score,
            lines=best.lines_used,
            status_tone=tone,
            headline=headline,
        )

    async def get_live_commutes(self, user_id: str) -> list[CommuteLiveSummary]:
        commutes = self._repo.list_commutes(user_id)[:6]
        if not commutes:
            return []
        return list(await asyncio.gather(*(self._preview_one(c) for c in commutes)))
