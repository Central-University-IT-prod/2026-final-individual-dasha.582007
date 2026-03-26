from enum import Enum

from pydantic import BaseModel, Field


class Status(str, Enum):
    REVIEW = "REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    ARCHIVED = "ARCHIVED"


class StatusToAct(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    DRAFT = "DRAFT"


class ApproveExperimentSchema(BaseModel):
    expId: int = Field(...)
    status: StatusToAct = Field(...)
    comment: str | None = Field(default=None, max_length=2000)
