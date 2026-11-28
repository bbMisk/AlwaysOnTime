"""Live NYC Subway network status, alerts, accessibility, live trains, and GeoJSON shapes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_container
from app.container import AppContainer
from app.domain.realtime import (
    AccessibilitySummary,
    LiveTrain,
    NetworkStatusSummary,
    ServiceAlert,
)

router = APIRouter(prefix="/api/v1/network", tags=["network"])


@router.get("/status", response_model=NetworkStatusSummary)
async def network_status(container: AppContainer = Depends(get_container)) -> NetworkStatusSummary:
    return await container.network.get_status()


@router.get("/alerts", response_model=list[ServiceAlert])
async def network_alerts(
    line: str | None = Query(default=None),
    upcoming: bool = Query(default=False),
    limit: int = Query(default=40, ge=1, le=100),
    container: AppContainer = Depends(get_container),
) -> list[ServiceAlert]:
    return await container.network.get_alerts(line=line, include_upcoming=upcoming, limit=limit)


@router.get("/trains", response_model=list[LiveTrain])
async def live_trains(
    line: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> list[LiveTrain]:
    return await container.network.get_live_trains(line=line)


@router.get("/accessibility", response_model=AccessibilitySummary)
async def accessibility_status(
    container: AppContainer = Depends(get_container),
) -> AccessibilitySummary:
    return await container.network.get_accessibility()


@router.get("/shapes")
async def track_shapes(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    return container.network.get_track_shapes_geojson()
