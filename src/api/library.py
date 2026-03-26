import json
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from pydantic.json import pydantic_encoder
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.experiments import (
    ExperimentArchivedOutSchema,
    ExperimentArchiveOutListSchema,
    ExperimentArchiveSchema,
    Status,
)
from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from domain.experiments import build_experiment_out
from domain.scoring_utils import (
    metric_ids_from_rows,
    option_shape_from_rows,
    score_exp_to_lib,
)
from models.models import (
    ExperimentHistoryModel,
    ExperimentLibraryModel,
    ExperimentMetricModel,
    ExperimentModel,
    FeatureFlagModel,
    GuardRailTriggerModel,
    LibraryHistoryModel,
    OptionModel,
)

router = APIRouter(prefix="/api/v1/library", tags=["library"])


@router.post(
    "/{id}/archive",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentArchivedOutSchema,
    summary="Archive experiment",
    description=(
        "Архивация эксперимента и сохранение его результатов в библиотеку learnings\n"
        "- Доступно для ADMIN, EXPERIMENTER (создатель)\n"
        "- Редактирование события доступно только если эксперимент архивирован"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def archive_experiment(
    id: int,
    data: ExperimentArchiveSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)

    stmt = select(ExperimentModel).where(ExperimentModel.id == id)
    exp = await db.execute(stmt)
    exp = exp.scalar_one_or_none()
    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    if exp.status != Status.COMPLETED:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFLICT",
                "message": "You cannot archive not completed experiment",
            },
        )

    if current_user.role != "ADMIN" and current_user.id != exp.creatorId:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "FORBIDDEN",
                "message": "You cannot archive this experiment",
            },
        )

    stmt = select(FeatureFlagModel).where(FeatureFlagModel.id == exp.flagId)
    flag = await db.execute(stmt)
    flag = flag.scalar_one_or_none()

    exp.status = Status.ARCHIVED

    await db.flush()

    target_row = await db.scalar(
        select(ExperimentMetricModel).where(
            and_(
                ExperimentMetricModel.experimentId == exp.id,
                ExperimentMetricModel.role == "TARGET",
            )
        )
    )

    if target_row is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "TARGET_METRIC_NOT_FOUND",
                "message": "Target metric row not found for experiment",
            },
        )

    if target_row.value is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "TARGET_METRIC_VALUE_MISSING",
                "message": "Target metric value is not computed yet",
            },
        )

    trigger_rows = (
        (
            await db.execute(
                select(GuardRailTriggerModel.metricKey).where(
                    and_(
                        GuardRailTriggerModel.expId == exp.id,
                        GuardRailTriggerModel.expVersion == exp.version,
                    )
                )
            )
        )
        .scalars()
        .all()
    )

    triggered_metrics = sorted(set(trigger_rows))
    guardrail_triggered = len(triggered_metrics) > 0

    exp_full = await build_experiment_out(db, exp.id)

    exp_library = ExperimentLibraryModel(
        expId=id,
        version=exp.version,
        name=exp.name,
        hypothesis=exp.hypothesis,
        summary=data.summary,
        creatorId=exp.creatorId,
        flagKey=flag.key,
        outcome=exp.outcome,
        targetMetricId=target_row.metricId,
        targetMetricValue=float(target_row.value),
        guardRailTriggered=guardrail_triggered,
        triggeredMetrics=triggered_metrics,
        tags=data.tags,
        platforms=data.platforms,
        countries=data.countries,
        targetRule=exp.targetRule,
        domain=exp.domain,
        completedAt=exp.endAt,
        links=data.links,
        config=json.loads(
            json.dumps(
                {
                    "startAt": exp.startAt,
                    "endAt": exp.endAt,
                    "flagId": exp.flagId,
                    "traffic": exp.traffic,
                    "priority": exp.priority,
                    "options": [o.model_dump() for o in exp_full.options],
                    "metrics": [m.model_dump() for m in exp_full.metrics],
                    "guardRails": [g.model_dump() for g in exp_full.guardRails],
                    "optionsResults": None,
                },
                default=pydantic_encoder,
            )
        ),
    )

    db.add(exp_library)

    exp_history = ExperimentHistoryModel(
        expId=exp.id,
        version=exp.version,
        isActive=exp.isActive,
        name=exp.name,
        hypothesis=exp.hypothesis,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=Status.ARCHIVED,
        config=json.loads(
            json.dumps(
                {
                    "startAt": exp.startAt,
                    "endAt": exp.endAt,
                    "approverComment": exp.approverComment,
                    "outcome": exp.outcome,
                    "traffic": exp.traffic,
                    "targetRule": exp.targetRule,
                    "domain": exp.domain,
                    "priority": exp.priority,
                },
                default=pydantic_encoder,
            )
        ),
    )

    db.add(exp_history)

    await db.commit()

    return ExperimentArchivedOutSchema.model_validate(exp_library)


