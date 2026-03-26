from typing import Any

from pydantic import BaseModel, Field


class Attrs(BaseModel):
    id: str
    country: str | None = Field(None)
    platform: str | None = Field(None)
    appVersion: str | None = Field(None)
    age: int | None = Field(None)
    subscription: str | None = Field(None)
    role: str | None = Field(None)


class DecideRequest(BaseModel):
    flagKeys: list[str] = Field(min_length=1)
    attrs: Attrs


class DecisionOutSchema(BaseModel):
    decisionId: int | None
    flagKey: str
    value: Any | None
    experimentApplied: bool
    status: str


class DecisionOutListSchema(BaseModel):
    items: list[DecisionOutSchema]
