import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.db_settings import asyncSessionLocal
from domain.metric_utils import compare, compute_metric_value
from models.models import (
    EventsModel,
    ExperimentModel,
    GuardRailModel,
    GuardRailTriggerModel,
    MetricsCatalogueModel,
)

CHECK_INTERVAL_SECONDS = 15
TRIGGER_COOLDOWN_SECONDS = 60
MIN_EVENTS_DEFAULT = 10  # снижено специально для демо


async def recently_triggered(
    db: AsyncSession,
    *,
    guardrail_id: int,
    exp_id: int,
    exp_version: int,
    now: datetime,
) -> bool:
    since = now - timedelta(seconds=TRIGGER_COOLDOWN_SECONDS)
    q = (
        select(func.count())
        .select_from(GuardRailTriggerModel)
        .where(
            and_(
                GuardRailTriggerModel.guardRailId == guardrail_id,
                GuardRailTriggerModel.expId == exp_id,
                GuardRailTriggerModel.expVersion == exp_version,
                GuardRailTriggerModel.triggeredAt >= since,
            )
        )
    )
    return (await db.scalar(q) or 0) > 0


def apply_action(exp: ExperimentModel, action: str) -> None:
    action_u = (action or "").strip().upper()

    if action_u == "PAUSE":
        exp.status = "PAUSED"
        return

    if action_u in ("ROLLBACK", "ROLLBACK_TO_CONTROL"):
        exp.status = "COMPLETED"
        if hasattr(exp, "outcome"):
            exp.outcome = "ROLLBACK"
        return

    raise ValueError(f"unknown action: {action}")


async def write_trigger_log(
    db: AsyncSession,
    *,
    gr: GuardRailModel,
    exp: ExperimentModel,
    metric_key: str,
    actual_value: float,
    window_from: datetime,
    window_to: datetime,
) -> None:
    payload = GuardRailTriggerModel(
        guardRailId=gr.id,
        expId=exp.id,
        expVersion=exp.version,
        metricKey=metric_key,
        comparison=gr.comparison,
        threshold=gr.threshold,
        windowMinutes=gr.windowMinutes,
        action=gr.action,
        actualValue=float(actual_value),
        context={
            "from": window_from.isoformat().replace("+00:00", "Z"),
            "to": window_to.isoformat().replace("+00:00", "Z"),
        },
    )

    if hasattr(payload, "triggeredAt") and getattr(payload, "triggeredAt", None) is None:
        payload.triggeredAt = datetime.now(UTC)

    db.add(payload)


async def check_guardrails_once(db: AsyncSession) -> None:
    now = datetime.now(UTC)

    running_exps = (
        (await db.execute(select(ExperimentModel).where(ExperimentModel.status == "RUNNING")))
        .scalars()
        .all()
    )

    for exp in running_exps:
        rows = (
            await db.execute(
                select(GuardRailModel, MetricsCatalogueModel)
                .join(
                    MetricsCatalogueModel,
                    MetricsCatalogueModel.id == GuardRailModel.metricId,
                )
                .where(GuardRailModel.experimentId == exp.id)
            )
        ).all()

        if not rows:
            continue

        for gr, metric in rows:
            if await recently_triggered(
                db,
                guardrail_id=gr.id,
                exp_id=exp.id,
                exp_version=exp.version,
                now=now,
            ):
                continue

            window_from = now - timedelta(minutes=int(gr.windowMinutes))
            window_to = now

            events_cnt = await db.scalar(
                select(func.count())
                .select_from(EventsModel)  # импортни EventsModel
                .where(
                    EventsModel.expId == exp.id,
                    EventsModel.expVersion == exp.version,
                    EventsModel.occurredAt >= window_from,
                    EventsModel.occurredAt < window_to,
                )
            )

            if (events_cnt or 0) < MIN_EVENTS_DEFAULT:
                continue

            actual = await compute_metric_value(
                db,
                aggregation=metric.aggregation,
                exp_id=exp.id,
                exp_version=exp.version,
                option_id=None,
                occurred_from=window_from,
                occurred_to=window_to,
            )

            if actual is None:
                continue

            if not compare(gr.comparison, float(actual), float(gr.threshold)):
                continue

            exp_locked = await db.scalar(
                select(ExperimentModel).where(ExperimentModel.id == exp.id).with_for_update()
            )

            if not exp_locked:
                continue

            if exp_locked.status != "RUNNING":
                continue

            apply_action(exp_locked, gr.action)
            await write_trigger_log(
                db,
                gr=gr,
                exp=exp_locked,
                metric_key=metric.key,
                actual_value=float(actual),
                window_from=window_from,
                window_to=window_to,
            )

            await db.commit()


async def guardrails_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        async with asyncSessionLocal() as db:
            try:
                await check_guardrails_once(db)
            except Exception:
                await db.rollback()

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=CHECK_INTERVAL_SECONDS)
        except TimeoutError:
            continue
