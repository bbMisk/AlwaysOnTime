"""Health & system readiness endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.container import AppContainer

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(container: AppContainer = Depends(get_container)) -> dict[str, object]:
    return {
        "status": "ok",
        "version": container.settings.app_version,
        "stations": len(container.graph.stations),
        "track_shapes": len(container.graph.track_shapes),
    }
