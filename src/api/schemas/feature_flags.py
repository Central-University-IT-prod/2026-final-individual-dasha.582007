from datetime import datetime
from enum import Enum
from typing import Any, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FlagType(str, Enum):
    STRING = "string"
    NUMBER = "number"
    BOOL = "bool"


FlagValue = Union[str, float, int, bool]


def validate_default_value(flag_type: str, value: Any) -> None:
    if flag_type == "string" and not isinstance(value, str):
        raise ValueError
    if flag_type == "bool" and not isinstance(value, bool):
        raise ValueError
    if flag_type == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
        raise ValueError


class FeatureFlagCreateSchema(BaseModel):
    key: str = Field(..., max_length=254)
    isActive: bool = Field(...)
    defaultValue: FlagValue
    type: FlagType
    description: str = Field(..., max_length=1000)
    meta: dict[str, Any] | None = Field(None)

    @model_validator(mode="after")
    def validate_type_value(self):
        t = self.type
        v = self.defaultValue

        if t == FlagType.STRING:
            if not isinstance(v, str):
                raise ValueError("defaultValue must be string when type=string")

        elif t == FlagType.BOOL:
            if not isinstance(v, bool):
                raise ValueError("defaultValue must be bool when type=bool")

        elif t == FlagType.NUMBER:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError("defaultValue must be number when type=number")

        return self


class FeatureFlagOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    isActive: bool
    key: str
    defaultValue: FlagValue
    type: FlagType
    description: str
    meta: dict[str, Any] | None
    creatorId: int
    createdAt: datetime


class FeatureFlagOutList(BaseModel):
    items: list[FeatureFlagOutSchema]
    page: int
    size: int
    total: int


class FeatureFlagPutSchema(BaseModel):
    defaultValue: FlagValue
