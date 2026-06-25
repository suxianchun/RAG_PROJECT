"""Global exception handlers.

All errors returned through the standard ``ErrorResponse`` envelope so
clients can rely on a consistent shape: ``{error: {code, message, request_id, details}}``.
"""

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from kb_service.schemas.errors import ErrorDetail, ErrorResponse
from kb_service.services.kb_service import KbNotFound

log = logging.getLogger(__name__)


def _error(code: str, message: str, status: int, details: dict[str, Any] | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(
            error=ErrorDetail(
                code=code,
                message=message,
                request_id=str(uuid.uuid4()),
                details=details,
            )
        ).model_dump(),
    )


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(KbNotFound)
    async def _kb_not_found(_: Request, exc: KbNotFound):
        return _error("not_found", str(exc), 404)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # pydantic errors contain ValueError objects in ctx — must jsonable-encode
        return _error(
            "validation_error",
            "request validation failed",
            422,
            details={"errors": jsonable_encoder(exc.errors())},
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled error request_id=%s", request.headers.get("x-request-id"))
        return _error("internal_error", "internal server error", 500)

    # Phase 3: document upload KB 404
    from kb_service.services.document_service import KbNotFoundError as _KbUploadNotFound

    @app.exception_handler(_KbUploadNotFound)
    async def _kb_upload_not_found(_: Request, exc: _KbUploadNotFound):
        return _error("not_found", str(exc), 404)
