from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import asc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.feature_flags import (
    FeatureFlagCreateSchema,
    FeatureFlagOutList,
    FeatureFlagOutSchema,
    FeatureFlagPutSchema,
    validate_default_value,
)
from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from models.models import FeatureFlagModel

RUNNING_STATUSES = {"RUNNING", "PAUSED"}

router = APIRouter(prefix="/api/v1/feature_flags", tags=["Feature Flags"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=FeatureFlagOutSchema,
    summary="Create feature flag",
    description=("Создание нового объекта feature flag\n- Только для ADMIN, EXPERIMENTER"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        409: {"description": "Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def create_feature_flag(
    data: FeatureFlagCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_experimenter_only(current_user)

    feature_flag = FeatureFlagModel(
        isActive=data.isActive,
        key=data.key,
        defaultValue=data.defaultValue,
        type=data.type,
        description=data.description,
        creatorId=current_user.id,
        meta=data.meta,
    )

    db.add(feature_flag)
    await db.commit()

    await db.refresh(feature_flag)

    result = FeatureFlagOutSchema.model_validate(feature_flag)

    return result


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=FeatureFlagOutList,
    summary="Get all feature flags",
    description=(
        "Получение информации о всех объектах feature flag\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_flags(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    offset = page * size

    total = await db.scalar(select(func.count()).select_from(FeatureFlagModel))

    stmt = select(FeatureFlagModel).order_by(asc(FeatureFlagModel.id)).offset(offset).limit(size)
    result = await db.execute(stmt)
    flags = result.scalars().all()

    return {
        "items": [FeatureFlagOutSchema.model_validate(flag) for flag in flags],
        "page": page,
        "size": size,
        "total": total,
    }


@router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=FeatureFlagOutSchema,
    summary="Get feature flags",
    description=(
        "Получение информации о конкретном объекте feature flag\n"
        "- Доступно для ADMIN, EXPERIMENTER, APPROVER, VIEWER"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_flag(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_not_allowed(current_user)

    stmt = select(FeatureFlagModel).where(FeatureFlagModel.id == id)

    flag = await db.execute(stmt)

    flag = flag.scalar_one_or_none()

    if flag is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Flag not found"}
        )

    flag_out = FeatureFlagOutSchema.model_validate(flag)

    return flag_out


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft delete feature flag",
    description=(
        "Soft delete объекта feature flag\n"
        "- Доступно для ADMIN\n"
        "- Становится недоступен для создания новых экспериментов, но продолжает работать для старых, в целях сохраения статистики"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def delete_flag(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(FeatureFlagModel).where(FeatureFlagModel.id == id)

    flag = await db.execute(stmt)

    flag = flag.scalar_one_or_none()

    if flag is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Flag not found"}
        )

    flag.isActive = False

    await db.commit()


@router.put(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=FeatureFlagOutSchema,
    summary="Edit feature flag default",
    description=(
        "Изменение дефолта объекта feature flag\n"
        "- Доступно для ADMIN\n"
        "- Изменение доступно при любых условиях для быстрой адаптации к непредвиденным ситуациям в проде"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def edit_flag(
    id: int,
    data: FeatureFlagPutSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(FeatureFlagModel).where(FeatureFlagModel.id == id)

    flag = await db.execute(stmt)
    flag = flag.scalar_one_or_none()
    if flag is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Flag not found"}
        )

    try:
        validate_default_value(flag.type, data.defaultValue)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "FLAG_VALUE_TYPE_MISMATCH",
                "message": "defaultValue must be the same type as flag's type",
            },
        )

    flag.defaultValue = data.defaultValue

    await db.commit()
    await db.refresh(flag)

    result = FeatureFlagOutSchema.model_validate(flag)
    return result


@router.put(
    "/{id}/restore",
    status_code=status.HTTP_200_OK,
    response_model=FeatureFlagOutSchema,
    summary="Restore feature flag",
    description=("Активация объекта feature flag\n- Доступно для ADMIN"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Пользователь не найден", "model": ApiErrorResponse},
        409: {"description": "Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def restore_flag(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(FeatureFlagModel).where(FeatureFlagModel.id == id)

    flag = await db.execute(stmt)
    flag = flag.scalar_one_or_none()
    if flag is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Flag not found"}
        )

    if flag.isActive:
        result = FeatureFlagOutSchema.model_validate(flag)
        return result

    flag.isActive = True

    await db.commit()
    await db.refresh(flag)

    result = FeatureFlagOutSchema.model_validate(flag)
    return result
