from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.experiments import (
    ExperimentOutSchema,
    GuardRailsExperimentOutSchema,
    MetricExperimentOutSchema,
    OptionExperimentOutSchema,
)
from models.models import (
    ExperimentMetricModel,
    ExperimentModel,
    GuardRailModel,
    MetricsCatalogueModel,
    OptionModel,
)


async def build_experiment_out(db: AsyncSession, exp_id: int) -> ExperimentOutSchema:
    exp = (
        await db.execute(select(ExperimentModel).where(ExperimentModel.id == exp_id))
    ).scalar_one()

    options = (
        (
            await db.execute(
                select(OptionModel)
                .where(OptionModel.experimentId == exp_id)
                .order_by(OptionModel.id)
            )
        )
        .scalars()
        .all()
    )

    metrics_rows = (
        await db.execute(
            select(
                ExperimentMetricModel.metricId,
                MetricsCatalogueModel.key.label("metricName"),
                ExperimentMetricModel.role.label("role"),
            )
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == ExperimentMetricModel.metricId,
            )
            .where(ExperimentMetricModel.experimentId == exp_id)
            .order_by(ExperimentMetricModel.id)
        )
    ).all()

    guard_rows = (
        await db.execute(
            select(
                GuardRailModel.metricId,
                MetricsCatalogueModel.key.label("metricName"),
                GuardRailModel.threshold,
                GuardRailModel.comparison,
                GuardRailModel.windowMinutes,
                GuardRailModel.action,
            )
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == GuardRailModel.metricId,
            )
            .where(GuardRailModel.experimentId == exp_id)
            .order_by(GuardRailModel.id)
        )
    ).all()

    return ExperimentOutSchema(
        id=exp.id,
        name=exp.name,
        hypothesis=exp.hypothesis,
        startAt=exp.startAt,
        endAt=exp.endAt,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=exp.status,
        approverComment=exp.approverComment,
        version=exp.version,
        traffic=exp.traffic,
        targetRule=exp.targetRule,
        priority=getattr(exp, "priority", None),
        domain=exp.domain,
        outcome=exp.outcome,
        results=exp.results,
        options=[OptionExperimentOutSchema.model_validate(o) for o in options],
        metrics=[
            MetricExperimentOutSchema(
                metricId=r.metricId,
                metricName=r.metricName,
                role=r.role,
            )
            for r in metrics_rows
        ],
        guardRails=[
            GuardRailsExperimentOutSchema(
                metricId=r.metricId,
                metricName=r.metricName,
                threshold=r.threshold,
                comparison=r.comparison,
                windowMinutes=r.windowMinutes,
                action=r.action,
            )
            for r in guard_rows
        ],
    )


async def ensure_metrics_exist(metric_ids: set[int], db: AsyncSession):
    if not metric_ids:
        return

    rows = await db.execute(
        select(MetricsCatalogueModel.id).where(
            MetricsCatalogueModel.id.in_(metric_ids),
            MetricsCatalogueModel.isActive.is_(True),
        )
    )
    found = set(rows.scalars().all())
    missing = sorted(metric_ids - found)

    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "Some metricId do not exist or inactive in metrics catalogue",
                "details": {"missingMetricIds": missing},
            },
        )


def json_safe(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat().replace("+00:00", "Z")
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_safe(x) for x in obj]
    if isinstance(obj, tuple):
        return [json_safe(x) for x in obj]
    return obj
