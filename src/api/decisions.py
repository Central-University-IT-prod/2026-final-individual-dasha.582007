from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from api.schemas.decisions import DecideRequest, DecisionOutListSchema, DecisionOutSchema
from api.schemas.openapi import ApiErrorResponse
from core.db_settings import get_db
from core.settings import settings
from domain.decide import (
    Candidate,
    domain_locks_and_active_count,
    latest_decisions_map,
    now_utc,
    tie_hash,
)
from domain.target_dsl import validate_target
from domain.traffic_hash import Option, decide_experiment
from models.models import DecisionsModel, ExperimentModel, FeatureFlagModel

MAX_ACTIVE_EXPERIMENTS_PER_USER = 2

router = APIRouter(prefix="/api/v1", tags=["Decisions runtime"])


@router.post(
    "/decide",
    status_code=status.HTTP_200_OK,
    response_model=DecisionOutListSchema,
    summary="Decision runtime method",
    description=(
        "Получение решения для экспериментов для конкретного пользователя\n"
        "- Решения принимаются в соответствии с traffic, target rules\n"
        "- Разруливаются конфликты по доменам\n"
        "- Детерменированные решения и stickiness"
    ),
    responses={400: {"description": "Невалидный JSON", "model": ApiErrorResponse}},
)
async def decide(
    data: DecideRequest,
    db: AsyncSession = Depends(get_db),
):
    user_id = data.attrs.id

    # флаги пачкой
    flags = (
        (
            await db.execute(
                select(FeatureFlagModel).where(
                    FeatureFlagModel.key.in_(data.flagKeys),
                    FeatureFlagModel.isActive.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )

    flags_by_key: dict[str, FeatureFlagModel] = {f.key: f for f in flags}

    for k in data.flagKeys:
        if k not in flags_by_key:
            raise HTTPException(
                status_code=404,
                detail={"code": "FLAG_NOT_FOUND", "message": f"Flag '{k}' not found"},
            )

    flag_ids = [f.id for f in flags]
    flag_id_by_key = {f.key: f.id for f in flags}

    # running эксперименты по этим флагам + options
    exps = (
        (
            await db.execute(
                select(ExperimentModel)
                .options(selectinload(ExperimentModel.options))
                .where(
                    ExperimentModel.flagId.in_(flag_ids),
                    ExperimentModel.isActive.is_(True),
                    ExperimentModel.status == "RUNNING",
                )
            )
        )
        .scalars()
        .all()
    )

    exp_by_flag_id: dict[int, ExperimentModel] = {e.flagId: e for e in exps}

    # занятые слоты и domain-lock по уже существующим решениям
    domain_lock, active_count = await domain_locks_and_active_count(db, user_id)
    free_slots = max(0, MAX_ACTIVE_EXPERIMENTS_PER_USER - active_count)

    last_decisions = await latest_decisions_map(db, user_id)

    # заготовка ответа дефолтами
    out: dict[str, DecisionOutSchema] = {}
    for fk in data.flagKeys:
        flag = flags_by_key[fk]
        out[fk] = DecisionOutSchema(
            decisionId=None,
            flagKey=fk,
            value=flag.defaultValue,
            experimentApplied=False,
            status="DEFAULT",
        )

    # собираем кандидатов existing и new отдельно
    existing_candidates: list[Candidate] = []
    new_candidates: list[Candidate] = []

    class _UserLike:
        __slots__ = ("country", "platform", "age", "subscription", "role", "appVersion")

        def __init__(self, attrs):
            self.country = attrs.country
            self.platform = attrs.platform
            self.age = attrs.age
            self.subscription = attrs.subscription
            self.role = attrs.role
            self.appVersion = attrs.appVersion

    user_like = _UserLike(data.attrs)

    for flag_key in data.flagKeys:
        flag = flags_by_key[flag_key]
        exp = exp_by_flag_id.get(flag_id_by_key[flag_key])
        if exp is None:
            continue  # default уже стоит

        exp_pair = (exp.id, exp.version)

        # если домен locked на другой эксперимент в этом домене новые не даём
        locked = domain_lock.get(exp.domain)
        if locked is not None and locked != exp_pair:
            out[flag_key] = DecisionOutSchema(
                decisionId=None,
                flagKey=flag_key,
                value=flag.defaultValue,
                experimentApplied=False,
                status="DOMAIN_LOCKED",
            )
            continue

        # если уже есть решение по этому exp/version - sticky кандидат
        prev = last_decisions.get(exp_pair)
        if prev is not None:
            existing_candidates.append(
                Candidate(
                    flag_key=flag_key,
                    flag_default=flag.defaultValue,
                    exp_id=exp.id,
                    version=exp.version,
                    domain=exp.domain,
                    priority=int(exp.priority or 100),
                    option_id=prev.optionId,
                    option_value=prev.value,
                    existing=True,
                )
            )
            continue

        # таргет
        if exp.targetRule:
            try:
                ok = validate_target(exp.targetRule, user_like)
            except Exception:
                out[flag_key] = DecisionOutSchema(
                    decisionId=None,
                    flagKey=flag_key,
                    value=flag.defaultValue,
                    experimentApplied=False,
                    status="TARGET_ERROR",
                )
                continue

            if not ok:
                out[flag_key] = DecisionOutSchema(
                    decisionId=None,
                    flagKey=flag_key,
                    value=flag.defaultValue,
                    experimentApplied=False,
                    status="TARGET_MISS",
                )
                continue

        options = [Option(id=o.id, weight=float(o.weight), value=o.value) for o in exp.options]
        res = decide_experiment(
            subject_key=user_id,
            exp_id=exp.id,
            version=exp.version,
            traffic=float(exp.traffic),
            options=options,
            salt=settings.decision_salt,
        )

        if not res.experiment_applied or res.option is None:
            out[flag_key] = DecisionOutSchema(
                decisionId=None,
                flagKey=flag_key,
                value=flag.defaultValue,
                experimentApplied=False,
                status="TRAFFIC_MISS",
            )
            continue

        new_candidates.append(
            Candidate(
                flag_key=flag_key,
                flag_default=flag.defaultValue,
                exp_id=exp.id,
                version=exp.version,
                domain=exp.domain,
                priority=int(exp.priority or 100),
                option_id=res.option.id,
                option_value=res.option.value,
                existing=False,
            )
        )

    # cначала применяем existing
    created: list[tuple[str, DecisionsModel]] = []
    for c in existing_candidates:
        dec = DecisionsModel(
            userId=user_id,
            expId=c.exp_id,
            version=c.version,
            optionId=c.option_id,
            value=c.option_value,
            exposedAt=now_utc(),
            conflict=None,
        )
        db.add(dec)
        created.append((c.flag_key, dec))

        out[c.flag_key] = DecisionOutSchema(
            decisionId=None,
            flagKey=c.flag_key,
            value=c.option_value,
            experimentApplied=True,
            status="STICKY",
        )

    if created:
        await db.flush()
        for fk, dec in created:
            out[fk].decisionId = dec.id

    # новые кандидаты: domain-group - winner per domain - limit by free_slots
    if free_slots <= 0:
        for c in new_candidates:
            out[c.flag_key] = DecisionOutSchema(
                decisionId=None,
                flagKey=c.flag_key,
                value=c.flag_default,
                experimentApplied=False,
                status="LIMIT_REACHED",
            )
        await db.commit()
        return DecisionOutListSchema(items=[out[k] for k in data.flagKeys])

    # в каждом домене выбираем 1 победителя (priority ASC, tie-hash ASC)
    by_domain: dict[str, list[Candidate]] = {}
    for c in new_candidates:
        if domain_lock.get(c.domain) is not None:
            out[c.flag_key] = DecisionOutSchema(
                decisionId=None,
                flagKey=c.flag_key,
                value=c.flag_default,
                experimentApplied=False,
                status="DOMAIN_LOCKED",
            )
            continue
        by_domain.setdefault(c.domain, []).append(c)

    domain_winners: list[Candidate] = []
    domain_losers_by_winner: dict[tuple[int, int], list[tuple[int, int]]] = {}

    for domain, lst in by_domain.items():
        lst_sorted = sorted(
            lst,
            key=lambda x: (x.priority, tie_hash(user_id, domain, x.exp_id, x.version)),
        )
        winner = lst_sorted[0]
        domain_winners.append(winner)

        losers = [(z.exp_id, z.version) for z in lst_sorted[1:]]
        if losers:
            domain_losers_by_winner[(winner.exp_id, winner.version)] = losers

        for lo in lst_sorted[1:]:
            out[lo.flag_key] = DecisionOutSchema(
                decisionId=None,
                flagKey=lo.flag_key,
                value=lo.flag_default,
                experimentApplied=False,
                status="DOMAIN_CONFLICT_LOST",
            )

    # если доменов-победителей больше чем свободных слотов - гонка по priority/tie-hash
    chosen = sorted(
        domain_winners,
        key=lambda x: (x.priority, tie_hash(user_id, x.domain, x.exp_id, x.version)),
    )[:free_slots]

    chosen_set = {(c.exp_id, c.version) for c in chosen}

    for c in domain_winners:
        if (c.exp_id, c.version) not in chosen_set:
            out[c.flag_key] = DecisionOutSchema(
                decisionId=None,
                flagKey=c.flag_key,
                value=c.flag_default,
                experimentApplied=False,
                status="LIMIT_LOST",
            )

    # создаём decisions для chosen
    created_new: list[tuple[str, DecisionsModel]] = []
    for c in chosen:
        losers = domain_losers_by_winner.get((c.exp_id, c.version))
        conflict_payload = None
        if losers:
            conflict_payload = [{"type": "DOMAIN", "domain": c.domain, "dropped": losers}]

        dec = DecisionsModel(
            userId=user_id,
            expId=c.exp_id,
            version=c.version,
            optionId=c.option_id,
            value=c.option_value,
            exposedAt=now_utc(),
            conflict=conflict_payload,
        )
        db.add(dec)
        created_new.append((c.flag_key, dec))

        out[c.flag_key] = DecisionOutSchema(
            decisionId=None,
            flagKey=c.flag_key,
            value=c.option_value,
            experimentApplied=True,
            status="APPLIED",
        )

    if created_new:
        await db.flush()
        for fk, dec in created_new:
            out[fk].decisionId = dec.id

    await db.commit()
    return DecisionOutListSchema(items=[out[k] for k in data.flagKeys])
