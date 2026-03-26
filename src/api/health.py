import asyncio

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from core.db_settings import engine
from core.redis_settings import get_redis

router = APIRouter()


@router.get(
    "/health",
    status_code=status.HTTP_200_OK,
    summary="Liveness probe",
    description=(
        "Проверка «сервис жив».\n\n"
        "Используется для контроля, что процесс запущен и отвечает на HTTP. "
        "Не проверяет внешние зависимости (БД/Redis)."
    ),
)
async def health():
    return {"status": "ok"}


@router.get(
    "/ready",
    status_code=status.HTTP_200_OK,
    summary="Readiness probe (DB + Redis)",
    description=(
        "Проверка «сервис готов принимать нагрузку».\n\n"
        "Проверяет доступность критичных зависимостей."
    ),
)
async def ready():
    checks = {"database": "failed", "redis": "failed"}

    try:
        async with engine.connect() as conn:
            await asyncio.wait_for(conn.execute(text("SELECT 1")), timeout=1.0)

            checks["database"] = "ok"
    except (TimeoutError, SQLAlchemyError):
        pass

    try:
        redis = get_redis()
        await asyncio.wait_for(redis.ping(), timeout=1.0)
        checks["redis"] = "ok"
    except Exception:
        pass

    if all(value == "ok" for value in checks.values()):
        return {"status": "ready", "checks": checks}

    raise HTTPException(status_code=503)
