"""Route planning request, multi-leg itinerary, catchability, and Arrive-By domain models."""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.domain.realtime import Arrival, LineHealthStatus

_HHMM_RE = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
BufferProfile = Literal["tight", "standard", "zero_risk"]


class GeoPoint(BaseModel):
    latitude: float
    longitude: float
    display_name: str = ""


class LocationSuggestion(BaseModel):
    display_name: str
    name: str
    subtitle: str = ""
    latitude: float
    longitude: float
    kind: Literal["station", "landmark", "address"] = "address"
    station_id: int | None = None
    lines: list[str] = Field(default_factory=list)
    accessible: bool = False


class RoutePlanRequest(BaseModel):
    origin: str = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=200)
    origin_lat: float | None = Field(default=None, ge=-90, le=90)
    origin_lon: float | None = Field(default=None, ge=-180, le=180)
    dest_lat: float | None = Field(default=None, ge=-90, le=90)
    dest_lon: float | None = Field(default=None, ge=-180, le=180)
    accessible_only: bool = False
    mode: Literal["leave_now", "arrive_by"] = "leave_now"
    arrive_by: str | None = Field(default=None, description="Target NYC local arrival time in HH:MM (24h)")
    buffer_profile: BufferProfile = "standard"

    @model_validator(mode="after")
    def _validate_coordinates_and_time(self) -> RoutePlanRequest:
        for val in (self.origin_lat, self.origin_lon, self.dest_lat, self.dest_lon):
            if val is not None and not math.isfinite(val):
                raise ValueError("Coordinates must be finite numbers.")
        if (self.origin_lat is None) != (self.origin_lon is None):
            raise ValueError("origin_lat and origin_lon must both be provided or both omitted.")
        if (self.dest_lat is None) != (self.dest_lon is None):
            raise ValueError("dest_lat and dest_lon must both be provided or both omitted.")
        if self.arrive_by is not None:
            cleaned = self.arrive_by.strip()
            if cleaned and not _HHMM_RE.match(cleaned):
                raise ValueError("arrive_by must use 24-hour HH:MM format (e.g. '09:00').")
            self.arrive_by = cleaned or None
        return self


class RouteStop(BaseModel):
    id: int
    gtfs_stop_id: str
    name: str
    coordinates: list[float]  # [lon, lat] GeoJSON order for MapLibre


class RouteLeg(BaseModel):
    line: str
    alternative_lines: list[str] = Field(default_factory=list)
    color: str
    text_color: str
    from_station_id: int
    from_station: str
    to_station_id: int
    to_station: str
    direction: str = ""
    direction_label: str = ""
    stop_count: int
    stops: list[RouteStop]
    geometry: list[list[float]]  # [[lon, lat], ...] real curved track geometry!
    duration_min: int
    transfer_min: int = 0
    transfer_from: str | None = None


class EndpointStationInfo(BaseModel):
    id: int
    gtfs_stop_id: str
    name: str
    borough: str = ""
    accessible: bool = False
    coordinates: list[float]  # [lon, lat]
    entrance_coordinates: list[float]  # [lon, lat]
    entrance_description: str = "Station Entrance"
    lines: list[str] = Field(default_factory=list)
    walk_distance_m: int
    walk_time_min: int
    walk_geometry: list[list[float]]  # [[lon, lat], ...]


class CatchabilityInfo(BaseModel):
    status: Literal["comfortable", "brisk", "tight", "risk", "estimated"]
    label: str
    buffer_min: int


class LeaveByPlan(BaseModel):
    """Signature AlwaysOnTime calculator: exact leave-by window + missed-train fallback ETA."""

    mode: Literal["leave_now", "arrive_by"]
    leave_by_time: str
    estimated_arrival_time: str
    backup_arrival_time: str | None = None
    target_arrival_time: str | None = None
    early_margin_min: int | None = None
    backup_meets_target: bool | None = None
    buffer_applied_min: int = 0
    missed_train_slip_min: int = 0
    leave_by_epoch: int | None = None
    estimated_arrival_epoch: int | None = None
    backup_arrival_epoch: int | None = None
    target_arrival_epoch: int | None = None


class RouteDelayNotice(BaseModel):
    line: str
    status: str
    category: LineHealthStatus
    severity: Literal["error", "warning", "info"]
    header: str
    description: str = ""


class RouteElevatorNotice(BaseModel):
    station: str
    equipment: str
    serving: str
    reason: str
    ada: bool


class TimeBreakdown(BaseModel):
    walking_min: int
    wait_min: int
    subway_min: int
    total_min: int


class HeadwayStats(BaseModel):
    avg_gap_min: float
    max_gap_min: float


class RouteOption(BaseModel):
    id: str
    strategy: Literal["safest", "fastest", "least_walking", "contingency", "alternative"]
    strategy_name: str
    strategy_badges: list[str]
    reliability_score: int
    reliability_reasons: list[str]
    catchability: CatchabilityInfo
    leave_by: LeaveByPlan
    origin_station: EndpointStationInfo
    destination_station: EndpointStationInfo
    trains: list[Arrival]
    segments: list[RouteLeg]
    transfer_count: int
    direct_line: bool
    lines_used: list[str]
    total_walking_m: int
    time_breakdown: TimeBreakdown
    headway: HeadwayStats
    delays: list[RouteDelayNotice] = Field(default_factory=list)
    elevator_alerts: list[RouteElevatorNotice] = Field(default_factory=list)


class DirectWalkHint(BaseModel):
    distance_m: int
    duration_min: int


class RoutePlanResponse(BaseModel):
    origin: GeoPoint
    destination: GeoPoint
    accessible_only: bool
    mode: Literal["leave_now", "arrive_by"]
    arrive_by: str | None = None
    direct_walk_hint: DirectWalkHint | None = None
    routes: list[RouteOption]
    generated_at: str
