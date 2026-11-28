"""FastAPI application factory, lifespan management, GZip, caching headers, and SPA mount."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, commutes, favorites, health, network, routes, stations
from app.config import Settings
from app.container import AppContainer

logger = logging.getLogger(__name__)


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

    app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=4)

    if cfg.cors_origins_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Authorization"],
        )

    @app.middleware("http")
    async def security_and_cache_headers(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        if not cfg.aot_allow_compare_iframe:
            response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server error: %s", exc)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    app.include_router(health.router)
    app.include_router(routes.router)
    app.include_router(network.router)
    app.include_router(stations.router)
    app.include_router(favorites.router)
    app.include_router(commutes.router)
    app.include_router(auth.router)

    # Serve compiled React SPA if `frontend/dist` exists
    dist_dir = cfg.frontend_dist_dir.resolve()
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Endpoint not found"}, status_code=404)
        if full_path:
            candidate = (dist_dir / full_path).resolve()
            if candidate.is_relative_to(dist_dir) and candidate.is_file():
                return FileResponse(candidate)
        index_html = dist_dir / "index.html"
        if index_html.is_file():
            return FileResponse(index_html, headers={"Cache-Control": "no-cache"})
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
