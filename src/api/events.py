from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import and_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.events import EventIngestResponse, EventItemError, EventRegisterListSchema
from api.schemas.openapi import ApiErrorResponse
from core.db_settings import get_db
from domain.events_utils import validate_fields_spec
from models.models import DecisionsModel, EventCatalogueModel, EventsModel

router = APIRouter(prefix="/api/v1/events", tags=["Events"])

EXPOSURE_KEY = "EXPOSURE"
ATTRIBUTION_MAX_DELAY = timedelta(days=7)


@router.post(
    "",
    response_model=EventIngestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register event",
    description=(
        "Регистрация и обработка приходящих событий\n"
        "- Крепление событий к decision_id\n"
        "- Учтены дедуп, задержки и уникальность приходящих событий, что позволяет получить качественную аналитику"
    ),
    responses={400: {"description": "Невалидный JSON", "model": ApiErrorResponse}},
)
async def create_event(payload: EventRegisterListSchema, db: AsyncSession = Depends(get_db)):
    items = payload.items

    if not items:
        return EventIngestResponse(accepted=0, duplicates=0, rejected=0, errors=[])

    # подтянули каталог типов событий одним запросом
    keys = {i.eventKey for i in items}
    cats_res = await db.execute(
        select(EventCatalogueModel).where(EventCatalogueModel.key.in_(keys))
    )
    cats = cats_res.scalars().all()
    catalogue_by_key = {c.key: c for c in cats}

    # Подтянули decisions одним запросом
    decision_ids = {i.decisionId for i in items}
    decs_res = await db.execute(select(DecisionsModel).where(DecisionsModel.id.in_(decision_ids)))
    decs = decs_res.scalars().all()
    decisions_by_id = {d.id: d for d in decs}

    # exposure уже в БД
    exposure_res = await db.execute(
        select(EventsModel.decisionId).where(
            EventsModel.eventKey == EXPOSURE_KEY,
            EventsModel.decisionId.in_(decision_ids),
        )
    )
    exposure_decision_ids = set(exposure_res.scalars().all())

    # если exposure в этой же пачке
    exposure_in_batch = {i.decisionId for i in items if i.eventKey == EXPOSURE_KEY}

    exposure_time_in_batch: dict[int, Any] = {}
    for i in items:
        if i.eventKey == EXPOSURE_KEY:
            prev = exposure_time_in_batch.get(i.decisionId)
            exposure_time_in_batch[i.decisionId] = (
                i.occurredAt if prev is None else max(prev, i.occurredAt)
            )

    accepted = 0
    duplicates = 0
    rejected = 0
    errors: list[EventItemError] = []

    rows_to_insert = []

    # валидация + формирование строк на вставку
    for idx, item in enumerate(items):
        cat = catalogue_by_key.get(item.eventKey)

        if not cat or cat.status != "ACTIVE":
            rejected += 1
            errors.append(
                EventItemError(
                    index=idx,
                    code="UNKNOWN_EVENT_TYPE",
                    message="eventKey not found or not ACTIVE",
                )
            )
            continue

        # decision
        dec = decisions_by_id.get(item.decisionId)
        if not dec:
            rejected += 1
            errors.append(
                EventItemError(
                    index=idx,
                    code="UNKNOWN_DECISION",
                    message="decisionId not found",
                )
            )
            continue

        # required fields
        required_fields = cat.requiredFields or []
        if not validate_fields_spec(required_fields, item.props):
            rejected += 1
            errors.append(
                EventItemError(
                    index=idx,
                    code="MISSING_REQUIRED_FIELDS",
                    message="props missing required fields",
                )
            )
            continue

        #  isAttributed (pending logic)
        if item.eventKey == EXPOSURE_KEY:
            is_attributed = True
        else:
            if not cat.requiresExposure:
                is_attributed = True
            else:
                batch_exposure_time = exposure_time_in_batch.get(item.decisionId)

                if batch_exposure_time is not None:
                    is_attributed = item.occurredAt >= batch_exposure_time

                elif item.decisionId in exposure_decision_ids:
                    # минимальный безопасный вариант
                    is_attributed = True

                else:
                    is_attributed = False

        rows_to_insert.append(
            {
                "eventId": item.eventId,
                "decisionId": item.decisionId,
                "eventKey": item.eventKey,
                "expId": dec.expId,
                "expVersion": dec.version,
                "optionId": dec.optionId,
                "occurredAt": item.occurredAt,
                "props": item.props,
                "isAttributed": is_attributed,
            }
        )

    # bulk insert с дедупом
    inserted_rows = []
    if rows_to_insert:
        stmt = (
            pg_insert(EventsModel)
            .values(rows_to_insert)
            .on_conflict_do_nothing(index_elements=["eventId"])
            .returning(
                EventsModel.eventId,
                EventsModel.decisionId,
                EventsModel.eventKey,
                EventsModel.occurredAt,
            )
        )

        res = await db.execute(stmt)
        inserted_rows = res.all()

        accepted = len(inserted_rows)
        duplicates = len(rows_to_insert) - accepted

    # дожим pending при реально вставленных exposure
    if inserted_rows:
        # собираем exposure, которые реально вставились
        exposure_time_by_decision: dict[int, Any] = {}

        for event_id, decision_id, event_key, occurred_at in inserted_rows:
            if event_key == EXPOSURE_KEY:
                prev = exposure_time_by_decision.get(decision_id)
                exposure_time_by_decision[decision_id] = (
                    occurred_at if prev is None else max(prev, occurred_at)
                )

        # для каждого decisionId с новым exposure
        for decision_id, exposure_time in exposure_time_by_decision.items():
            window_start = exposure_time
            window_end = exposure_time + ATTRIBUTION_MAX_DELAY

            await db.execute(
                update(EventsModel)
                .where(
                    and_(
                        EventsModel.decisionId == decision_id,
                        EventsModel.isAttributed.is_(False),
                        EventsModel.eventKey != EXPOSURE_KEY,
                        EventsModel.occurredAt >= window_start,
                        EventsModel.occurredAt <= window_end,
                    )
                )
                .values(isAttributed=True)
            )

    await db.commit()

    return EventIngestResponse(
        accepted=accepted,
        duplicates=duplicates,
        rejected=rejected,
        errors=errors,
    )
