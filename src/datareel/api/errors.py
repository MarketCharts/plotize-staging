"""Stable structured error responses for the Plotize API."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorDetail(BaseModel):
    """One machine-readable field-level error."""

    path: list[str | int]
    code: str
    message: str


class ProblemResponse(BaseModel):
    """RFC 9457-inspired public API error envelope."""

    type: str
    title: str
    status: int
    code: str
    detail: str
    request_id: str
    errors: list[ErrorDetail] = Field(default_factory=list)


class DataReelApiError(Exception):
    """Expected API failure with a stable public error code."""

    def __init__(
        self,
        *,
        status: int,
        code: str,
        title: str,
        detail: str,
        errors: list[ErrorDetail] | None = None,
    ) -> None:
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.errors = errors or []


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def _response(problem: ProblemResponse) -> JSONResponse:
    return JSONResponse(
        status_code=problem.status,
        content=problem.model_dump(),
        media_type="application/problem+json",
    )


def _problem(
    request: Request,
    *,
    status: int,
    code: str,
    title: str,
    detail: str,
    errors: list[ErrorDetail] | None = None,
) -> ProblemResponse:
    return ProblemResponse(
        type=f"https://api.datareel.local/problems/{code}",
        title=title,
        status=status,
        code=code,
        detail=detail,
        request_id=_request_id(request),
        errors=errors or [],
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register public error handlers without exposing internal exception text."""

    @app.exception_handler(DataReelApiError)
    async def handle_datareel_api_error(
        request: Request, exception: DataReelApiError
    ) -> JSONResponse:
        return _response(
            _problem(
                request,
                status=exception.status,
                code=exception.code,
                title=exception.title,
                detail=exception.detail,
                errors=exception.errors,
            )
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        request: Request, exception: RequestValidationError
    ) -> JSONResponse:
        errors = [
            ErrorDetail(
                path=list(error["loc"]),
                code=str(error["type"]),
                message=str(error["msg"]),
            )
            for error in exception.errors()
        ]
        return _response(
            _problem(
                request,
                status=422,
                code="validation_failed",
                title="Validation failed",
                detail="One or more fields are invalid.",
                errors=errors,
            )
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request, exception: StarletteHTTPException
    ) -> JSONResponse:
        code = "not_found" if exception.status_code == 404 else "http_error"
        return _response(
            _problem(
                request,
                status=exception.status_code,
                code=code,
                title="Resource not found" if code == "not_found" else "Request failed",
                detail=str(exception.detail),
            )
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _: Exception) -> JSONResponse:
        return _response(
            _problem(
                request,
                status=500,
                code="internal_error",
                title="Internal server error",
                detail="The request could not be completed.",
            )
        )
