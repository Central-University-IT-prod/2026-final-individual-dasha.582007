from models.models import ExperimentLibraryModel


def tokenize_rule(s: str | None):
    if not s:
        return set()
    s = s.lower()
    for ch in "()[],;":
        s = s.replace(ch, " ")
    return {t for t in s.split() if len(t) >= 3}


# похожесть 2 множеств
def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# кол-во вариантов + веса
def option_shape_from_rows(weights: list[float]) -> tuple[int, list[float]]:
    ws = sorted(float(w) for w in weights)
    return (len(ws), ws)


def metric_ids_from_rows(metric_ids: list[int]) -> set[int]:
    return {int(x) for x in metric_ids}


def score_exp_to_lib(
    exp_flag_key: str,
    exp_domain: str,
    exp_target_rule: str | None,
    exp_opt_shape: tuple[int, list[float]],
    exp_metric_ids: set[int],
    exp_target_metric_id: int | None,
    lib: ExperimentLibraryModel,
) -> float:
    score = 0.0

    # сильные признаки
    if exp_flag_key and lib.flagKey == exp_flag_key:
        score += 40.0
    if exp_domain and lib.domain == exp_domain:
        score += 15.0

    # метрики
    if exp_target_metric_id is not None and lib.targetMetricId == exp_target_metric_id:
        score += 15.0

    if exp_metric_ids:
        lib_metric_ids: set[int] = set()
        cfg = lib.config if isinstance(lib.config, dict) else {}
        ms = cfg.get("metrics")
        if isinstance(ms, list):
            for m in ms:
                if isinstance(m, dict) and isinstance(m.get("metricId"), int):
                    lib_metric_ids.add(m["metricId"])
        score += 10.0 * jaccard(exp_metric_ids, lib_metric_ids)

    # таргет
    score += 10.0 * jaccard(tokenize_rule(exp_target_rule), tokenize_rule(lib.targetRule))

    # структура вариантов
    r_cnt, r_w = exp_opt_shape
    lib_cnt, lib_w = (0, [])
    cfg = lib.config if isinstance(lib.config, dict) else {}
    opts = cfg.get("options")
    if isinstance(opts, list):
        weights = []
        for o in opts:
            if isinstance(o, dict) and isinstance(o.get("weight"), (int, float)):
                weights.append(float(o["weight"]))
        weights.sort()
        lib_cnt, lib_w = (len(opts), weights)

    if r_cnt and lib_cnt and r_cnt == lib_cnt:
        score += 5.0
    if r_w and lib_w and len(r_w) == len(lib_w):
        dist = sum(abs(a - b) for a, b in zip(r_w, lib_w, strict=False))
        score += max(0.0, 5.0 - 5.0 * min(dist, 1.0))

    return score
