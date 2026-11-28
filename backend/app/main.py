"""FastAPI application factory, lifespan management, security headers, and SPA static mount."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, favorites, health, network, routes, stations
from app.config import Settings
from app.container import AppContainer


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    logging.basicConfig(
        level=getattr(logging, cfg.aot_log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        container = AppContainer(cfg)
        application.state.container = container
        try:
            yield
        finally:
            await container.aclose()

    app = FastAPI(
        title="AlwaysOnTime API",
        version=cfg.app_version,
        description="Real-time NYC Subway reliability & Leave-By route planner",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    if cfg.cors_origins_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Authorization"],
        )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        if not cfg.aot_allow_compare_iframe:
            response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    app.include_router(health.router)
    app.include_router(routes.router)
    app.include_router(network.router)
    app.include_router(stations.router)
    app.include_router(favorites.router)
    app.include_router(auth.router)

    # Serve compiled React SPA if `frontend/dist` exists
    dist_dir = cfg.frontend_dist_dir
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Endpoint not found"}, status_code=404)
        index_html = dist_dir / "index.html"
        if index_html.is_file():
            return FileResponse(index_html)
        return JSONResponse(
            {
                "service": "AlwaysOnTime API",
                "version": cfg.app_version,
                "docs": "/api/docs",
                "hint": "Run `npm run build` in frontend/ or open the Vite dev server on :5173.",
            }
        )

    return app


app = create_app()
