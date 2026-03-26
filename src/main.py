import asyncio
import contextlib
from contextlib import asynccontextmanager

from core.seed_data import create_seed_data
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from api.approver_groups import router as approver_groups_router
from api.approvers_actions import router as approvers_actions_router
from api.auth import router as auth_router
from api.decisions import router as decisions_router
from api.events import router as events_router
from api.events_for_admin import router as events_for_admin_router
from api.experiments import router as experiments_router
from api.feature_flags import router as feature_flags_router
from api.health import router as health_router
from api.library import router as library_router
from api.metrics import router as metrics_router
from api.reports import router as reports_router
from api.teams import router as teams_router
from api.user import router as user_router
from core.authorization import hash_password
from core.db_settings import asyncSessionLocal
from core.error_handlers import (
    app_error_handler,
    http_exception_handler,
    integrity_error_handler,
    request_validation_exception_handler,
    unhandled_exception_handler,
)
from core.error_utils import AppError
from core.middlewares import observability_middleware
from core.redis_settings import close_redis, init_redis
from core.settings import settings
from domain.workers import guardrails_loop
from models.models import UserModel


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_redis()

    async with asyncSessionLocal() as db:
        res = await db.execute(select(UserModel).where(UserModel.email == settings.admin_email))
        exists = res.scalar_one_or_none()
        if not exists:
            pw = hash_password(settings.admin_password)
            admin = UserModel(
                email=settings.admin_email,
                hashedPassword=pw,
                login=settings.admin_login,
                role="ADMIN",
            )
            db.add(admin)
            await db.commit()

        await create_seed_data(db)

    stop_event = asyncio.Event()
    task = asyncio.create_task(guardrails_loop(stop_event))

    try:
        yield
    finally:
        stop_event.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await close_redis()


app = FastAPI(
    lifespan=lifespan,
    title="A/B Experiments Platform",
    version="1.0.0",
    description=(
        "Backend-платформа экспериментов с контролируемым жизненным циклом, детерминированным runtime-решением и воспроизводимой аналитикой.\n\n"
        "Ключевые компоненты:\n"
        "- Feature Flags: базовые значения и контракт флагов.\n"
        "- Experiments: конфигурация вариантов.\n"
        "- Decide: вычисление варианта для субъекта с выдачей decision_id для последующей атрибуции.\n"
        "- Events: массовый ingest, дедупликация, валидация по каталогу и привязка событий к decision_id.\n"
        "- Library: богатый архив экспериментов с поиском и подбором похожих вариантов.\n"
        "- Reports & Guardrails: расчёт метрик по вариантам и контроль отклонений (pause/rollback).\n\n"
        "Инварианты:\n"
        "- При неизменной конфигурации decide является детерминированным.\n"
        "- Внутри эксперимента соблюдается stickiness.\n"
        "- События не учитываются дважды (dedup) и атрибутируются по decision_id.\n"
    ),
)

app.middleware("http")(observability_middleware)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(feature_flags_router)
app.include_router(metrics_router)
app.include_router(events_for_admin_router)
app.include_router(experiments_router)
app.include_router(teams_router)
app.include_router(approver_groups_router)
app.include_router(approvers_actions_router)
app.include_router(decisions_router)
app.include_router(events_router)
app.include_router(reports_router)
app.include_router(library_router)

app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, request_validation_exception_handler)
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(IntegrityError, integrity_error_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)
