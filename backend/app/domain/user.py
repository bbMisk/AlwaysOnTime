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


class SavedCommute(BaseModel):
    id: int
    name: str
    origin_label: str
    origin_lat: float
    origin_lon: float
    dest_label: str
    dest_lat: float
    dest_lon: float
    mode: Literal["leave_now", "arrive_by"] = "arrive_by"
    arrive_by: str = "09:00"
    buffer_profile: Literal["tight", "standard", "zero_risk"] = "zero_risk"
    accessible_only: bool = False


class CommuteCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    origin_label: str = Field(min_length=1, max_length=200)
    origin_lat: float = Field(ge=-90, le=90)
    origin_lon: float = Field(ge=-180, le=180)
    dest_label: str = Field(min_length=1, max_length=200)
    dest_lat: float = Field(ge=-90, le=90)
    dest_lon: float = Field(ge=-180, le=180)
    mode: Literal["leave_now", "arrive_by"] = "arrive_by"
    arrive_by: str = Field(default="09:00", pattern=r"^([01]?\d|2[0-3]):[0-5]\d$")
    buffer_profile: Literal["tight", "standard", "zero_risk"] = "zero_risk"
    accessible_only: bool = False


class CommuteLiveSummary(BaseModel):
    commute: SavedCommute
    leave_by_time: str = "—"
    leave_by_epoch: int | None = None
    estimated_arrival_time: str = "—"
    backup_arrival_time: str | None = None
    backup_meets_target: bool | None = None
    total_min: int | None = None
    reliability_score: int | None = None
    lines: list[str] = Field(default_factory=list)
    status_tone: Literal["clear", "caution", "delayed", "unavailable"] = "unavailable"
    headline: str = ""
