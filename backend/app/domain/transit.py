"""Static NYC Subway transit network domain models."""

from __future__ import annotations

from pydantic import BaseModel, Field

CANONICAL_LINE_ORDER: tuple[str, ...] = (
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "A",
    "C",
    "E",
    "B",
    "D",
    "F",
    "M",
    "G",
    "J",
    "Z",
    "L",
    "N",
    "Q",
    "R",
    "W",
    "GS",
    "FS",
    "H",
    "SI",
)

# Official MTA trunk palette (hex background, high-contrast foreground)
LINE_COLORS: dict[str, tuple[str, str]] = {
    "1": ("#EE352E", "#FFFFFF"),
    "2": ("#EE352E", "#FFFFFF"),
    "3": ("#EE352E", "#FFFFFF"),
    "4": ("#00933C", "#FFFFFF"),
    "5": ("#00933C", "#FFFFFF"),
    "6": ("#00933C", "#FFFFFF"),
    "6X": ("#00933C", "#FFFFFF"),
    "7": ("#B933AD", "#FFFFFF"),
    "7X": ("#B933AD", "#FFFFFF"),
    "A": ("#0039A6", "#FFFFFF"),
    "C": ("#0039A6", "#FFFFFF"),
    "E": ("#0039A6", "#FFFFFF"),
    "B": ("#FF6319", "#FFFFFF"),
    "D": ("#FF6319", "#FFFFFF"),
    "F": ("#FF6319", "#FFFFFF"),
    "FX": ("#FF6319", "#FFFFFF"),
    "M": ("#FF6319", "#FFFFFF"),
    "G": ("#6CBE45", "#FFFFFF"),
    "J": ("#996633", "#FFFFFF"),
    "Z": ("#996633", "#FFFFFF"),
    "L": ("#A7A9AC", "#FFFFFF"),
    "N": ("#FCCC0A", "#111827"),
    "Q": ("#FCCC0A", "#111827"),
    "R": ("#FCCC0A", "#111827"),
    "W": ("#FCCC0A", "#111827"),
    "S": ("#808183", "#FFFFFF"),
    "GS": ("#808183", "#FFFFFF"),
    "FS": ("#808183", "#FFFFFF"),
    "H": ("#808183", "#FFFFFF"),
    "SI": ("#0039A6", "#FFFFFF"),
    "SIR": ("#0039A6", "#FFFFFF"),
}


def normalize_route_id(route_id: str | None) -> str:
    if not route_id:
        return ""
    cleaned = route_id.strip().upper()
    return "SI" if cleaned == "SIR" else cleaned


def base_route_id(route_id: str | None) -> str:
    cleaned = normalize_route_id(route_id)
    if cleaned in ("6X", "7X", "FX", "5X"):
        return cleaned[0]
    return cleaned


def line_color_pair(route_id: str | None) -> tuple[str, str]:
    norm = normalize_route_id(route_id)
    return LINE_COLORS.get(norm) or LINE_COLORS.get(base_route_id(norm)) or ("#808183", "#FFFFFF")


class Station(BaseModel):
    id: int = 0
    gtfs_stop_id: str
    complex_id: str | None = None
    name: str
    borough: str = ""
    branch_line: str = ""
    latitude: float
    longitude: float
    lines: list[str] = Field(default_factory=list)
    accessible: int = 0  # 0 = none, 1 = full ADA, 2 = partial ADA
    ada_notes: str = ""
    north_label: str = "Uptown"
    south_label: str = "Downtown"


class StationEntrance(BaseModel):
    id: int = 0
    station_id: int = 0
    gtfs_stop_id: str
    latitude: float
    longitude: float
    description: str = "Entrance"
    entrance_type: str = "Stair"
    accessible: bool = False
    entry_allowed: bool = True
    exit_allowed: bool = True


class TrackEdge(BaseModel):
    line_id: str
    from_stop_id: str
    to_stop_id: str
    travel_seconds: int
    daytime: bool = True


class TransferConnection(BaseModel):
    from_stop_id: str
    to_stop_id: str
    min_transfer_time: int = 180


class RouteMeta(BaseModel):
    route_id: str
    short_name: str
    long_name: str = ""
    color: str = "#808183"
    text_color: str = "#FFFFFF"
    sort_order: int = 999


class TrackShape(BaseModel):
    """Simplified geographic track polyline (`[[lon, lat], ...]` in GeoJSON order)."""

    shape_id: str
    line_id: str
    color: str
    coordinates: list[list[float]]


class TransitDataset(BaseModel):
    generated_at: str
    source: str
    stations: list[Station]
    entrances: list[StationEntrance]
    track_edges: list[TrackEdge]
    transfers: list[TransferConnection]
    routes: list[RouteMeta]
    track_shapes: list[TrackShape] = Field(default_factory=list)
