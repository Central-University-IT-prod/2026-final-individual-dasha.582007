import re
from enum import Enum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class Agg(str, Enum):
    sum = "SUM"
    count = "COUNT"
    avg = "AVG"
    p95 = "P95"
    count_distinct_subject = "COUNT_DISTINCT_SUBJECT"
    p99 = "P99"
    min = "MIN"
    max = "MAX"


class InputSchema(BaseModel):
    agg: Agg
    eventKey: str
    valueField: str | None = Field(default=None)

    @model_validator(mode="after")
    def validate_value_field(self):
        needs_value = self.agg in {Agg.sum, Agg.avg, Agg.p95, Agg.p99, Agg.min, Agg.max}
        if needs_value and not self.valueField:
            raise ValueError(f"valueField is required for agg={self.agg}")
        if (not needs_value) and self.valueField is not None:
            raise ValueError(f"valueField must be absent for agg={self.agg}")
        return self


_VAR_RE = re.compile(r"\b[a-zA-Z_][a-zA-Z0-9_]*\b")
_ALLOWED_EXPR_RE = re.compile(r"^[\s0-9a-zA-Z_+\-*/().]+$")


class MetricAggregationSchema(BaseModel):
    inputs: dict[str, InputSchema]
    expr: str

    @model_validator(mode="after")
    def validate_expr(self):
        expr = self.expr.strip()

        if not _ALLOWED_EXPR_RE.match(expr):
            raise ValueError("expr contains forbidden characters")

        vars_used = set(_VAR_RE.findall(expr))
        allowed = set(self.inputs.keys())

        illegal = {v for v in vars_used if v not in allowed}
        if illegal:
            raise ValueError(f"expr uses unknown vars: {sorted(illegal)}")

        return self


class MetricCreateSchema(BaseModel):
    key: str = Field(..., max_length=254)
    aggregation: MetricAggregationSchema


class MetricOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    aggregation: MetricAggregationSchema
    isActive: bool


class MetricOutList(BaseModel):
    items: list[MetricOutSchema]
    page: int
    size: int
    total: int


class MetricPointSchema(BaseModel):
    ts: AwareDatetime
    value: float | None


class MetricResultSchema(BaseModel):
    value: float | None
    series: list[MetricPointSchema] | None = None
