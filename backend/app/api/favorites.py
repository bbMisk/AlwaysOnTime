"""Favorites CRUD and personalized live alerts endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.deps import get_container
from app.container import AppContainer
from app.domain.user import (
    FavoriteCreateRequest,
    FavoriteItem,
    FavoriteMutationResponse,
    FavoritesAlertsResponse,
)

router = APIRouter(prefix="/api/v1/favorites", tags=["favorites"])


@router.get("", response_model=list[FavoriteItem])
async def list_favorites(
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> list[FavoriteItem]:
    user_id = container.auth.get_or_create_user_id(request, response)
    return container.favorites.list_favorites(user_id)


@router.post("", response_model=FavoriteMutationResponse, status_code=201)
async def add_favorite(
    payload: FavoriteCreateRequest,
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> FavoriteMutationResponse:
    user_id = container.auth.get_or_create_user_id(request, response)
    try:
        res = container.favorites.add_favorite(
            user_id, station_id=payload.station_id, route_id=payload.route_id
        )
    except ValueError as exc:
        code = 404 if "not found" in str(exc).lower() else 400
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    if res.already_exists:
        response.status_code = 200
    return res


@router.delete("/{favorite_id}")
async def delete_favorite(
    favorite_id: int,
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> dict[str, bool]:
    user_id = container.auth.get_or_create_user_id(request, response)
    if not container.favorites.remove_favorite(user_id, favorite_id):
        raise HTTPException(status_code=404, detail="Favorite not found")
    return {"success": True}


@router.get("/alerts", response_model=FavoritesAlertsResponse)
async def favorite_alerts(
    request: Request,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> FavoritesAlertsResponse:
    user_id = container.auth.get_or_create_user_id(request, response)
    return await container.favorites.get_personalized_alerts(user_id)
