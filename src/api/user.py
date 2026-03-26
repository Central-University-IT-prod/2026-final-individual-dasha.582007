from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import asc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from api.schemas.users import (
    UserCreateSchema,
    UserListSchema,
    UserPutAdminSchema,
    UserReturnSchema,
)
from core.authorization import get_user_by_id, hash_password
from core.db_settings import get_db
from core.policy_license import *
from domain.auth_deps import get_current_user
from models.models import UserModel

router = APIRouter(prefix="/api/v1/user", tags=["user"])


@router.get(
    "/me",
    status_code=status.HTTP_200_OK,
    response_model=UserReturnSchema,
    summary="Get current user data",
    description=("Получение данных своего профиля"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
    },
)
async def get_me(
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = await get_user_by_id(current_user.id, db)
    if user is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "User not found"}
        )
    user_out = UserReturnSchema.model_validate(user)
    return user_out


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=UserListSchema,
    summary="Get all users data",
    description=("Получение данных о всех пользователях платформы\n- Только для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
    },
)
async def get_users(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    offset = page * size

    total = await db.scalar(select(func.count()).select_from(UserModel))

    stmt = select(UserModel).order_by(asc(UserModel.id)).offset(offset).limit(size)
    result = await db.execute(stmt)
    users = result.scalars().all()

    return {
        "items": [UserReturnSchema.model_validate(user) for user in users],
        "page": page,
        "size": size,
        "total": total,
    }


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=UserReturnSchema,
    summary="Create a new user",
    description=("Создание нового пользователя\n- Только для ADMIN"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        409: {"description": "Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def create_user(
    user_data: UserCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    pw = hash_password(user_data.password)

    user = UserModel(
        email=user_data.email,
        login=user_data.login,
        hashedPassword=pw,
        isActive=user_data.isActive,
        role=user_data.role,
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)

    user_out = UserReturnSchema.model_validate(user)

    return user_out


@router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=UserReturnSchema,
    summary="Get user information",
    description=("Получение данных конкретного пользователя\n- Только для ADMIN"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Пользователь не найден", "model": ApiErrorResponse},
    },
)
async def get_user(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    user = await get_user_by_id(id, db)

    if user is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "User not found"}
        )

    user_out = UserReturnSchema.model_validate(user)

    return user_out


@router.put(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=UserReturnSchema,
    summary="Edit user information",
    description=("Изменение данных конкретного пользователя\n- Только для ADMIN"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Пользователь не найден", "model": ApiErrorResponse},
        409: {"description": "Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def edit_user_by_id(
    id: int,
    data: UserPutAdminSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    user = await get_user_by_id(id, db)
    if user is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "User not found"}
        )

    user.email = str(data.email)
    user.login = data.login
    user.role = data.role
    user.isActive = data.isActive

    await db.commit()
    await db.refresh(user)

    user_out = UserReturnSchema.model_validate(user)

    return user_out


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate user",
    description=("Деактивация юзера.\n Статус isActive: True -> False\n- Только для ADMIN"),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Пользователь не найден", "model": ApiErrorResponse},
    },
)
async def delete_user(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    user = await get_user_by_id(id, db)
    if user is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "User not found"}
        )

    user.isActive = False

    await db.commit()
