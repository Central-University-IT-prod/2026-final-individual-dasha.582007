import json
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, status
from pydantic import ValidationError
from pydantic.json import pydantic_encoder
from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.experiments import (
    ExperimentCreateResponse,
    ExperimentCreateSchema,
    ExperimentHistoryOutListSchema,
    ExperimentHistoryOutSchema,
    ExperimentOutSchema,
    ExperimentOutSmallSchema,
    ExperimentReturnList,
    Status,
)
from api.schemas.feature_flags import FeatureFlagCreateSchema
from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from domain.experiments import build_experiment_out, ensure_metrics_exist
from domain.metric_utils import compare, compute_metric_value
from domain.target_dsl import (
    DSLError,
    parse_rule_string,
    validate_rule_semantics,
)
from models.models import (
    ExperimentHistoryModel,
    ExperimentMetricModel,
    ExperimentModel,
    FeatureFlagModel,
    GuardRailModel,
    MetricsCatalogueModel,
    OptionModel,
)

router = APIRouter(prefix="/api/v1/experiments", tags=["experiments"])


def get_now_utc():
    return datetime.now(UTC)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ExperimentCreateResponse,
    summary="Create experiment",
    description=(
        "Создание нового эксперимента\n"
        "- Доступно для ADMIN, EXPERIMENTER\n"
        "- Созданный эксперимент имеет статус черновика и может быть отправлен на ревью\n"
        "- Есть предупреждение, если существует активный эксперимент с таким же доменом"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def create_experiment(
    data: ExperimentCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)
    warnings = []

    if data.targetRule is not None:
        try:
            ast = parse_rule_string(data.targetRule)
            validate_rule_semantics(ast)
        except DSLError as e:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "DSL_ERROR",
                    "message": "targetRule is invalid",
                    "details": {"targetRule": str(e)},
                },
            )

    flag = await db.scalar(select(FeatureFlagModel).where(FeatureFlagModel.id == data.flagId))
    if flag is None:
        raise HTTPException(
            status_code=400,
            detail={"code": "VALIDATION_ERROR", "message": "flagId does not exist"},
        )

    ACTIVE_LIKE = [Status.REVIEW, Status.APPROVED, Status.RUNNING, Status.PAUSED]
    stmt = select(ExperimentModel.id).where(
        ExperimentModel.domain == data.domain, ExperimentModel.status.in_(ACTIVE_LIKE)
    )
    result = await db.execute(stmt)
    exp_ids = result.scalars().all()

    if exp_ids:
        warnings.append(
            {
                "code": "DOMAIN_CONFLICT",
                "message": f"Found {len(exp_ids)} experiments with same domain",
                "details": {"domain": data.domain, "experimentIds": exp_ids},
            }
        )

    metric_ids: set[int] = set()
    for m in data.metrics:
        metric_ids.add(m.metricId)
    for g in data.guardRails:
        metric_ids.add(g.metricId)

    await ensure_metrics_exist(metric_ids, db)

    for option in data.options:
        try:
            FeatureFlagCreateSchema(
                key="TMP",
                isActive=True,
                defaultValue=option.value,
                type=flag.type,
                description="TMP",
                meta=None,
            )
        except ValidationError:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "FLAG_VALUE_TYPE_MISMATCH",
                    "message": "Options value must be the same type as flag's type",
                },
            )

    if not flag.isActive:
        raise HTTPException(
            status_code=400,
            detail={"code": "VALIDATION_ERROR", "message": "flag is not active"},
        )

    try:
        exp = ExperimentModel(
            name=data.name,
            hypothesis=data.hypothesis,
            flagId=data.flagId,
            traffic=data.traffic,
            targetRule=data.targetRule,
            domain=data.domain,
            status=Status.DRAFT,
            version=1,
            creatorId=current_user.id,
            priority=data.priority,
        )
        db.add(exp)
        await db.flush()

        # options
        option_rows = [
            OptionModel(
                experimentId=exp.id,
                key=o.key,
                value=o.value,
                weight=o.weight,
                isControl=o.isControl,
            )
            for o in data.options
        ]

        # metrics
        metric_rows = [
            ExperimentMetricModel(experimentId=exp.id, metricId=m.metricId, role=m.role)
            for m in data.metrics
        ]

        # guard rails
        guard_rows = [
            GuardRailModel(
                experimentId=exp.id,
                metricId=g.metricId,
                comparison=g.comparison,
                threshold=g.threshold,
                windowMinutes=g.windowMinutes,
                action=g.action,
            )
            for g in data.guardRails
        ]

        db.add_all(option_rows)
        db.add_all(metric_rows)
        db.add_all(guard_rows)

        # далее сохраняем версию
        exp_history = ExperimentHistoryModel(
            expId=exp.id,
            version=exp.version,
            isActive=True,
            name=exp.name,
            hypothesis=exp.hypothesis,
            creatorId=exp.creatorId,
            flagId=exp.flagId,
            status=exp.status,
            config=json.loads(
                json.dumps(
                    {
                        "startAt": exp.startAt,
                        "endAt": exp.endAt,
                        "approverComment": exp.approverComment,
                        "outcome": exp.outcome,
                        "traffic": data.traffic,
                        "targetRule": data.targetRule,
                        "domain": data.domain,
                        "priority": getattr(data, "priority", 100),
                    },
                    default=pydantic_encoder,
                )
            ),
        )

        db.add(exp_history)

        await db.commit()
    except Exception:
        await db.rollback()
        raise

    res = await build_experiment_out(db, exp.id)

    out = ExperimentCreateResponse(item=res, warnings=warnings)

    return out


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentReturnList,
    summary="Get all experiments",
    description=(
        "Получение данных всех экспериментов с фильтрами\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_experiments(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    experimenter_id: int | None = Query(default=None),
    is_active: bool | None = Query(default=True),
    statuses: list[Status] | None = Query(default=None),
    flag_key: str | None = Query(default=None),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    offset = page * size

    filters = []

    if experimenter_id is not None:
        filters.append(ExperimentModel.creatorId == experimenter_id)

    if is_active is not None:
        filters.append(ExperimentModel.isActive == is_active)

    if statuses:
        filters.append(ExperimentModel.status.in_(statuses))

    need_join_flag = flag_key is not None
    if flag_key is not None:
        filters.append(FeatureFlagModel.key == flag_key)

    stmt = select(ExperimentModel)

    if need_join_flag:
        stmt = stmt.join(FeatureFlagModel, FeatureFlagModel.id == ExperimentModel.flagId)

    if filters:
        stmt = stmt.where(*filters)

    stmt = stmt.order_by(desc(ExperimentModel.id)).offset(offset).limit(size)

    count_stmt = select(func.count()).select_from(ExperimentModel)
    if need_join_flag:
        count_stmt = count_stmt.join(
            FeatureFlagModel, FeatureFlagModel.id == ExperimentModel.flagId
        )
    if filters:
        count_stmt = count_stmt.where(*filters)

    total = await db.scalar(count_stmt)

    result = await db.execute(stmt)
    exps = result.scalars().all()

    return {
        "items": [ExperimentOutSmallSchema.model_validate(exp) for exp in exps],
        "page": page,
        "size": size,
        "total": total,
    }


@router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentOutSchema,
    summary="Get experiment",
    description=(
        "Получение данных о конкретном эксперименте\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER\n"
        "- Созданное событие пригодно для обработки на платформе и расчетов метрик по экспериментам"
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

    stmt = select(ExperimentModel).where(ExperimentModel.id == id)

    exp = await db.execute(stmt)

    exp = exp.scalar_one_or_none()

    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    exp_out = await build_experiment_out(db, exp.id)

    return exp_out


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate experiment",
    description=(
        "Soft delete (деактивация эксперимента)\n- Доступно для ADMIN, EXPERIMENTER (создатель)\n"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {
            "description": "Конфликт. Невозможно изменить текущий статус",
            "model": ApiErrorResponse,
        },
    },
)
async def delete_experiment(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)

    res = await db.execute(select(ExperimentModel).where(ExperimentModel.id == id))
    exp = res.scalar_one_or_none()

    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    if exp.creatorId != current_user.id and current_user.role != "ADMIN":
        raise HTTPException(status_code=403)

    if exp.status in (Status.RUNNING, Status.PAUSED, Status.REVIEW):
        raise HTTPException(
            status_code=409,
            detail={"code": "CONFLICT", "message": "You cannot edit this experiment"},
        )

    exp.isActive = False

    exp_history = ExperimentHistoryModel(
        expId=exp.id,
        version=exp.version,
        isActive=False,
        name=exp.name,
        hypothesis=exp.hypothesis,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=exp.status,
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


# edit for experimenters
@router.put(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=ExperimentCreateResponse,
    summary="Edit experiment",
    description=(
        "Изменение эксперимента\n"
        "- Доступно для ADMIN, EXPERIMENTER (создатель)\n"
        "- Отредактированный эксперимент возвращается в статус черновика, версия автоматически обновляется\n"
        "- Есть оповещение о конфликтующих доменах"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def edit_exp(
    id: int,
    data: ExperimentCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)
    warnings = []

    if data.targetRule is not None:
        try:
            ast = parse_rule_string(data.targetRule)
            validate_rule_semantics(ast)
        except DSLError as e:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "VALIDATION_ERROR",
                    "message": "targetRule is invalid",
                    "details": {"targetRule": str(e)},
                },
            )

    stmt = select(ExperimentModel).where(ExperimentModel.id == id)

    exp = await db.execute(stmt)
    exp = exp.scalar_one_or_none()
    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    if exp.status not in (
        Status.REJECTED,
        Status.DRAFT,
        Status.COMPLETED,
        Status.ARCHIVED,
    ):
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "You cannot edit this experiment"},
        )

    if exp.creatorId != current_user.id and current_user.role == "EXPERIMENTER":
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "You cannot edit this experiment"},
        )

    flag = await db.scalar(select(FeatureFlagModel).where(FeatureFlagModel.id == data.flagId))
    if flag is None:
        raise HTTPException(
            status_code=400,
            detail={"code": "VALIDATION_ERROR", "message": "flagId does not exist"},
        )

    if not flag.isActive:
        raise HTTPException(
            status_code=400,
            detail={"code": "VALIDATION_ERROR", "message": "flag is not active"},
        )

    ACTIVE_LIKE = [Status.REVIEW, Status.APPROVED, Status.RUNNING, Status.PAUSED]
    stmt = select(ExperimentModel.id).where(
        ExperimentModel.domain == data.domain,
        ExperimentModel.status.in_(ACTIVE_LIKE),
        ExperimentModel.id != id,
    )
    result = await db.execute(stmt)
    exp_ids = result.scalars().all()

    if exp_ids:
        warnings.append(
            {
                "code": "DOMAIN_CONFLICT",
                "message": f"Found {len(exp_ids)} experiments with same domain",
                "details": {"domain": data.domain, "experimentIds": exp_ids},
            }
        )

    metric_ids: set[int] = {m.metricId for m in data.metrics} | {
        g.metricId for g in data.guardRails
    }
    await ensure_metrics_exist(metric_ids, db)

    for option in data.options:
        try:
            FeatureFlagCreateSchema(
                key="SMTH",
                isActive=True,
                defaultValue=option.value,
                type=flag.type,
                description="nothing",
                meta=None,
            )
        except ValidationError:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "FLAG_VALUE_TYPE_MISMATCH",
                    "message": "Options value must be the same type as flag's type",
                },
            )

    try:
        # обновляем сам эксперимент
        exp.name = data.name
        exp.hypothesis = data.hypothesis
        exp.flagId = data.flagId
        exp.traffic = data.traffic
        exp.targetRule = data.targetRule
        exp.domain = data.domain
        exp.status = Status.DRAFT
        exp.version = (exp.version or 0) + 1
        exp.startAt, exp.endAt = None, None
        exp.priority = data.priority

        # чистим старые дочерние
        await db.execute(delete(OptionModel).where(OptionModel.experimentId == id))
        await db.execute(
            delete(ExperimentMetricModel).where(ExperimentMetricModel.experimentId == id)
        )
        await db.execute(delete(GuardRailModel).where(GuardRailModel.experimentId == id))

        option_rows = [
            OptionModel(
                experimentId=id,
                key=o.key,
                value=o.value,
                weight=o.weight,
                isControl=o.isControl,
            )
            for o in data.options
        ]

        metric_rows = [
            ExperimentMetricModel(
                experimentId=id,
                metricId=m.metricId,
                role=m.role,
            )
            for m in data.metrics
        ]

        guard_rows = [
            GuardRailModel(
                experimentId=id,
                metricId=g.metricId,
                comparison=g.comparison,
                threshold=g.threshold,
                windowMinutes=g.windowMinutes,
                action=g.action,
            )
            for g in data.guardRails
        ]

        db.add_all(option_rows)
        db.add_all(metric_rows)
        db.add_all(guard_rows)

        exp_history = ExperimentHistoryModel(
            expId=exp.id,
            version=exp.version,
            isActive=exp.isActive,
            name=exp.name,
            hypothesis=exp.hypothesis,
            creatorId=exp.creatorId,
            flagId=exp.flagId,
            status=exp.status,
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
    except Exception:
        await db.rollback()
        raise

    await db.refresh(exp)

    res = await build_experiment_out(db, exp.id)

    out = ExperimentCreateResponse(item=res, warnings=warnings)

    return out


@router.post(
    "/{id}/send_to_review",
    status_code=status.HTTP_200_OK,
    summary="Send experiment to review.",
    description=(
        "Отправка эксперимента на ревью\n"
        "- Доступно для ADMIN, EXPERIMENTER (создатели)\n"
        "- Переход доступен только из статуса DRAFT"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def send_to_review(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)

    warnings = []

    stmt = select(ExperimentModel).where(ExperimentModel.id == id)
    exp = await db.execute(stmt)
    exp = exp.scalar_one_or_none()

    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )
    if exp.status != Status.DRAFT:
        raise HTTPException(
            status_code=409,
            detail={"code": "CONFLICT", "message": "You cannot edit this experiment"},
        )

    if exp.creatorId != current_user.id:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "You cannot edit this experiment"},
        )

    ACTIVE_LIKE = [Status.RUNNING, Status.PAUSED]
    stmt = select(ExperimentModel.id).where(
        ExperimentModel.flagId == exp.flagId, ExperimentModel.status.in_(ACTIVE_LIKE)
    )
    result = await db.execute(stmt)
    exp_ids = result.scalars().all()

    if exp_ids:
        warnings.append(
            {
                "code": "FLAG_CONFLICT",
                "message": f"Found {len(exp_ids)} active experiments with same flag",
                "details": {"flagId": exp.flagId, "experimentIds": exp_ids},
            }
        )

    ACTIVE_LIKE = [Status.RUNNING, Status.PAUSED, Status.REVIEW, Status.APPROVED]
    stmt = select(ExperimentModel.id).where(
        ExperimentModel.domain == exp.domain,
        ExperimentModel.status.in_(ACTIVE_LIKE),
        ExperimentModel.id != id,
    )
    result = await db.execute(stmt)
    exp_ids = result.scalars().all()

    if exp_ids:
        warnings.append(
            {
                "code": "DOMAIN_CONFLICT",
                "message": f"Found {len(exp_ids)} active experiments with same domain",
                "details": {"domain": exp.domain, "experimentIds": exp_ids},
            }
        )

    exp.status = Status.REVIEW

    exp_history = ExperimentHistoryModel(
        expId=exp.id,
        version=exp.version,
        isActive=exp.isActive,
        name=exp.name,
        hypothesis=exp.hypothesis,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=Status.REVIEW,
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

    return {
        "status": "OK",
        "warnings": warnings,
    }


@router.post(
    "/{id}/restore",
    response_model=ExperimentOutSmallSchema,
    status_code=status.HTTP_200_OK,
    summary="Restore experiment",
    description=("Реактивация события\n- Доступно для ADMIN, EXPERIMENTER (создатель)\n"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def restore(
    id: int,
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

    if current_user.role == "EXPERIMENTER" and current_user.id != exp.creatorId:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "FORBIDDEN",
                "message": "You cannot restore this experiment",
            },
        )

    if exp.isActive:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "FORBIDDEN",
                "message": "You cannot restore this experiment",
            },
        )

    exp.status = Status.DRAFT
    exp.isActive = True
    exp.startAt = None
    exp.endAt = None
    exp.approverComment = None
    exp.outcome = None

    exp_history = ExperimentHistoryModel(
        expId=exp.id,
        version=exp.version,
        isActive=exp.isActive,
        name=exp.name,
        hypothesis=exp.hypothesis,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=Status.DRAFT,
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
    await db.refresh(exp)

    return ExperimentOutSmallSchema.model_validate(exp)


@router.post(
    "/check_target_rule",
    status_code=status.HTTP_200_OK,
    summary="Check target rule",
    description=("Проверка таргет-правила на валидность\n- Доступно для ADMIN, EXPERIMENTER\n"),
    responses={
        400: {"description": "DSL ERROR", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
def check_target_rule(target_rule: str, current_user: JWTResult = Depends(get_current_user)):
    admin_experimenter_only(current_user)

    try:
        ast = parse_rule_string(target_rule)  # синтаксис
        validate_rule_semantics(ast)  # семантика
    except DSLError as e:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "targetRule is invalid",
                "details": {"targetRule": str(e)},
            },
        )

    return {"status": "ok"}


@router.post(
    "/{id}/start",
    status_code=status.HTTP_200_OK,
    summary="Start the experiment",
    description=(
        "Старт эксперимента\n"
        "- Доступно для ADMIN, EXPERIMENTER (создатель)\n"
        "- Переход доступен только из статуса APPROVED"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {
            "description": "Конфликт. Невозможно изменить текущий статус",
            "model": ApiErrorResponse,
        },
    },
)
async def start_experiment(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)
    warnings = []

    stmt = select(ExperimentModel).where(ExperimentModel.id == id)
    exp = await db.execute(stmt)
    exp = exp.scalar_one_or_none()
    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    if current_user.role == "EXPERIMENTER" and exp.creatorId != current_user.id:
        raise HTTPException(status_code=403)

    stmt = select(ExperimentModel.id).where(
        ExperimentModel.flagId == exp.flagId,
        ExperimentModel.status.in_([Status.RUNNING, Status.PAUSED]),
        ExperimentModel.id != exp.id,
    )

    result = await db.execute(stmt)
    another_exp = result.scalars().all()
    if another_exp:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFLICT",
                "message": "Another experiment with this flag id is already started",
            },
        )

    if exp.status not in (Status.APPROVED, Status.PAUSED):
        raise HTTPException(
            status_code=409,
            detail={"code": "CONFLICT", "message": "You cannot start this experiment"},
        )

    ACTIVE_LIKE = [Status.RUNNING, Status.PAUSED, Status.REVIEW, Status.APPROVED]
    stmt = select(ExperimentModel.id).where(
        ExperimentModel.domain == exp.domain,
        ExperimentModel.status.in_(ACTIVE_LIKE),
        ExperimentModel.id != exp.id,
    )
    result = await db.execute(stmt)
    exp_ids = result.scalars().all()

    if exp_ids:
        warnings.append(
            {
                "code": "DOMAIN_CONFLICT",
                "message": f"Found {len(exp_ids)} active experiments with same domain",
                "details": {"domain": exp.domain, "experimentIds": exp_ids},
            }
        )

    if exp.status == Status.APPROVED:
        exp.startAt = get_now_utc()

    exp.status = Status.RUNNING

    exp_history = ExperimentHistoryModel(
        expId=exp.id,
        version=exp.version,
        isActive=exp.isActive,
        name=exp.name,
        hypothesis=exp.hypothesis,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=Status.RUNNING,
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

    return {
        "status": "Running",
        "warnings": warnings,
    }


@router.post(
    "/{id}/pause",
    status_code=status.HTTP_200_OK,
    summary="Pause the experiment",
    description=(
        "Пауза активного эксперимента\n"
        "- Доступно для ADMIN, EXPERIMENTER (создатель)\n"
        "- Эксперимент ставится на паузу, итоговая статистика не подводится\n"
        "- Переход возможен только из статуса RUNNING"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {
            "description": "Конфликт. Невозможно изменить текущий статус",
            "model": ApiErrorResponse,
        },
    },
)
async def pause_experiment(
    id: int,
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

    if current_user.role == "EXPERIMENTER" and current_user.id != exp.creatorId:
        raise HTTPException(status_code=403)

    if exp.status != Status.RUNNING:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFLICT",
                "message": "You cannot deactivate not running experiment",
            },
        )

    exp.status = Status.PAUSED

    exp_history = ExperimentHistoryModel(
        expId=exp.id,
        version=exp.version,
        isActive=exp.isActive,
        name=exp.name,
        hypothesis=exp.hypothesis,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=Status.PAUSED,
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

    return {"status": "OK"}


@router.post(
    "/{id}/finish",
    status_code=status.HTTP_200_OK,
    summary="Finish experiment",
    description=(
        "Завершение эксперимента\n"
        "- Доступно для ADMIN, EXPERIMENTER (создатель)\n"
        "- Завершение эксперимента, подсчет итоговых результатов, формирование вывода\n"
        "- Переход возможен только из статусов RUNNING, PAUSED"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {
            "description": "Конфликт. Невозможно изменить текущий статус",
            "model": ApiErrorResponse,
        },
    },
)
async def finish_experiment(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)

    exp = await db.scalar(select(ExperimentModel).where(ExperimentModel.id == id))
    if exp is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Experiment not found"},
        )

    if current_user.role == "EXPERIMENTER" and current_user.id != exp.creatorId:
        raise HTTPException(status_code=403)

    if exp.status not in (Status.RUNNING, Status.PAUSED):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFLICT",
                "message": "You cannot deactivate not running or paused experiment",
            },
        )

    exp.status = Status.COMPLETED
    exp.endAt = get_now_utc()

    occurred_from = exp.startAt
    occurred_to = exp.endAt

    options = (
        (await db.execute(select(OptionModel).where(OptionModel.experimentId == exp.id)))
        .scalars()
        .all()
    )

    if not options:
        raise HTTPException(
            status_code=500,
            detail={"code": "INTERNAL_ERROR", "message": "Experiment has no options"},
        )

    control_opt = next((o for o in options if o.isControl), None)
    if control_opt is None:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "INTERNAL_ERROR",
                "message": "Experiment has no control option",
            },
        )

    exp_metrics = (
        await db.execute(
            select(ExperimentMetricModel, MetricsCatalogueModel)
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == ExperimentMetricModel.metricId,
            )
            .where(ExperimentMetricModel.experimentId == exp.id)
        )
    ).all()

    if not exp_metrics:
        raise HTTPException(
            status_code=500,
            detail={"code": "INTERNAL_ERROR", "message": "Experiment has no metrics"},
        )

    target_pair = next(((em, m) for (em, m) in exp_metrics if em.role == "TARGET"), None)
    if target_pair is None:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "INTERNAL_ERROR",
                "message": "Experiment has no TARGET metric",
            },
        )

    target_em, target_metric = target_pair
    target_metric_id = target_em.metricId
    target_metric_key = target_metric.key

    metrics_list = [
        {
            "metricId": em.metricId,
            "role": em.role,
            "key": m.key,
            "aggregation": m.aggregation,
        }
        for (em, m) in exp_metrics
    ]

    option_reports = []
    target_values_by_option: dict[int, float | None] = {}

    for opt in options:
        per_metric: dict[str, float | None] = {}
        for m in metrics_list:
            v = await compute_metric_value(
                db,
                aggregation=m["aggregation"],
                exp_id=exp.id,
                exp_version=exp.version,
                option_id=opt.id,
                occurred_from=occurred_from,
                occurred_to=occurred_to,
            )
            per_metric[m["key"]] = v

            if m["metricId"] == target_metric_id:
                target_values_by_option[opt.id] = v

        option_reports.append(
            {
                "optionId": opt.id,
                "optionKey": opt.key,
                "isControl": opt.isControl,
                "metrics": per_metric,
            }
        )

    winner_option_id: int | None = None
    winner_value: float | None = None

    candidates = [(oid, v) for oid, v in target_values_by_option.items() if v is not None]
    if candidates:
        winner_option_id, winner_value = max(candidates, key=lambda x: float(x[1]))

    control_value = target_values_by_option.get(control_opt.id)

    lift_abs = None
    lift_rel = None
    if (
        (winner_option_id is not None)
        and (control_value is not None)
        and (winner_value is not None)
    ):
        lift_abs = float(winner_value) - float(control_value)
        if float(control_value) != 0:
            lift_rel = lift_abs / float(control_value)

    gr_rows = (
        await db.execute(
            select(GuardRailModel, MetricsCatalogueModel)
            .join(
                MetricsCatalogueModel,
                MetricsCatalogueModel.id == GuardRailModel.metricId,
            )
            .where(GuardRailModel.experimentId == exp.id)
        )
    ).all()

    guardrails_report = []
    triggered_metrics: list[int] = []
    rollback_required = False

    for gr, m in gr_rows:
        gr_to = occurred_to
        gr_from = gr_to - timedelta(minutes=gr.windowMinutes)

        actual_value = await compute_metric_value(
            db,
            aggregation=m.aggregation,
            exp_id=exp.id,
            exp_version=exp.version,
            option_id=None,  # guardrail по эксперименту в целом
            occurred_from=gr_from,
            occurred_to=gr_to,
        )

        breached = False
        if actual_value is not None:
            breached = compare(gr.comparison, float(actual_value), float(gr.threshold))

        if breached:
            triggered_metrics.append(gr.metricId)
            if gr.action == "ROLLBACK":
                rollback_required = True

        guardrails_report.append(
            {
                "guardRailId": gr.id,
                "metricId": gr.metricId,
                "metricKey": m.key,
                "threshold": gr.threshold,
                "comparison": gr.comparison,
                "windowMinutes": gr.windowMinutes,
                "action": gr.action,
                "windowFrom": gr_from,
                "windowTo": gr_to,
                "actualValue": actual_value,
                "breached": breached,
            }
        )

    guardrail_triggered = len(triggered_metrics) > 0

    outcome = "NO_EFFECT"
    EPS = 1e-9

    if rollback_required:
        outcome = "ROLLBACK"
    else:
        if winner_option_id is None or winner_value is None or control_value is None:
            outcome = "NO_EFFECT"
        else:
            if winner_option_id == control_opt.id:
                outcome = "NO_EFFECT"
            else:
                if lift_abs is None or abs(lift_abs) <= EPS:
                    outcome = "NO_EFFECT"
                else:
                    outcome = "ROLLOUT"

    exp.outcome = outcome

    computed_target_value = None
    if winner_value is not None:
        computed_target_value = float(winner_value)
    elif control_value is not None:
        computed_target_value = float(control_value)
    else:
        computed_target_value = 0.0

    target_em.value = computed_target_value

    final_report = {
        "window": {"from": occurred_from, "to": occurred_to},
        "targetMetric": {
            "metricId": target_metric_id,
            "key": target_metric_key,
            "value": computed_target_value,
        },
        "options": option_reports,
        "winner": {
            "optionId": winner_option_id,
            "value": winner_value,
            "controlOptionId": control_opt.id,
            "controlValue": control_value,
            "liftAbs": lift_abs,
            "liftRel": lift_rel,
        },
        "guardrails": {
            "triggered": guardrail_triggered,
            "triggeredMetrics": triggered_metrics,
            "items": guardrails_report,
        },
        "outcome": outcome,
        "computedAt": get_now_utc(),
    }

    final_report_json = json.loads(json.dumps(final_report, default=pydantic_encoder))

    exp.outcome = outcome
    exp.results = final_report_json

    exp_history = ExperimentHistoryModel(
        expId=exp.id,
        version=exp.version,
        isActive=exp.isActive,
        name=exp.name,
        hypothesis=exp.hypothesis,
        creatorId=exp.creatorId,
        flagId=exp.flagId,
        status=Status.COMPLETED,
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
                    "results": final_report_json,
                },
                default=pydantic_encoder,
            )
        ),
    )

    db.add(exp_history)
    await db.commit()
    return {
        "status": "OK",
        "outcome": outcome,
        "winnerOptionId": winner_option_id,
        "guardRailTriggered": guardrail_triggered,
    }


@router.get(
    "/report/history",
    response_model=ExperimentHistoryOutListSchema,
    response_model_exclude_none=True,
    summary="Get experiments history",
    description=("Получение истории экспериментов\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_experiment_history(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    experimenter_id: int | None = Query(default=None),
    statuses: list[Status] | None = Query(default=None),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    offset = page * size
    filters = []

    if experimenter_id is not None:
        filters.append(ExperimentHistoryModel.creatorId == experimenter_id)

    if statuses:
        filters.append(ExperimentHistoryModel.status.in_(statuses))

    stmt = select(ExperimentHistoryModel)
    if filters:
        stmt = stmt.where(*filters)

    stmt = (
        stmt.order_by(desc(ExperimentHistoryModel.createdAt), desc(ExperimentHistoryModel.id))
        .offset(offset)
        .limit(size)
    )

    count_stmt = select(func.count()).select_from(ExperimentHistoryModel)
    if filters:
        count_stmt = count_stmt.where(*filters)

    total = await db.scalar(count_stmt)

    result = await db.execute(stmt)
    rows = result.scalars().all()

    return {
        "items": [ExperimentHistoryOutSchema.model_validate(r) for r in rows],
        "page": page,
        "size": size,
        "total": total,
    }
