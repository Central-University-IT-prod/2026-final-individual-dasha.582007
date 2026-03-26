from typing import Any

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str = Field(
        ...,
        description="Машиночитаемый код ошибки (используется клиентом для обработки).",
        examples=["INVALID_CREDENTIALS", "NOT_READY", "FORBIDDEN"],
    )
    message: str = Field(
        ...,
        description="Человекочитаемое описание ошибки.",
        examples=["Invalid email or password"],
    )
    details: Any | None = Field(
        None,
        description="Дополнительные детали ошибки (если применимо). "
        "Может быть объектом, списком или строкой.",
        examples=[{"field": "password", "reason": "too short"}],
    )


class ApiErrorResponse(BaseModel):
    traceId: str = Field(
        ...,
        description="Уникальный идентификатор запроса (из base_payload).",
        examples=["c1f9e4c4-6e8f-4f2a-8c91-2f8d9e1b7a11"],
    )
    timestamp: str = Field(
        ...,
        description="Время обработки запроса (ISO 8601).",
        examples=["2026-02-23T19:10:25Z"],
    )
    error: ErrorBody
