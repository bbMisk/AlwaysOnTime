"""Route planning, autocomplete search, and reverse geocoding API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.api.deps import get_container
from app.container import AppContainer
from app.domain.routing import LocationSuggestion, RoutePlanRequest, RoutePlanResponse

router = APIRouter(prefix="/api/v1/routes", tags=["routes"])


@router.get("/search", response_model=list[LocationSuggestion])
async def search_locations(
    q: str = Query(default="", max_length=120),
    container: AppContainer = Depends(get_container),
) -> list[LocationSuggestion]:
    if len(q.strip()) < 2:
        return []
    return await container.geocoder.search(q, container.graph.stations, limit=10)


@router.get("/reverse")
async def reverse_geocode(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    container: AppContainer = Depends(get_container),
) -> dict[str, object]:
    display = await container.geocoder.reverse_geocode(lat, lon)
    return {"latitude": lat, "longitude": lon, "display_name": display}


@router.post("/plan", responses={200: {"model": RoutePlanResponse}})
async def plan_route(
    payload: RoutePlanRequest,
    container: AppContainer = Depends(get_container),
) -> Response:
    try:
        result = await container.planner.plan(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=result.model_dump_json(), media_type="application/json")
