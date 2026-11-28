"""FastAPI dependency and zero-overhead pre-compressed / Rust-JSON response helpers."""

from __future__ import annotations

from fastapi import Request, Response

from app.container import AppContainer


def get_container(request: Request) -> AppContainer:
    container: AppContainer = request.app.state.container
    return container


def cached_bytes_response(
    request: Request,
    *,
    raw_bytes: bytes,
    gzip_bytes: bytes,
    etag: str,
    max_age: int = 3600,
) -> Response:
    """Serve immutable pre-serialized bytes with ETag 304 and pre-compressed gzip support."""
    headers = {"Cache-Control": f"public, max-age={max_age}", "ETag": etag, "Vary": "Accept-Encoding"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", "").lower():
        headers["Content-Encoding"] = "gzip"
        return Response(content=gzip_bytes, media_type="application/json", headers=headers)
    return Response(content=raw_bytes, media_type="application/json", headers=headers)
