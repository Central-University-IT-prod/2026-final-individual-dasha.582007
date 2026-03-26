from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


def _sha256_int(s: str) -> int:
    h = hashlib.sha256(s.encode("utf-8")).digest()
    return int.from_bytes(h, byteorder="big", signed=False)


def hash_to_unit_interval(key: str) -> float:
    x = _sha256_int(key)
    return x / 2**256


def is_in_traffic(
    *,  # зачем тут *
    subject_key: str,
    exp_id: int,
    version: int,
    traffic: float,
    salt: str,
) -> bool:
    if traffic <= 0:
        return False
    if traffic == 1:
        return True

    k = f"{salt}|traffic|exp:{exp_id}|v:{version}|sub:{subject_key}"
    r = hash_to_unit_interval(k)
    return r < traffic


@dataclass(frozen=True)
class Option:
    id: int
    weight: float  # в долях от ВСЕЙ аудитории, как в ТЗ (сумма = traffic)
    value: Any


def choose_option(
    *,
    subject_key: str,
    exp_id: int,
    version: int,
    traffic: float,
    options: Sequence[Option],
    salt: str,
) -> Option:
    if not options:
        raise ValueError("No options provided")

    if traffic <= 0:
        raise ValueError("traffic must be > 0 to choose an option")

    weights = [float(o.weight) for o in options]

    # защита от отрицательных/нулевых
    if any(w < 0 for w in weights):
        raise ValueError("Option weights must be >= 0")

    total = sum(weights)

    if total <= 0:
        raise ValueError("Sum of option weights must be > 0")

    probs = [w / total for w in weights]  # сумма = 1

    # выбор варианта
    k = f"{salt}|option|exp:{exp_id}|v:{version}|sub:{subject_key}"
    r = hash_to_unit_interval(k)  # [0,1)

    # кумулятивный выбор по интервалам
    acc = 0.0
    for opt, p in zip(options, probs, strict=False):
        acc += p
        if r < acc:
            return opt

    # из-за float может не попасть ровно в 1.0 -> вернем последний вариант
    return options[-1]


@dataclass(frozen=True)
class DecideResult:
    experiment_applied: bool
    option: Option | None  # None если не применился


def decide_experiment(
    *,
    subject_key: str,
    exp_id: int,
    version: int,
    traffic: float,
    options: Sequence[Option],
    salt: str,
) -> DecideResult:
    if not is_in_traffic(
        subject_key=subject_key,
        exp_id=exp_id,
        version=version,
        traffic=traffic,
        salt=salt,
    ):
        return DecideResult(False, None)

    opt = choose_option(
        subject_key=subject_key,
        exp_id=exp_id,
        version=version,
        traffic=traffic,
        options=options,
        salt=salt,
    )
    return DecideResult(True, opt)
