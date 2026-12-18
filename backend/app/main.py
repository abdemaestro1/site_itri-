"""Data Cleaner — FastAPI application.

Run locally::

    .venv/bin/uvicorn app.main:app --reload --port 8000 --app-dir backend

In production the same process can also serve the built React frontend from
``frontend/dist`` (SPA fallback included). With Docker the UI is served by
Nginx instead, so the container runs with ``SERVE_FRONTEND=false``.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__
from .config import FRONTEND_DIST, settings
from .errors import FileTooLargeError, register_exception_handlers
from .routers import analysis, dataset, execution, features
from .schemas import HealthResponse

# --------------------------------------------------------------------------- #
# Production logging — the level comes from LOG_LEVEL (.env / docker-compose).
# Everything goes to stdout so Docker or any log collector can read it without
# a log file living inside the container.
# --------------------------------------------------------------------------- #
_LOG_LEVEL = getattr(logging, settings.log_level.upper(), logging.INFO)
logging.basicConfig(
    level=_LOG_LEVEL,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
# Keep third-party upload chatter out of the production logs.
logging.getLogger("multipart").setLevel(logging.WARNING)
logger = logging.getLogger("dataprep")

app = FastAPI(
    title="Data Cleaner API",
    version=__version__,
    description=(
        "Enterprise-grade data preprocessing & cleaning API: import, EDA, "
        "anomaly analysis, leakage-safe pipeline execution and reporting."
    ),
    # Set ENABLE_DOCS=false to hide Swagger/ReDoc on a public deployment.
    docs_url="/api/docs" if settings.enable_docs else None,
    redoc_url="/api/redoc" if settings.enable_docs else None,
    openapi_url="/api/openapi.json" if settings.enable_docs else None,
)


# --------------------------------------------------------------------------- #
# Body-size guard
#
# Starlette buffers the request body before the route handler runs, so by the
# time the dataset router checks the file size the bytes are already in memory.
# This middleware refuses the request at the ASGI boundary as soon as the
# declared Content-Length exceeds MAX_UPLOAD_MB — oversized uploads never reach
# a worker.
# --------------------------------------------------------------------------- #
class BodySizeLimitMiddleware:
    """Reject requests whose declared body size exceeds the configured limit."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            content_length = next(
                (
                    value
                    for key, value in scope.get("headers", ())
                    if key == b"content-length"
                ),
                b"",
            )
            if content_length.isdigit() and int(content_length) > self.max_bytes:
                error = FileTooLargeError(
                    f"The request body exceeds the {settings.max_upload_mb} MB upload limit.",
                    hint="Split the dataset into smaller files before uploading.",
                )
                await JSONResponse(status_code=413, content=error.payload())(
                    scope, receive, send
                )
                return
        await self.app(scope, receive, send)


# Registered before CORS so that CORSMiddleware ends up outermost and decorates
# every response — including this 413 — with the proper CORS headers.
app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_upload_bytes)

# --------------------------------------------------------------------------- #
# Restrictive CORS — only the origins listed in ALLOWED_ORIGINS (environment
# variable) may call this API from a browser; a wildcard is rejected whenever
# APP_ENV=production. Same-origin deployments behind the Nginx /api proxy never
# trigger CORS at all.
# --------------------------------------------------------------------------- #
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type"],
)

register_exception_handlers(app)

app.include_router(dataset.router)
app.include_router(analysis.router)
app.include_router(execution.router)
app.include_router(features.router)


@app.get("/health", tags=["system"])
def healthz() -> dict[str, str]:
    """Liveness probe for the Docker HEALTHCHECK / a load balancer.

    Deliberately minimal: no imports, no I/O — it must answer even while the
    scientific stack is still warming up.
    """
    return {"status": "ok"}


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    """Liveness probe + library versions."""
    import numpy
    import pandas
    import sklearn

    return HealthResponse(
        status="ok",
        version=__version__,
        pandas=pandas.__version__,
        sklearn=sklearn.__version__,
    )


@app.get("/api/system", tags=["system"])
def system_info() -> dict:
    """Server limits and session-store statistics (handy for the UI footer)."""
    from .store import store

    return {
        "version": __version__,
        "limits": {
            "max_upload_mb": settings.max_upload_mb,
            "max_rows": settings.max_rows,
            "max_columns": settings.max_columns,
            "preview_rows": settings.preview_rows,
            "test_size": settings.test_size,
        },
        "sessions": store.stats(),
        "frontend_built": (FRONTEND_DIST / "index.html").exists(),
    }


# --------------------------------------------------------------------------- #
# Static frontend (production): Vite's build output with SPA fallback
# --------------------------------------------------------------------------- #
def _mount_frontend() -> None:
    index_file = FRONTEND_DIST / "index.html"
    if not settings.serve_frontend:
        logger.info("Frontend serving disabled (SERVE_FRONTEND=false) — API-only mode.")
        return
    if not index_file.exists():
        logger.info("Frontend not mounted (dist/index.html missing) — API-only mode.")
        return

    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    root = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):  # noqa: ANN202 - response_model must stay disabled here
        # Unknown API routes must stay JSON404s, never the HTML shell.
        if full_path.startswith("api/"):
            return JSONResponse(
                status_code=404,
                content={
                    "error": {
                        "code": "not_found",
                        "message": f"Unknown API route `/api/{full_path[4:]}`.",
                        "hint": "Check /api/docs for the available endpoints.",
                    }
                },
            )
        if full_path:
            candidate = (FRONTEND_DIST / full_path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index_file)

    logger.info("Frontend mounted from %s", FRONTEND_DIST)


_mount_frontend()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    # PORT and LOG_LEVEL come from the environment (.env / docker-compose.yml).
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=settings.app_env != "production",
        log_level=settings.log_level,
    )
