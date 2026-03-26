from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import Request


def now_dt() -> datetime:
    return datetime.now(UTC)


def base_payload(request: Request) -> dict[str, Any]:
    return {
        "traceId": getattr(request.state, "trace_id", None),
        "timestamp": now_dt(),
        "path": request.url.path,
    }


def api_error(
    request: Request,
    code: str,
    message: str,
    details: Any | None = None,
) -> dict[str, Any]:
    payload = {
        **base_payload(request),
        "error": {
            "code": code,
            "message": message,
            "details": details,
        },
    }
    if details is None:
        payload["error"].pop("details", None)
    return payload


def validation_error(
    request: Request,
    field_errors: list[dict[str, Any]],
    message: str = "Некоторые поля не прошли валидацию",
) -> dict[str, Any]:
    return {
        **base_payload(request),
        "error": {
            "code": "VALIDATION_FAILED",
            "message": message,
            "details": {"fieldErrors": field_errors},
        },
    }


@dataclass(slots=True)
class AppError(Exception):
    code: str
    message: str
    status_code: int = 400
    details: dict[str, Any] | None = None
