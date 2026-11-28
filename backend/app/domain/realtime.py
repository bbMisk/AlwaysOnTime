"""Real-time MTA arrivals, live trains, Mercury alerts, and elevator outage models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

AlertSeverity = Literal["error", "warning", "info"]
LineHealthStatus = Literal["GOOD SERVICE", "PLANNED WORK", "SERVICE CHANGE", "DELAYS", "SUSPENDED"]


class Arrival(BaseModel):
    route_id: str
    base_route_id: str
    minutes_away: int
    arrival_time: str
    arrival_timestamp: int
    direction: str = ""  # "N" or "S"
    direction_label: str = ""
    destination: str = ""
    trip_id: str = ""
    stop_id: str = ""
    color: str = "#808183"
    text_color: str = "#FFFFFF"
    estimated: bool = False


class StationBoard(BaseModel):
    station_id: int
    gtfs_stop_id: str
    station_name: str
    north_label: str
    south_label: str
    northbound: list[Arrival] = Field(default_factory=list)
    southbound: list[Arrival] = Field(default_factory=list)
    other: list[Arrival] = Field(default_factory=list)
    updated_at: str = ""


class LiveTrain(BaseModel):
    id: str
    route_id: str
    base_route_id: str
    station_id: int
    station_name: str
    gtfs_stop_id: str
    direction: str = ""
    direction_label: str = ""
    status: str = "In transit"
    latitude: float
    longitude: float
    color: str
    text_color: str
    timestamp: int | None = None


class ServiceAlert(BaseModel):
    id: str
    header: str
    description: str = ""
    alert_type: str = "Service Change"
    category: LineHealthStatus = "SERVICE CHANGE"
    severity: AlertSeverity = "info"
    lines: list[str] = Field(default_factory=list)
    affected_stops: list[str] = Field(default_factory=list)
    is_active: bool = True
    updated_at: int = 0


class ElevatorOutage(BaseModel):
    station: str
    normalized_station: str
    lines: list[str] = Field(default_factory=list)
    equipment: str
    equipment_type: Literal["Elevator", "Escalator", "Other"] = "Elevator"
    is_elevator: bool = True
    ada: bool = False
    serving: str = ""
    reason: str = ""
    outage_date: str = ""
    estimated_return: str = "TBD"
    upcoming: bool = False
    maintenance: bool = False


class LineStatus(BaseModel):
    line: str
    status: LineHealthStatus = "GOOD SERVICE"
    severity: Literal["good", "info", "warning", "error"] = "good"
    color: str
    text_color: str
    alert_count: int = 0
    headline: str = ""


class StatusCounts(BaseModel):
    good_service: int = 0
    delays: int = 0
    service_change: int = 0
    planned_work: int = 0
    suspended: int = 0


class NetworkStatusSummary(BaseModel):
    overall_status: str
    lines: list[LineStatus]
    counts: StatusCounts
    active_alert_count: int
    live_train_count: int = 0
    updated_at: str


class AccessibilitySummary(BaseModel):
    total_stations: int
    accessible_stations: int
    fully_accessible: int
    partially_accessible: int
    active_elevator_outages: int
    active_escalator_outages: int
    outages: list[ElevatorOutage] = Field(default_factory=list)