@router.get(
    "/{id:int}",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentArchivedOutSchema,
    summary="Get archived experiment",
    description=(
        "Получение информации об архивированном эксперименте\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_experiment(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    stmt = select(ExperimentLibraryModel).where(ExperimentLibraryModel.id == id)

    exp_out = await db.execute(stmt)
    exp_out = exp_out.scalars().one_or_none()
    if exp_out is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    return ExperimentArchivedOutSchema.model_validate(exp_out)


@router.get(
    "/search",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentArchiveOutListSchema,
    summary="Search library",
    description=(
        "Поиск в библиотеке экспериментов по словам и фильтрам\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
        "- Поиск происходит по словам и фильтрам с помощью tsvector"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def search_library(
    q: str = Query(..., min_length=1),
    flag_key: str | None = None,
    outcome: str | None = None,
    creator_id: int | None = None,
    target_metric_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    tsq = func.plainto_tsquery("simple", q)

    stmt_base = select(ExperimentLibraryModel).where(
        ExperimentLibraryModel.isActive.is_(True),
        ExperimentLibraryModel.searchVector.op("@@")(tsq),
    )

    if flag_key:
        stmt_base = stmt_base.where(ExperimentLibraryModel.flagKey == flag_key)
    if outcome:
        stmt_base = stmt_base.where(ExperimentLibraryModel.outcome == outcome)
    if creator_id is not None:
        stmt_base = stmt_base.where(ExperimentLibraryModel.creatorId == creator_id)
    if target_metric_id is not None:
        stmt_base = stmt_base.where(ExperimentLibraryModel.targetMetricId == target_metric_id)
    if date_from is not None:
        stmt_base = stmt_base.where(ExperimentLibraryModel.completedAt >= date_from)
    if date_to is not None:
        stmt_base = stmt_base.where(ExperimentLibraryModel.completedAt <= date_to)

    total = await db.scalar(select(func.count()).select_from(stmt_base.subquery()))

    stmt_page = (
        stmt_base.order_by(desc(func.ts_rank(ExperimentLibraryModel.searchVector, tsq)))
        .offset(page * size)
        .limit(size)
    )

    rows = (await db.execute(stmt_page)).scalars().all()

    return {
        "items": [
            {
                "id": r.id,
                "isActive": r.isActive,
                "expId": r.expId,
                "version": r.version,
                "name": r.name,
                "hypothesis": r.hypothesis,
                "summary": r.summary,
                "creatorId": r.creatorId,
                "flagKey": r.flagKey,
                "domain": getattr(r, "domain", None),
                "outcome": r.outcome,
                "targetMetricId": r.targetMetricId,
                "targetMetricValue": r.targetMetricValue,
                "guardRailTriggered": r.guardRailTriggered,
                "triggeredMetrics": r.triggeredMetrics or [],
                "tags": r.tags or [],
                "platforms": r.platforms or [],
                "countries": r.countries or [],
                "targetRule": r.targetRule,
                "completedAt": r.completedAt,
            }
            for r in rows
        ],
        "page": page,
        "size": size,
        "total": total,
    }


@router.get(
    "/similar/{exp_id:int}",
    status_code=status.HTTP_200_OK,
    summary="Similar experiments",
    description=(
        "Поиск похожих экспериментов\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
        "- Поиск производиться по айди существующего эксперимента.\n"
        "- Алгоритм работает при помощи скоринга"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def similar_for_experiment(
    exp_id: int,
    limit: int = Query(5, ge=1, le=20),
    pool: int = Query(500, ge=50, le=2000),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    exp_row = await db.execute(
        select(ExperimentModel, FeatureFlagModel.key)
        .join(FeatureFlagModel, FeatureFlagModel.id == ExperimentModel.flagId)
        .where(ExperimentModel.id == exp_id)
    )
    row = exp_row.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    exp, flag_key = row[0], row[1]

    # вытягиваем options веса одним запросом
    opt_weights = (
        (await db.execute(select(OptionModel.weight).where(OptionModel.experimentId == exp_id)))
        .scalars()
        .all()
    )
    exp_opt_shape = option_shape_from_rows(list(opt_weights))

    # вытягиваем metric ids одним запросом
    metric_rows = (
        await db.execute(
            select(ExperimentMetricModel.metricId, ExperimentMetricModel.role).where(
                ExperimentMetricModel.experimentId == exp_id
            )
        )
    ).all()
    exp_metric_ids = metric_ids_from_rows([m[0] for m in metric_rows])

    # target metric id (если есть)
    exp_target_metric_id = None
    for mid, role in metric_rows:
        if role == "TARGET":
            exp_target_metric_id = int(mid)
            break

    conditions = [
        ExperimentLibraryModel.isActive.is_(True),
    ]
    pool_filter = or_(
        ExperimentLibraryModel.flagKey == flag_key,
        ExperimentLibraryModel.domain == exp.domain,
    )
    if exp_target_metric_id is not None:
        pool_filter = or_(
            pool_filter, ExperimentLibraryModel.targetMetricId == exp_target_metric_id
        )

    stmt = (
        select(ExperimentLibraryModel)
        .where(and_(*conditions), pool_filter)
        .order_by(desc(ExperimentLibraryModel.completedAt), desc(ExperimentLibraryModel.id))
        .limit(pool)
    )
    cands = (await db.execute(stmt)).scalars().all()

    # считаем score и отдаём топ n
    scored = []
    for lib in cands:
        s = score_exp_to_lib(
            exp_flag_key=flag_key,
            exp_domain=exp.domain,
            exp_target_rule=exp.targetRule,
            exp_opt_shape=exp_opt_shape,
            exp_metric_ids=exp_metric_ids,
            exp_target_metric_id=exp_target_metric_id,
            lib=lib,
        )
        if s <= 0:
            continue
        scored.append((s, lib))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:limit]

    return {
        "items": [
            {
                "id": lib.id,
                "expId": lib.expId,
                "version": lib.version,
                "name": lib.name,
                "summary": lib.summary,
                "flagKey": lib.flagKey,
                "domain": lib.domain,
                "outcome": lib.outcome,
                "targetMetricId": lib.targetMetricId,
                "targetMetricValue": lib.targetMetricValue,
                "guardRailTriggered": lib.guardRailTriggered,
                "triggeredMetrics": lib.triggeredMetrics,
                "completedAt": lib.completedAt,
                "score": round(float(s), 3),
            }
            for s, lib in top
        ]
    }


@router.get(
    "/filter",
    status_code=status.HTTP_200_OK,
    summary="Filter library",
    description=(
        "Поиск по фильтрам в библиотеке\n- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def filter_library(
    flag_key: str | None = None,
    outcome: str | None = None,
    creator_id: int | None = None,
    target_metric_id: int | None = None,
    domain: str | None = None,
    exp_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    conditions = [ExperimentLibraryModel.isActive.is_(True)]

    if flag_key:
        conditions.append(ExperimentLibraryModel.flagKey == flag_key)

    if outcome:
        conditions.append(ExperimentLibraryModel.outcome == outcome)

    if creator_id is not None:
        conditions.append(ExperimentLibraryModel.creatorId == creator_id)

    if target_metric_id is not None:
        conditions.append(ExperimentLibraryModel.targetMetricId == target_metric_id)

    if domain:
        conditions.append(ExperimentLibraryModel.domain == domain)

    if exp_id is not None:
        conditions.append(ExperimentLibraryModel.expId == exp_id)

    if date_from is not None:
        conditions.append(ExperimentLibraryModel.completedAt >= date_from)

    if date_to is not None:
        conditions.append(ExperimentLibraryModel.completedAt <= date_to)

    stmt_base = select(ExperimentLibraryModel).where(and_(*conditions))

    total = await db.scalar(select(func.count()).select_from(stmt_base.subquery()))

    stmt_page = (
        stmt_base.order_by(
            desc(ExperimentLibraryModel.completedAt), desc(ExperimentLibraryModel.id)
        )
        .offset(page * size)
        .limit(size)
    )

    rows = (await db.execute(stmt_page)).scalars().all()

    return {
        "items": [
            {
                "id": r.id,
                "expId": r.expId,
                "version": r.version,
                "name": r.name,
                "summary": r.summary,
                "flagKey": r.flagKey,
                "domain": r.domain,
                "outcome": r.outcome,
                "targetMetricId": r.targetMetricId,
                "targetMetricValue": r.targetMetricValue,
                "guardRailTriggered": r.guardRailTriggered,
                "triggeredMetrics": r.triggeredMetrics,
                "completedAt": r.completedAt,
            }
            for r in rows
        ],
        "page": page,
        "size": size,
        "total": int(total or 0),
    }


@router.patch(
    "/{exp_id:int}",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentArchivedOutSchema,
    summary="Edit archived experiment",
    description=(
        "Изменение информации архивированного в библиотеку эксперимента\n"
        "- Доступно для ADMIN, EXPERIMENTER\n"
        "- Редактирование события доступно с обязательным указанием причины"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def update_library(
    exp_id: int,
    data: ExperimentArchiveSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)

    exp = await db.scalar(
        select(ExperimentLibraryModel).where(ExperimentLibraryModel.expId == exp_id)
    )
    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    exp.summary = data.summary
    exp.tags = data.tags
    exp.platforms = data.platforms
    exp.countries = data.countries
    exp.links = data.links

    history = LibraryHistoryModel(
        libId=exp.id,
        editorId=current_user.id,
        reason=data.reason,
    )

    db.add(history)

    await db.commit()
    await db.refresh(exp)

    return ExperimentArchivedOutSchema.model_validate(exp)
