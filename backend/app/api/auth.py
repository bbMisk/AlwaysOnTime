"""Hardened authentication endpoints (strict Firebase verification + signed guest sessions)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.deps import get_container
from app.container import AppContainer
from app.domain.user import AuthLoginRequest, AuthStatusResponse

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/status", response_model=AuthStatusResponse)
async def auth_status(
    request: Request,
    container: AppContainer = Depends(get_container),
) -> AuthStatusResponse:
    return container.auth.get_status(request)


@router.post("/login", response_model=AuthStatusResponse)
async def auth_login(
    payload: AuthLoginRequest,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> AuthStatusResponse:
    if not container.auth.firebase_enabled:
        raise HTTPException(
            status_code=503, detail="Firebase authentication is not configured on this server"
        )
    user = container.auth.verify_firebase_token(payload.token)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired authentication token")

    container.auth.write_session(
        response,
        {
            "user_id": user.id,
            "provider": "firebase",
            "email": user.email,
            "name": user.name,
            "picture": user.picture,
        },
    )
    return AuthStatusResponse(authenticated=True, provider="firebase", user=user)


@router.post("/logout")
async def auth_logout(
    response: Response,
    container: AppContainer = Depends(get_container),
) -> dict[str, bool]:
    container.auth.clear_session(response)
    return {"success": True}
