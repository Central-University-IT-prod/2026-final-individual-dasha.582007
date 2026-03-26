from datetime import timedelta
from math import ceil

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.openapi import ApiErrorResponse
from api.schemas.reports import (
    AttributionSchema,
    ExperimentLiveReportSchema,
    ExperimentTimelineReportSchema,
    GuardrailLiveResultSchema,
    MetricResultSchema,
    OptionResultSchema,
    ReportWindowSchema,
    SegmentOptionMetricsSchema,
    SegmentReportSchema,
    SegmentWindowSchema,
)
from api.schemas.schemas import JWTResult
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from domain.metric_utils import compare, compute_metric_value, iter_buckets
from models.models import (
    ExperimentMetricModel,
    ExperimentModel,
    GuardRailModel,
    MetricsCatalogueModel,
    OptionModel,
)

router = APIRouter(prefix="/api/v1/report", tags=["Experiments reports"])

MAX_SEGMENTS = 300


@router.get(
    "/{exp_id}/report/live",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentLiveReportSchema,
    response_model_exclude_none=True,
    summary="Get live report for experiment",
    description=(
        "Получение отчета по эксперименту в заданном временном отрезке\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_experiment_live_report(
    exp_id: int,
    from_: AwareDatetime = Query(..., alias="from"),
    to: AwareDatetime = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: JWTResult = Depends(get_current_user),
):
    user_not_allowed(current_user)

    exp = await db.scalar(select(ExperimentModel).where(ExperimentModel.id == exp_id))
    if not exp:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    if not (from_ < to):
        raise HTTPException(
            status_code=400,
            detail={"code": "VALIDATION_ERROR", "message": "`from` must be < `to`"},
        )

    # options
    options = (
        (await db.execute(select(OptionModel).where(OptionModel.experimentId == exp_id)))
        .scalars()
        .all()
    )

    # experiment metrics
    exp_metrics = (
        await db.execute(
            select(ExperimentMetricModel, MetricsCatalogueModel)
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == ExperimentMetricModel.metricId,
            )
            .where(ExperimentMetricModel.experimentId == exp_id)
        )
    ).all()

    metrics = [{"key": m.key, "aggregation": m.aggregation} for _, m in exp_metrics]

    items: list[OptionResultSchema] = []
    for opt in options:
        metrics_out: dict[str, MetricResultSchema] = {}

        for m in metrics:
            total_value = await compute_metric_value(
                db,
                aggregation=m["aggregation"],
                exp_id=exp_id,
                exp_version=exp.version,
                option_id=opt.id,
                occurred_from=from_,
                occurred_to=to,
            )

            # НИКАКИХ series и bucketMinutes
            metrics_out[m["key"]] = MetricResultSchema(value=total_value)

        items.append(
            OptionResultSchema(
                optionId=opt.id,
                optionKey=opt.key,
                isControl=opt.isControl,
                metrics=metrics_out,
            )
        )

    # guardrails (как было)
    gr_rows = (
        await db.execute(
            select(GuardRailModel, MetricsCatalogueModel)
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == GuardRailModel.metricId,
            )
            .where(GuardRailModel.experimentId == exp_id)
        )
    ).all()

    guardrails: list[GuardrailLiveResultSchema] = []
    for gr, metric in gr_rows:
        gr_to = to
        gr_from = max(from_, gr_to - timedelta(minutes=gr.windowMinutes))

        actual_value = await compute_metric_value(
            db,
            aggregation=metric.aggregation,
            exp_id=exp_id,
            exp_version=exp.version,
            option_id=None,
            occurred_from=gr_from,
            occurred_to=gr_to,
        )

        breached = False
        if actual_value is not None:
            if gr.comparison == ">":
                breached = actual_value > gr.threshold
            elif gr.comparison == ">=":
                breached = actual_value >= gr.threshold
            elif gr.comparison == "<":
                breached = actual_value < gr.threshold
            elif gr.comparison == "<=":
                breached = actual_value <= gr.threshold
            elif gr.comparison == "==":
                breached = actual_value == gr.threshold
            elif gr.comparison == "!=":
                breached = actual_value != gr.threshold
            else:
                raise HTTPException(
                    status_code=500,
                    detail={
                        "code": "INTERNAL_ERROR",
                        "message": f"Unknown guardrail comparison: {gr.comparison}",
                    },
                )

        guardrails.append(
            GuardrailLiveResultSchema(
                guardRailId=gr.id,
                metricId=gr.metricId,
                metricKey=metric.key,
                threshold=gr.threshold,
                comparison=gr.comparison,
                windowMinutes=gr.windowMinutes,
                action=gr.action,
                windowFrom=gr_from,
                windowTo=gr_to,
                actualValue=actual_value,
                breached=breached,
            )
        )

    return ExperimentLiveReportSchema(
        expId=exp_id,
        version=exp.version,
        window=ReportWindowSchema.model_validate({"from": from_, "to": to}),
        attribution=AttributionSchema(),
        items=items,
        guardrails=guardrails,
    )


