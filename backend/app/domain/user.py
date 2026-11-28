"""User favorites, personalized alerts, and auth domain models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.realtime import ElevatorOutage, ServiceAlert


class FavoriteItem(BaseModel):
    id: int
    station_id: int | None = None
    gtfs_stop_id: str | None = None
    station_name: str | None = None
    borough: str | None = None
    accessible: bool = False
    route_id: str | None = None
    lines: list[str] = Field(default_factory=list)
    latitude: float | None = None
    longitude: float | None = None


class FavoriteCreateRequest(BaseModel):
    station_id: int | None = None
    route_id: str | None = None


class FavoriteMutationResponse(BaseModel):
    success: bool = True
    id: int
    already_exists: bool = False


class MatchedElevatorOutage(ElevatorOutage):
    matched_station: str
    station_id: int


class FavoritesAlertsResponse(BaseModel):
    has_favorites: bool
    watched_lines: list[str] = Field(default_factory=list)
    alerts: list[ServiceAlert] = Field(default_factory=list)
    elevator_outages: list[MatchedElevatorOutage] = Field(default_factory=list)


class AuthUser(BaseModel):
    id: str
    email: str | None = None
    name: str | None = None
    picture: str | None = None


class AuthStatusResponse(BaseModel):
    authenticated: bool
    provider: Literal["guest", "firebase"] = "guest"
    user: AuthUser | None = None


class AuthLoginRequest(BaseModel):
    token: str = Field(min_length=1)
