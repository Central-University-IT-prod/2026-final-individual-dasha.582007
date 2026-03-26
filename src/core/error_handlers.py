from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

# попытка отловить конкретные исключения
try:
    import asyncpg
except Exception:
    asyncpg = None

from core.error_utils import (
    AppError,
    api_error,
    base_payload,
    validation_error,
)


async def http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
        payload = {
            **base_payload(request),
            "error": {
                "code": exc.detail["code"],
                "message": exc.detail["message"],
                **({"details": exc.detail.get("details")} if "details" in exc.detail else {}),
            },
        }
        if payload["error"].get("details") is None:
            payload["error"].pop("details", None)
        return JSONResponse(status_code=exc.status_code, content=jsonable_encoder(payload))

    if exc.status_code == 415:
        return JSONResponse(
            status_code=400,
            content=jsonable_encoder(api_error(request, "BAD_REQUEST", "Bad request")),
        )

    default_map = {
        400: ("BAD_REQUEST", "Bad request"),
        401: ("UNAUTHORIZED", "Unauthorized"),
        403: ("FORBIDDEN", "Forbidden"),
        404: ("NOT_FOUND", "Not found"),
        423: ("USER_INACTIVE", "User inactive"),
        429: ("TOO_MANY_REQUESTS", "Too many requests"),
        500: ("INTERNAL_SERVER_ERROR", "Internal server error"),
        503: ("SERVICE_UNAVAILABLE", "Service unavailable"),
    }
    code, msg = default_map.get(exc.status_code, ("INTERNAL_SERVER_ERROR", "Internal server error"))
    return JSONResponse(
        status_code=exc.status_code,
        content=jsonable_encoder(api_error(request, code, msg)),
    )


async def request_validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()

    if any(e.get("type") == "json_invalid" for e in errors):
        return JSONResponse(
            status_code=400,
            content=jsonable_encoder(
                api_error(
                    request,
                    "BAD_REQUEST",
                    "Невалидный JSON",
                    details={"hint": "Проверьте запятые/кавычки"},
                )
            ),
        )

    field_errors: list[dict[str, Any]] = []
    for e in errors:
        loc = e.get("loc", [])
        field = ".".join(str(x) for x in loc[1:]) if len(loc) > 1 else "request"
        issue = e.get("msg", "Invalid value")

        item: dict[str, Any] = {"field": field, "issue": issue}

        if "input" in e:
            item["rejectedValue"] = e.get("input")

        field_errors.append(item)

    return JSONResponse(
        status_code=422,
        content=jsonable_encoder(validation_error(request, field_errors)),
    )


async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(
        status_code=exc.status_code,
        content=jsonable_encoder(api_error(request, exc.code, exc.message, details=exc.details)),
    )


async def integrity_error_handler(request: Request, exc: IntegrityError):
    orig = getattr(exc, "orig", None)

    # SQLSTATE codes (Postgres)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)

    status = 400
    code = "DB_INTEGRITY_ERROR"
    msg = "Database constraint violated"

    if sqlstate == "23505":
        status = 409
        code = "UNIQUE_VIOLATION"
        msg = "Resource already exists"
    elif sqlstate == "23503":
        status = 409
        code = "FOREIGN_KEY_VIOLATION"
        msg = "Related resource not found"
    elif sqlstate == "23502":
        status = 400
        code = "NOT_NULL_VIOLATION"
        msg = "Required field is missing"
    elif sqlstate == "23514":
        status = 400
        code = "CHECK_VIOLATION"
        msg = "Invalid value"

    return JSONResponse(
        status_code=status,
        content=jsonable_encoder(api_error(request, code, msg)),
    )


async def unhandled_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content=jsonable_encoder(
            api_error(request, "INTERNAL_SERVER_ERROR", "Internal server error")
        ),
    )