@router.get(
    "/{exp_id}/report/timeline",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentTimelineReportSchema,
    response_model_exclude_none=True,
    summary="Get timeline report",
    description=(
        "Получение отчета по эксперименту в заданном временном отрезке с бакетами.\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_experiment_timeline_report(
    exp_id: int,
    from_: AwareDatetime = Query(..., alias="from"),
    to: AwareDatetime = Query(...),
    segmentMinutes: int = Query(60, ge=1, le=10080),
    db: AsyncSession = Depends(get_db),
    current_user: JWTResult = Depends(get_current_user),
):
    user_not_allowed(current_user)

    exp = await db.scalar(select(ExperimentModel).where(ExperimentModel.id == exp_id))
    if not exp:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    if not (from_ < to):
        raise HTTPException(
            status_code=400,
            detail={"code": "VALIDATION_ERROR", "message": "`from` must be < `to`"},
        )

    total_seconds = (to - from_).total_seconds()
    segment_seconds = segmentMinutes * 60

    if segment_seconds <= 0:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "segmentMinutes must be > 0",
            },
        )

    segments_count = int(ceil(total_seconds / segment_seconds))

    if segments_count > MAX_SEGMENTS:
        min_segment = int(ceil(total_seconds / (MAX_SEGMENTS * 60)))  # в минутах
        raise HTTPException(
            status_code=400,
            detail={
                "code": "TOO_MANY_SEGMENTS",
                "message": "Requested time range produces too many segments",
                "details": {
                    "maxSegments": MAX_SEGMENTS,
                    "segments": segments_count,
                    "segmentMinutes": segmentMinutes,
                    "suggestedMinSegmentMinutes": max(1, min_segment),
                },
            },
        )

    # options
    options = (
        (await db.execute(select(OptionModel).where(OptionModel.experimentId == exp_id)))
        .scalars()
        .all()
    )

    # experiment metrics
    exp_metrics = (
        await db.execute(
            select(ExperimentMetricModel, MetricsCatalogueModel)
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == ExperimentMetricModel.metricId,
            )
            .where(ExperimentMetricModel.experimentId == exp_id)
        )
    ).all()
    metrics = [{"key": m.key, "aggregation": m.aggregation} for _, m in exp_metrics]

    # guardrails
    gr_rows = (
        await db.execute(
            select(GuardRailModel, MetricsCatalogueModel)
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == GuardRailModel.metricId,
            )
            .where(GuardRailModel.experimentId == exp_id)
        )
    ).all()

    segments_out: list[SegmentReportSchema] = []

    for seg_from, seg_to in iter_buckets(from_, to, segmentMinutes):
        seg_items: list[SegmentOptionMetricsSchema] = []

        for opt in options:
            mvals: dict[str, float | None] = {}
            for m in metrics:
                v = await compute_metric_value(
                    db,
                    aggregation=m["aggregation"],
                    exp_id=exp_id,
                    exp_version=exp.version,
                    option_id=opt.id,
                    occurred_from=seg_from,
                    occurred_to=seg_to,
                )
                mvals[m["key"]] = v
            seg_items.append(
                SegmentOptionMetricsSchema(
                    optionId=opt.id,
                    optionKey=opt.key,
                    isControl=opt.isControl,
                    metrics=mvals,
                )
            )

        seg_guardrails: list[GuardrailLiveResultSchema] = []
        for gr, metric in gr_rows:
            gr_to = seg_to
            gr_from = max(seg_from, gr_to - timedelta(minutes=gr.windowMinutes))

            actual_value = await compute_metric_value(
                db,
                aggregation=metric.aggregation,
                exp_id=exp_id,
                exp_version=exp.version,
                option_id=None,
                occurred_from=gr_from,
                occurred_to=gr_to,
            )

            breached = False
            if actual_value is not None:
                breached = compare(gr.comparison, float(actual_value), float(gr.threshold))

            seg_guardrails.append(
                GuardrailLiveResultSchema(
                    guardRailId=gr.id,
                    metricId=gr.metricId,
                    metricKey=metric.key,
                    threshold=gr.threshold,
                    comparison=gr.comparison,
                    windowMinutes=gr.windowMinutes,
                    action=gr.action,
                    windowFrom=gr_from,
                    windowTo=gr_to,
                    actualValue=actual_value,
                    breached=breached,
                )
            )

        segments_out.append(
            SegmentReportSchema(
                window=SegmentWindowSchema(start=seg_from, end=seg_to),
                items=seg_items,
                guardrails=seg_guardrails,
            )
        )

    return ExperimentTimelineReportSchema(
        expId=exp_id,
        version=exp.version,
        window=ReportWindowSchema.model_validate(
            {
                "from": from_,
                "to": to,
                "granularityMinutes": segmentMinutes,
                "bucketMinutes": segmentMinutes,
            }
        ),
        attribution=AttributionSchema(),
        segmentMinutes=segmentMinutes,
        segments=segments_out,
    )
