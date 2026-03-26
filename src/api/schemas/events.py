from enum import Enum
from typing import Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Category(str, Enum):
    EXPOSURE = "EXPOSURE"
    CONVERSION = "CONVERSION"
    QUALITY = "QUALITY"
    PERFORMANCE = "PERFORMANCE"
    CUSTOM = "CUSTOM"
    ERROR = "ERROR"


class Status(str, Enum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class FieldType(str, Enum):
    STRING = "STRING"
    INT = "INT"
    FLOAT = "FLOAT"
    BOOL = "BOOL"
    DATETIME = "DATETIME"


class RequiredField(BaseModel):
    name: str
    type: FieldType


class EventCreateSchema(BaseModel):
    key: str = Field(..., max_length=254)
    description: str = Field(..., max_length=1000)
    category: Category = Field(...)
    requiresExposure: bool = Field(...)
    status: Status | None = Field(default=Status.ACTIVE)

    requiredFields: list[RequiredField] = Field(default_factory=list)


class EventOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    description: str
    category: str
    requiresExposure: bool
    status: str
    requiredFields: Optional[list[RequiredField]]


class EventOutListSchema(BaseModel):
    items: list[EventOutSchema]
    page: int
    size: int
    total: int


class EventRegisterSchema(BaseModel):
    eventId: str = Field(...)
    decisionId: int = Field(...)
    eventKey: str = Field(...)
    props: dict | None = Field(None)
    occurredAt: AwareDatetime


class EventRegisterListSchema(BaseModel):
    items: list[EventRegisterSchema]


class EventItemError(BaseModel):
    index: int
    code: str
    message: str


class EventIngestResponse(BaseModel):
    accepted: int
    duplicates: int
    rejected: int
    errors: list[EventItemError] = []
