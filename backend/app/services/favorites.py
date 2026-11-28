"""User favorites and personalized live disruption alert matching."""

from __future__ import annotations

import asyncio

from app.domain.transit import CANONICAL_LINE_ORDER
from app.domain.user import (
    FavoriteItem,
    FavoriteMutationResponse,
    FavoritesAlertsResponse,
    MatchedElevatorOutage,
)
from app.engine.matcher import match_outages_for_station
from app.infrastructure.database import TransitRepository
from app.infrastructure.mta_realtime import MTARealtimeClient


class FavoritesService:
    def __init__(self, repo: TransitRepository, mta: MTARealtimeClient) -> None:
        self._repo = repo
        self._mta = mta

    def list_favorites(self, user_id: str) -> list[FavoriteItem]:
        return self._repo.list_favorites(user_id)

    def add_favorite(
        self, user_id: str, *, station_id: int | None = None, route_id: str | None = None
    ) -> FavoriteMutationResponse:
        if route_id is not None:
            route_id = route_id.strip().upper()
            if route_id not in CANONICAL_LINE_ORDER:
                raise ValueError(f"Unknown NYC subway line: {route_id}")
        fav_id, exists = self._repo.add_favorite(user_id, station_id=station_id, route_id=route_id)
        return FavoriteMutationResponse(id=fav_id, already_exists=exists)

    def remove_favorite(self, user_id: str, favorite_id: int) -> bool:
        return self._repo.remove_favorite(user_id, favorite_id)

    async def get_personalized_alerts(self, user_id: str) -> FavoritesAlertsResponse:
        favorites = self._repo.list_favorites(user_id)
        watched_lines: set[str] = set()
        fav_stations: list[FavoriteItem] = []

        for fav in favorites:
            if fav.route_id:
                watched_lines.add(fav.route_id.upper())
            if fav.station_id is not None and fav.station_name:
                fav_stations.append(fav)
                watched_lines.update(line.upper() for line in fav.lines)

        if not watched_lines and not fav_stations:
            return FavoritesAlertsResponse(has_favorites=False)

        all_alerts, all_outages = await asyncio.gather(
            self._mta.fetch_alerts(include_upcoming=False),
            self._mta.fetch_elevator_outages(include_upcoming=False),
        )

        matched_alerts = [a for a in all_alerts if watched_lines & set(a.lines)][:20]

        matched_outages: list[MatchedElevatorOutage] = []
        seen_eq: set[str] = set()
        for st in fav_stations:
            assert st.station_name is not None and st.station_id is not None
            for out in match_outages_for_station(st.station_name, st.lines, all_outages):
                if out.equipment not in seen_eq:
                    seen_eq.add(out.equipment)
                    matched_outages.append(
                        MatchedElevatorOutage(
                            **out.model_dump(),
                            matched_station=st.station_name,
                            station_id=st.station_id,
                        )
                    )

        return FavoritesAlertsResponse(
            has_favorites=True,
            watched_lines=sorted(watched_lines),
            alerts=matched_alerts,
            elevator_outages=matched_outages[:10],
        )
