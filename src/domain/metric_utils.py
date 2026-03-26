import ast
import operator
from datetime import timedelta

from pydantic import AwareDatetime
from sqlalchemy import Float, and_, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.metrics import MetricPointSchema
from models.models import DecisionsModel, EventsModel

# калькулятор готовых чисел от SQL
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


class ExprEvalError(Exception):
    pass


def safe_eval_expr(expr: str, values: dict[str, float | None]) -> float | None:
    try:
        node = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ExprEvalError("invalid expr") from e

    def _eval(n) -> float | None:
        if isinstance(n, ast.Expression):
            return _eval(n.body)

        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)

        if isinstance(n, ast.Name):
            if n.id not in values:
                raise ExprEvalError(f"unknown var: {n.id}")
            v = values[n.id]
            return None if v is None else float(v)

        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            operand = _eval(n.operand)
            if operand is None:
                return None
            return OPS[type(n.op)](operand)

        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            left = _eval(n.left)
            right = _eval(n.right)

            # если какая-то часть не определена — всё выражение не определено
            if left is None or right is None:
                return None

            if isinstance(n.op, ast.Div) and right == 0:
                return None

            return OPS[type(n.op)](left, right)

        raise ExprEvalError("unsupported expr")

    result = _eval(node)
    return None if result is None else float(result)


# получаем inputs
async def compute_input_value(
    db: AsyncSession,
    *,
    exp_id: int,
    exp_version: int,
    option_id: int | None,
    occurred_from,
    occurred_to,
    spec: dict,
) -> float:
    agg = spec["agg"]
    event_key = spec["eventKey"]

    where = [
        EventsModel.expId == exp_id,
        EventsModel.expVersion == exp_version,
        EventsModel.occurredAt >= occurred_from,
        EventsModel.occurredAt < occurred_to,
        EventsModel.eventKey == event_key,
        EventsModel.isAttributed == True,
    ]
    if option_id is not None:
        where.append(EventsModel.optionId == option_id)

    if agg == "COUNT":
        q = select(func.count()).where(and_(*where))
        return float(await db.scalar(q) or 0)

    if agg == "COUNT_DISTINCT_SUBJECT":
        q = (
            select(func.count(func.distinct(DecisionsModel.userId)))
            .select_from(EventsModel)
            .join(DecisionsModel, DecisionsModel.id == EventsModel.decisionId)
            .where(and_(*where))
        )
        return float(await db.scalar(q) or 0)

    # для числовых агрегаций
    value_field = spec.get("valueField")
    # props ->> valueField -> float
    value_expr = cast(EventsModel.props[value_field].astext, Float)

    if agg == "SUM":
        q = select(func.coalesce(func.sum(value_expr), 0.0)).where(and_(*where))
        return float(await db.scalar(q) or 0.0)

    if agg == "AVG":
        q = select(func.avg(value_expr)).where(and_(*where))
        v = await db.scalar(q)
        return float(v) if v is not None else 0.0

    if agg == "MIN":
        q = select(func.min(value_expr)).where(and_(*where))
        v = await db.scalar(q)
        return float(v) if v is not None else 0.0

    if agg == "MAX":
        q = select(func.max(value_expr)).where(and_(*where))
        v = await db.scalar(q)
        return float(v) if v is not None else 0.0

    if agg == "P95":
        q = select(func.percentile_cont(0.95).within_group(value_expr)).where(and_(*where))
        v = await db.scalar(q)
        return float(v) if v is not None else 0.0

    if agg == "P99":
        q = select(func.percentile_cont(0.99).within_group(value_expr)).where(and_(*where))
        v = await db.scalar(q)
        return float(v) if v is not None else 0.0

    raise ValueError(f"unknown agg: {agg}")


async def compute_metric_value(
    db: AsyncSession,
    *,
    aggregation: dict,
    exp_id: int,
    exp_version: int,
    option_id: int | None,
    occurred_from: AwareDatetime,
    occurred_to: AwareDatetime,
) -> float | None:
    inputs = aggregation["inputs"]
    expr = aggregation["expr"]

    values: dict[str, float] = {}

    for var_name, spec in inputs.items():
        if hasattr(spec, "model_dump"):
            spec = spec.model_dump()

        values[var_name] = await compute_input_value(
            db,
            exp_id=exp_id,
            exp_version=exp_version,
            option_id=option_id,
            occurred_from=occurred_from,
            occurred_to=occurred_to,
            spec=spec,
        )

    return safe_eval_expr(expr, values)


def iter_buckets(start: AwareDatetime, end: AwareDatetime, bucket_minutes: int):
    step = timedelta(minutes=bucket_minutes)
    cur = start
    while cur < end:
        nxt = min(cur + step, end)
        yield cur, nxt
        cur = nxt


async def compute_metric_series(
    db: AsyncSession,
    *,
    aggregation: dict,
    exp_id: int,
    exp_version: int,
    option_id: int,
    occurred_from: AwareDatetime,
    occurred_to: AwareDatetime,
    bucket_minutes: int,
) -> list[MetricPointSchema]:
    points: list[MetricPointSchema] = []
    for b_from, b_to in iter_buckets(occurred_from, occurred_to, bucket_minutes):
        v = await compute_metric_value(
            db,
            aggregation=aggregation,
            exp_id=exp_id,
            exp_version=exp_version,
            option_id=option_id,
            occurred_from=b_from,
            occurred_to=b_to,
        )
        points.append(MetricPointSchema(ts=b_from, value=v))
    return points


def compare(op: str, actual: float, threshold: float) -> bool:
    if op == ">":
        return actual > threshold
    if op == ">=":
        return actual >= threshold
    if op == "<":
        return actual < threshold
    if op == "<=":
        return actual <= threshold
    if op == "==":
        return actual == threshold
    if op == "!=":
        return actual != threshold
    raise ValueError(f"Unknown comparison: {op}")
