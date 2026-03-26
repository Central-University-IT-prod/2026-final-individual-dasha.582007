from enum import Enum
from typing import Any, Union

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

OptionValue = Union[str, float, bool]


class Role(str, Enum):
    TARGET = "TARGET"
    SECONDARY = "SECONDARY"


class GuardRailsAction(str, Enum):
    ROLLBACK = "ROLLBACK"
    PAUSE = "PAUSE"


class ComparisonOp(str, Enum):
    GT = ">"
    GE = ">="
    LT = "<"
    LE = "<="
    EQ = "=="
    NE = "!="


class OptionCreateScheme(BaseModel):
    key: str = Field(..., max_length=254)
    weight: float = Field(..., ge=0, le=1)
    value: OptionValue = Field(...)
    isControl: bool = Field(...)


class ExperimentMetricCreate(BaseModel):
    metricId: int = Field(...)
    role: Role = Field(...)


class GuardRailCreate(BaseModel):
    metricId: int = Field(...)
    threshold: float = Field(..., ge=0)
    comparison: ComparisonOp = Field(...)
    windowMinutes: int = Field(..., ge=1)
    action: GuardRailsAction = Field(...)


class ExperimentCreateSchema(BaseModel):
    name: str = Field(..., max_length=254)
    hypothesis: str = Field(..., max_length=2000)

    flagId: int = Field(...)
    traffic: float = Field(..., le=1, ge=0)  # [0; 1]
    targetRule: str | None = Field(None)
    domain: str = Field(..., max_length=254)
    priority: int | None = Field(100, ge=1, le=100)

    options: list[OptionCreateScheme]
    metrics: list[ExperimentMetricCreate]
    guardRails: list[GuardRailCreate]

    @model_validator(mode="after")
    def validate_options(self):
        if not self.options:
            raise ValueError("options must not be empty")

        # unique keys
        keys = [o.key.strip() for o in self.options]
        if len(keys) != len(set(keys)):
            raise ValueError("option keys must be unique")

        # sum(weights) == traffic
        total = sum(o.weight for o in self.options)
        if abs(total - self.traffic) > 1e-6:
            raise ValueError(f"sum(options.weight) must be traffic, got {total}")

        # one control option
        controls = sum(1 for o in self.options if o.isControl)
        if controls != 1:
            raise ValueError(f"exactly one option must have isControl=true, got {controls}")

        # one target metric
        targets = sum(1 for m in self.metrics if m.role == Role.TARGET)
        if targets != 1:
            raise ValueError(f"exactly one metric must have role=TARGET, got {targets}")

        # guard rails must not be empty
        if not self.guardRails:
            raise ValueError("guard rails must not be empty")

        # unique metricId for GR
        ids = [g.metricId for g in self.guardRails]
        if len(ids) != len(set(ids)):
            raise ValueError("metricId in guard rails must be unique")

        # metrics must not be empty
        if not self.metrics:
            raise ValueError("metrics must not be empty")

        # unique metricId
        ids = [m.metricId for m in self.metrics]
        if len(ids) != len(set(ids)):
            raise ValueError("metricId in metrics must be unique")

        return self


class Status(str, Enum):
    DRAFT = "DRAFT"
    REVIEW = "REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    ARCHIVED = "ARCHIVED"


class MetricExperimentOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    metricId: int
    metricName: str
    role: str


class GuardRailsExperimentOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    metricId: int
    metricName: str
    threshold: float
    comparison: str
    windowMinutes: int
    action: str


class OptionExperimentOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    weight: float
    value: OptionValue
    isControl: bool


class ExperimentOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str

    hypothesis: str
    startAt: AwareDatetime | None
    endAt: AwareDatetime | None

    creatorId: int
    flagId: int

    status: Status
    approverComment: str | None
    version: int
    traffic: float
    targetRule: str | None = Field(None)
    priority: int | None
    domain: str

    outcome: str | None
    results: Any

    options: list[OptionExperimentOutSchema]
    metrics: list[MetricExperimentOutSchema]
    guardRails: list[GuardRailsExperimentOutSchema]


class ExperimentCreateResponse(BaseModel):
    item: ExperimentOutSchema
    warnings: list[dict] = Field(default_factory=list)


class ExperimentOutSmallSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str

    hypothesis: str
    startAt: AwareDatetime | None
    endAt: AwareDatetime | None

    creatorId: int
    flagId: int

    status: Status
    approverComment: str | None
    version: int
    traffic: float
    domain: str
    targetRule: str | None = Field(None)
    priority: int | None


class ExperimentReturnList(BaseModel):
    items: list[ExperimentOutSmallSchema]
    page: int
    size: int
    total: int


class ExperimentArchivedOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    isActive: bool
    expId: int
    version: int
    name: str
    hypothesis: str
    summary: str
    creatorId: int
    flagKey: str
    outcome: str
    targetMetricId: int
    targetMetricValue: float
    guardRailTriggered: bool
    triggeredMetrics: list[int]
    tags: list[str] | None
    platforms: list[str] | None
    countries: list[str] | None
    targetRule: str | None
    domain: str
    completedAt: AwareDatetime
    config: dict


class ExperimentHistoryOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    isActive: bool
    expId: int
    version: int
    name: str
    hypothesis: str
    creatorId: int
    flagId: int
    status: str
    config: dict
    createdAt: AwareDatetime


class ExperimentHistoryOutListSchema(BaseModel):
    items: list[ExperimentHistoryOutSchema]


class ExperimentArchiveSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    summary: str = Field(..., max_length=2000)
    tags: list[str] | None = Field(None)
    platforms: list[str] | None = Field(None)
    countries: list[str] | None = Field(None)
    links: dict | None = Field(None)
    reason: str = Field(...)


class ExperimentArchiveSmallSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    isActive: bool
    expId: int
    version: int
    name: str
    hypothesis: str
    summary: str
    creatorId: int
    flagKey: str
    outcome: str
    targetMetricId: int
    targetMetricValue: float
    guardRailTriggered: bool
    triggeredMetrics: list[int]
    tags: list[str]
    platforms: list[str]
    countries: list[str]
    targetRule: str | None
    domain: str
    completedAt: AwareDatetime


class ExperimentArchiveOutListSchema(BaseModel):
    items: list[ExperimentArchiveSmallSchema]
    page: int
    size: int
    total: int
