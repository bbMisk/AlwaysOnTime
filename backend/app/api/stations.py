"""Station directory, detail profile, and live departure board endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.api.deps import cached_bytes_response, get_container
from app.container import AppContainer
from app.domain.realtime import StationBoard
from app.domain.transit import Station

router = APIRouter(prefix="/api/v1/stations", tags=["stations"])


@router.get("", response_model=list[Station])
async def list_stations(
    request: Request,
    line: str | None = Query(default=None),
    accessible: bool = Query(default=False),
    q: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> Any:
    if not line and not accessible and not q:
        return cached_bytes_response(
            request,
            raw_bytes=container.graph.stations_json_bytes,
            gzip_bytes=container.graph.stations_gzip_bytes,
            etag=container.graph.stations_etag,
        )
    return container.stations.list_stations(line=line, accessible_only=accessible, query=q)


@router.get("/{station_id}")
async def get_station_detail(
    station_id: int,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    detail = await container.stations.get_station_detail(station_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Station not found")
    return detail


@router.get("/{station_id}/arrivals", responses={200: {"model": StationBoard}})
async def get_station_arrivals(
    station_id: int,
    container: AppContainer = Depends(get_container),
) -> Response:
    board = await container.stations.get_departure_board(station_id)
    if board is None:
        raise HTTPException(status_code=404, detail="Station not found")
    return Response(content=board.model_dump_json(), media_type="application/json")
