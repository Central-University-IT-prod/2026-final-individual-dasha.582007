import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.models import DecisionsModel, ExperimentModel

ACTIVE_STATUSES = ("RUNNING", "PAUSED")


def now_utc() -> datetime:
    return datetime.now(UTC)


def tie_hash(user_id: str, domain: str, exp_id: int, version: int) -> int:
    raw = f"{settings.decision_salt}|tie|u:{user_id}|d:{domain}|e:{exp_id}|v:{version}".encode()
    return int(hashlib.sha256(raw).hexdigest(), 16)


@dataclass(frozen=True)
class Candidate:
    flag_key: str
    flag_default: Any

    exp_id: int
    version: int
    domain: str
    priority: int

    option_id: int
    option_value: Any

    existing: bool  # true если уже есть решение


async def latest_decisions_map(
    db: AsyncSession, user_id: str
) -> dict[tuple[int, int], DecisionsModel]:
    # Последнее решение (по max(id)) для каждой пары (expId, version)
    subq = (
        select(
            DecisionsModel.expId.label("expId"),
            DecisionsModel.version.label("version"),
            func.max(DecisionsModel.id).label("mx_id"),
        )
        .where(DecisionsModel.userId == user_id)
        .group_by(DecisionsModel.expId, DecisionsModel.version)
        .subquery()
    )

    rows = (
        (
            await db.execute(
                select(DecisionsModel).join(
                    subq,
                    and_(
                        DecisionsModel.expId == subq.c.expId,
                        DecisionsModel.version == subq.c.version,
                        DecisionsModel.id == subq.c.mx_id,
                    ),
                )
            )
        )
        .scalars()
        .all()
    )

    return {(d.expId, d.version): d for d in rows}


async def domain_locks_and_active_count(
    db: AsyncSession, user_id: str
) -> tuple[dict[str, tuple[int, int]], int]:
    """
    domain_lock: domain -> (expId, version) где пользователь уже "в эксперименте" (есть decision),
    и эксперимент активный по статусу.
    active_count: сколько distinct (expId, version) активных у пользователя.
    """
    rows = (
        await db.execute(
            select(
                distinct(DecisionsModel.expId),
                DecisionsModel.version,
                ExperimentModel.domain,
            )
            .join(ExperimentModel, ExperimentModel.id == DecisionsModel.expId)
            .where(
                DecisionsModel.userId == user_id,
                ExperimentModel.isActive.is_(True),
                ExperimentModel.status.in_(ACTIVE_STATUSES),
            )
        )
    ).all()

    lock: dict[str, tuple[int, int]] = {}
    seen: set[tuple[int, int]] = set()
    for exp_id, ver, domain in rows:
        seen.add((exp_id, ver))
        lock.setdefault(domain, (exp_id, ver))

    return lock, len(seen)
