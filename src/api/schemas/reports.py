from pydantic import AwareDatetime, BaseModel, Field

from .metrics import MetricResultSchema


class GuardrailLiveResultSchema(BaseModel):
    guardRailId: int
    metricId: int
    metricKey: str

    threshold: float
    comparison: str
    windowMinutes: int
    action: str

    windowFrom: AwareDatetime
    windowTo: AwareDatetime
    actualValue: float | None
    breached: bool


class OptionResultSchema(BaseModel):
    optionId: int
    optionKey: str
    isControl: bool
    metrics: dict[str, MetricResultSchema]


class ReportWindowSchema(BaseModel):
    from_: AwareDatetime = Field(..., alias="from")
    to: AwareDatetime
    bucketMinutes: int | None = None
    granularityMinutes: int | None = None


class AttributionSchema(BaseModel):
    field: str = "isAttributed"
    note: str = "Only attributed events are included"


class ExperimentReportSchema(BaseModel):
    expId: int
    version: int
    window: ReportWindowSchema
    attribution: AttributionSchema
    items: list[OptionResultSchema]


class ExperimentLiveReportSchema(BaseModel):
    expId: int
    version: int
    window: ReportWindowSchema
    attribution: AttributionSchema
    items: list[OptionResultSchema]
    guardrails: list[GuardrailLiveResultSchema] = Field(default_factory=list)


class SegmentWindowSchema(BaseModel):
    start: AwareDatetime
    end: AwareDatetime


class SegmentOptionMetricsSchema(BaseModel):
    optionId: int
    optionKey: str
    isControl: bool
    metrics: dict[str, float | None]


class SegmentReportSchema(BaseModel):
    window: SegmentWindowSchema
    items: list[SegmentOptionMetricsSchema]
    guardrails: list[GuardrailLiveResultSchema] = Field(default_factory=list)


class ExperimentTimelineReportSchema(BaseModel):
    expId: int
    version: int
    window: ReportWindowSchema
    attribution: AttributionSchema
    segmentMinutes: int
    segments: list[SegmentReportSchema]
