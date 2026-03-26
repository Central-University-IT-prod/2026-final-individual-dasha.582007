from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import asc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.metrics import MetricCreateSchema, MetricOutList, MetricOutSchema
from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from models.models import MetricsCatalogueModel

router = APIRouter(prefix="/api/v1/metrics_catalogue", tags=["Metrics"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=MetricOutSchema,
    summary="Create metric",
    description=("Создание метрики\n- Доступно для ADMIN, EXPERIMENTER"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def create_metric(
    data: MetricCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)

    metric = MetricsCatalogueModel(
        key=data.key,
        aggregation=data.aggregation.model_dump(mode="json"),
        isActive=True,
    )

    db.add(metric)
    await db.commit()
    await db.refresh(metric)

    return MetricOutSchema.model_validate(metric)


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=MetricOutList,
    summary="Get metric catalogue",
    description=("Получение каталога метрик\n- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_metric_catalogue(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    offset = page * size

    total = await db.scalar(select(func.count()).select_from(MetricsCatalogueModel))

    stmt = (
        select(MetricsCatalogueModel)
        .order_by(asc(MetricsCatalogueModel.id))
        .offset(offset)
        .limit(size)
    )
    result = await db.execute(stmt)
    metrics = result.scalars().all()

    return {
        "items": [MetricOutSchema.model_validate(metric) for metric in metrics],
        "page": page,
        "size": size,
        "total": total,
    }


@router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=MetricOutSchema,
    summary="Get metric",
    description=("Получение данных метрики\n- Доступно для ADMIN, EXPERIMENTER, APPROVERS, VIEWER"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_metric(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    stmt = select(MetricsCatalogueModel).where(MetricsCatalogueModel.id == id)

    metric = await db.execute(stmt)

    metric = metric.scalar_one_or_none()

    if metric is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Metric not found"}
        )

    metric_out = MetricOutSchema.model_validate(metric)

    return metric_out


# деактивировать можно всегда, просто деактивированную нельзя добавлять в новые эксперименты
@router.delete(
    "/{id}/deactivate",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft delete metric",
    description=(
        "Soft delete метрики\n"
        "- Доступно для ADMIN\n"
        "- Становится недоступна для создания новых экспериментов, но продолжает работать для старых, в целях сохраения статистики"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def delete_metric(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(MetricsCatalogueModel).where(MetricsCatalogueModel.id == id)

    metric = await db.execute(stmt)

    metric = metric.scalar_one_or_none()

    if metric is None:
        raise HTTPException(status_code=404)

    metric.isActive = False
    await db.commit()


@router.put(
    "/{id}/restore",
    response_model=MetricOutSchema,
    status_code=status.HTTP_200_OK,
    summary="Restore metric",
    description=("Активация метрики\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def restore_metric(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(MetricsCatalogueModel).where(MetricsCatalogueModel.id == id)

    metric = await db.execute(stmt)
    metric = metric.scalar_one_or_none()
    if metric is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Metric not found"}
        )

    metric.isActive = True
    await db.commit()
    await db.refresh(metric)

    metric_out = MetricOutSchema.model_validate(metric)
    return metric_out
