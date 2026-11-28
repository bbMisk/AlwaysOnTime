"""Saved recurring commutes CRUD and live departure summary endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.deps import get_container
from app.container import AppContainer
from app.domain.user import CommuteCreateRequest, CommuteLiveSummary, SavedCommute

router = APIRouter(prefix="/api/v1/commutes", tags=["commutes"])


@router.get("", response_model=list[SavedCommute])
async def list_commutes(
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> list[SavedCommute]:
    user_id = container.auth.get_or_create_user_id(request, response)
    return container.commutes.list_commutes(user_id)


@router.get("/live", response_model=list[CommuteLiveSummary])
async def live_commutes(
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> list[CommuteLiveSummary]:
    user_id = container.auth.get_or_create_user_id(request, response)
    return await container.commutes.get_live_commutes(user_id)


@router.post("", response_model=SavedCommute, status_code=201)
async def create_commute(
    payload: CommuteCreateRequest,
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> SavedCommute:
    user_id = container.auth.get_or_create_user_id(request, response)
    return container.commutes.add_commute(user_id, payload)


@router.delete("/{commute_id}")
async def delete_commute(
    commute_id: int,
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> dict[str, bool]:
    user_id = container.auth.get_or_create_user_id(request, response)
    if not container.commutes.remove_commute(user_id, commute_id):
        raise HTTPException(status_code=404, detail="Commute not found")
    return {"success": True}
