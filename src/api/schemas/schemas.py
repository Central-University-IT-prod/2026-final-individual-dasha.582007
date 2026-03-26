from __future__ import annotations

from typing import Any

from pydantic import AwareDatetime, BaseModel


class FieldError(BaseModel):
    field: str
    issue: str
    rejectedValue: Any = None


class FieldDetails(BaseModel):
    fieldErrors: list[FieldError] | None = None


class ValError(BaseModel):
    code: str
    message: str
    details: FieldDetails | None = None


class ValidationErrorResponse(BaseModel):
    traceId: str
    timestamp: AwareDatetime
    path: str
    error: ValError


class ApiError(BaseModel):
    code: str
    message: str


class ApiErrorResponse(BaseModel):
    traceId: str
    timestamp: AwareDatetime
    path: str
    error: ApiError


class JWTResult(BaseModel):
    id: int
    role: str
