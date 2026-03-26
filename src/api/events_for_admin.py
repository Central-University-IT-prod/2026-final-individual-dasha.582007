from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.events import (
    Category,
    EventCreateSchema,
    EventOutListSchema,
    EventOutSchema,
    EventRegisterSchema,
    Status,
)
from api.schemas.openapi import ApiErrorResponse
from api.schemas.schemas import JWTResult
from core.db_settings import get_db
from core.policy_license import admin_only
from domain.auth_deps import get_current_user
from models.models import EventCatalogueModel, EventsModel

router = APIRouter(prefix="/api/v1/events_for_admin", tags=["Events for admin"])


@router.post(
    "/",
    response_model=EventOutSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Create event in events catalogue",
    description=(
        "Создание события в каталоге\n"
        "- Доступно для ADMIN\n"
        "- Созданное событие пригодно для обработки на платформе и расчетов метрик по экспериментам"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def create_event(
    event: EventCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    event_create = EventCatalogueModel(
        key=event.key,
        description=event.description,
        category=event.category,
        requiresExposure=event.requiresExposure,
        requiredFields=[rf.model_dump() for rf in event.requiredFields],
        status=event.status,
    )

    db.add(event_create)

    await db.commit()

    await db.refresh(event_create)

    return EventOutSchema.model_validate(event_create)


@router.get(
    "/",
    response_model=EventOutListSchema,
    status_code=status.HTTP_200_OK,
    summary="Get event catalogue",
    description=("Получение каталога событий\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_events(
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=100),
    categories: list[Category] | None = Query(default=None),
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    offset = page * size

    base_stmt = select(EventCatalogueModel)

    if categories:
        base_stmt = base_stmt.where(EventCatalogueModel.category.in_(categories))

    count_stmt = select(func.count()).select_from(base_stmt.subquery())
    total = await db.scalar(count_stmt)

    stmt = select(EventCatalogueModel).distinct()

    if categories:
        stmt = stmt.where(EventCatalogueModel.category.in_(categories))

    stmt = stmt.offset(offset).limit(size)

    result = await db.execute(stmt)
    events = result.scalars().all()

    events_out = [EventOutSchema.model_validate(e) for e in events]

    return {
        "items": events_out,
        "page": page,
        "size": size,
        "total": total,
    }


@router.get(
    "/{id}",
    response_model=EventOutSchema,
    status_code=status.HTTP_200_OK,
    summary="Get event from event catalogue",
    description=("Получение события из каталога\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def get_event(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(EventCatalogueModel).where(EventCatalogueModel.id == id)

    result = await db.execute(stmt)
    event = result.scalar_one_or_none()

    if event is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NOT_FOUND",
                "message": "Event not found",
            },
        )

    return EventOutSchema.model_validate(event)


@router.get(
    "/",
    status_code=status.HTTP_200_OK,
    response_model=EventOutListSchema,
    summary="Get registered events",
    description=("Получение информации о зарегистрированных событиях\n- Доступно для ADMIN"),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
    },
)
async def get_events(
    current_user: JWTResult = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    admin_only(current_user)

    stmt = select(EventsModel)
    res = await db.execute(stmt)
    res = res.scalars().all()

    return {"items": [EventRegisterSchema.model_validate(event) for event in res]}


@router.delete(
    "/{id}",
    response_model=EventOutSchema,
    status_code=status.HTTP_200_OK,
    summary="Deactivate event",
    description=(
        "Деактивация события в каталоге событий\n"
        "- Доступно для ADMIN\n"
        "- Платформа больше не сможет принимать событие"
    ),
    responses={
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
    },
)
async def delete_event(
    id: int,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(EventCatalogueModel).where(EventCatalogueModel.id == id)
    result = await db.execute(stmt)
    event = result.scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NOT_FOUND",
                "message": "Event not found",
            },
        )

    event.status = Status.ARCHIVED

    await db.commit()
    await db.refresh(event)

    return EventOutSchema.model_validate(event)


@router.put(
    "/{id}",
    response_model=EventOutSchema,
    status_code=status.HTTP_200_OK,
    summary="Edit event in events catalogue",
    description=(
        "Изменение информации события в каталоге\n"
        "- Доступно для ADMIN\n"
        "- Редактирование события доступно только если событие архивировано"
    ),
    responses={
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        401: {"description": "Пользователь не авторизован", "model": ApiErrorResponse},
        403: {"description": "Недостаточно прав", "model": ApiErrorResponse},
        404: {"description": "Объект не найден", "model": ApiErrorResponse},
        409: {"description": "Конфликт. Ресурс уже существует", "model": ApiErrorResponse},
    },
)
async def update_event(
    id: int,
    data: EventCreateSchema,
    current_user: JWTResult = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin_only(current_user)

    stmt = select(EventCatalogueModel).where(EventCatalogueModel.id == id)
    result = await db.execute(stmt)
    event = result.scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Event not found"}
        )

    if event.status != "ARCHIVED":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "FORBIDDEN",
                "message": "You cannot update the status of an event",
            },
        )

    event.key = data.key
    event.description = data.description
    event.category = data.category
    event.requiresExposure = data.requiresExposure
    event.status = data.status
    event.requiredFields = [rf.model_dump() for rf in data.requiredFields]

    await db.commit()
    await db.refresh(event)

    return EventOutSchema.model_validate(event)
