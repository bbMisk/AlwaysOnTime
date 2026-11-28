"""Live NYC Subway network status, alerts, accessibility, live trains, and GeoJSON shapes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import TypeAdapter

from app.api.deps import cached_bytes_response, get_container
from app.container import AppContainer
from app.domain.realtime import (
    AccessibilitySummary,
    LiveTrain,
    NetworkStatusSummary,
    ServiceAlert,
)

router = APIRouter(prefix="/api/v1/network", tags=["network"])
_ALERTS_ADAPTER: TypeAdapter[list[ServiceAlert]] = TypeAdapter(list[ServiceAlert])


@router.get("/status", responses={200: {"model": NetworkStatusSummary}})
async def network_status(container: AppContainer = Depends(get_container)) -> Response:
    summary = await container.network.get_status()
    return Response(
        content=summary.model_dump_json(),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=15"},
    )


@router.get("/alerts", responses={200: {"model": list[ServiceAlert]}})
async def network_alerts(
    line: str | None = Query(default=None),
    upcoming: bool = Query(default=False),
    limit: int = Query(default=40, ge=1, le=100),
    container: AppContainer = Depends(get_container),
) -> Response:
    alerts = await container.network.get_alerts(line=line, include_upcoming=upcoming, limit=limit)
    return Response(
        content=_ALERTS_ADAPTER.dump_json(alerts),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=15"},
    )


@router.get("/trains", responses={200: {"model": list[LiveTrain]}})
async def live_trains(
    line: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> Response:
    payload = await container.network.get_live_trains_json(line=line)
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=10"},
    )


@router.get("/accessibility", responses={200: {"model": AccessibilitySummary}})
async def accessibility_status(container: AppContainer = Depends(get_container)) -> Response:
    acc = await container.network.get_accessibility()
    return Response(
        content=acc.model_dump_json(),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=30"},
    )


@router.get("/shapes")
async def track_shapes(
    request: Request,
    container: AppContainer = Depends(get_container),
) -> Response:
    return cached_bytes_response(
        request,
        raw_bytes=container.graph.shapes_json_bytes,
        gzip_bytes=container.graph.shapes_gzip_bytes,
        etag=container.graph.shapes_etag,
    )
