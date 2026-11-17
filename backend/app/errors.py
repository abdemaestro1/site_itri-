"""Error taxonomy and FastAPI exception handlers.

Every error that reaches the client has the same envelope:

    {"error": {"code": "...", "message": "...", "hint": "...", "details": ...}}

so the frontend can render a precise, human-readable toast for any failure.
"""

from __future__ import annotations

import logging
import traceback
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("dataprep.errors")


class AppError(Exception):
    """Base class for errors that are safe to surface to the client."""

    status_code: int = 400
    code: str = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        details: Any = None,
        status_code: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code

    def payload(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.hint:
            error["hint"] = self.hint
        if self.details is not None:
            error["details"] = self.details
        return {"error": error}

    def to_response(self) -> JSONResponse:
        return JSONResponse(status_code=self.status_code, content=self.payload())


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class PayloadError(AppError):
    """The request body/parameters are syntactically wrong."""

    status_code = 422
    code = "invalid_payload"


class DataError(AppError):
    """The uploaded or referenced data cannot be processed as requested."""

    status_code = 422
    code = "invalid_data"


class UnsupportedFileError(AppError):
    status_code = 415
    code = "unsupported_file"


class FileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"


class ProcessingError(AppError):
    status_code = 500
    code = "processing_failed"


def _http_exception_response(exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict) and "error" in detail:
        return JSONResponse(status_code=exc.status_code, content=detail)
    message = detail if isinstance(detail, str) else "Request failed."
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": f"http_{exc.status_code}", "message": message}},
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach every exception handler to the application instance."""

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error("AppError(%s): %s", exc.code, exc.message, exc_info=True)
        else:
            logger.info("AppError(%s): %s", exc.code, exc.message)
        return exc.to_response()

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = []
        for err in exc.errors():
            location = " -> ".join(str(part) for part in err.get("loc", ()) if part != "body")
            details.append({"field": location or "body", "message": err.get("msg", "Invalid value")})
        first = details[0]["message"] if details else "Invalid request payload."
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_payload",
                    "message": first,
                    "hint": "Check the highlighted fields and try again.",
                    "details": details,
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _http_exception_response(exc)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled error on %s %s\n%s",
            request.method,
            request.url.path,
            traceback.format_exc(),
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected server error occurred.",
                    "hint": "The failure was logged server-side; retry or reduce the dataset size.",
                }
            },
        )
