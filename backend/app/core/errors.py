"""Consistent application error models and FastAPI exception handlers."""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("s5.errors")


def _problem_payload(
    *,
    status_code: int,
    title: str,
    detail: Any,
    instance: str,
) -> dict[str, Any]:
    return {
        "type": "about:blank",
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers returning RFC 7807 Problem Details."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_problem_payload(
                status_code=exc.status_code,
                title="HTTP Error",
                detail=exc.detail,
                instance=str(request.url.path),
            ),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_problem_payload(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                title="Request Validation Error",
                detail=exc.errors(),
                instance=str(request.url.path),
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application exception", exc_info=exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_problem_payload(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                title="Internal Server Error",
                detail="An unexpected internal error occurred.",
                instance=str(request.url.path),
            ),
        )
