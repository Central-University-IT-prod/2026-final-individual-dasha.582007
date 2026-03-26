from dataclasses import dataclass

from domain.scoring_utils import (
    jaccard,
    metric_ids_from_rows,
    option_shape_from_rows,
    score_exp_to_lib,
    tokenize_rule,
)


def test_tokenize_rule_none_empty():
    assert tokenize_rule(None) == set()
    assert tokenize_rule("") == set()


def test_tokenize_rule_splits_and_filters_short_tokens():
    assert tokenize_rule("a bb ccc dddd") == {"ccc", "dddd"}


def test_tokenize_rule_strips_punctuation():
    s = "(country == 'ru'), platform == ios; age >= 18"
    toks = tokenize_rule(s)
    assert "country" in toks
    assert "platform" in toks
    assert "age" in toks


def test_jaccard_both_empty_is_one():
    assert jaccard(set(), set()) == 1.0


def test_jaccard_one_empty_is_zero():
    assert jaccard({"a"}, set()) == 0.0


def test_jaccard_overlap():
    assert jaccard({"a", "b"}, {"b", "c"}) == 1 / 3


def test_option_shape_from_rows_sorts_and_counts():
    cnt, ws = option_shape_from_rows([0.7, 0.1, 0.2])
    assert cnt == 3
    assert ws == [0.1, 0.2, 0.7]


def test_metric_ids_from_rows_casts_to_int_set():
    assert metric_ids_from_rows([1, 2, 2, 3]) == {1, 2, 3}


@dataclass
class FakeLib:
    flagKey: str
    domain: str
    targetMetricId: int | None
    targetRule: str | None
    config: dict


def test_score_exp_to_lib_strong_signals_match():
    lib = FakeLib(
        flagKey="flag",
        domain="prod",
        targetMetricId=10,
        targetRule="country == 'ru'",
        config={
            "metrics": [{"metricId": 1}],
            "options": [{"weight": 0.5}, {"weight": 0.5}],
        },
    )
    score = score_exp_to_lib(
        exp_flag_key="flag",
        exp_domain="prod",
        exp_target_rule="country == 'ru'",
        exp_opt_shape=(2, [0.5, 0.5]),
        exp_metric_ids={1},
        exp_target_metric_id=10,
        lib=lib,
    )
    assert score >= 40 + 15 + 15


def test_score_exp_to_lib_target_rule_similarity_adds_points():
    lib = FakeLib(
        flagKey="flag",
        domain="prod",
        targetMetricId=None,
        targetRule="country == 'ru' AND platform == 'ios'",
        config={"metrics": [], "options": []},
    )
    s1 = score_exp_to_lib(
        exp_flag_key="flag",
        exp_domain="prod",
        exp_target_rule="country == 'ru'",
        exp_opt_shape=(0, []),
        exp_metric_ids=set(),
        exp_target_metric_id=None,
        lib=lib,
    )
    s2 = score_exp_to_lib(
        exp_flag_key="flag",
        exp_domain="prod",
        exp_target_rule="subscription == 'pro'",
        exp_opt_shape=(0, []),
        exp_metric_ids=set(),
        exp_target_metric_id=None,
        lib=lib,
    )
    assert s1 > s2


def test_score_exp_to_lib_option_shape_points():
    lib = FakeLib(
        flagKey="flag",
        domain="prod",
        targetMetricId=None,
        targetRule=None,
        config={"options": [{"weight": 0.7}, {"weight": 0.3}]},
    )
    score = score_exp_to_lib(
        exp_flag_key="flag",
        exp_domain="prod",
        exp_target_rule=None,
        exp_opt_shape=(2, [0.3, 0.7]),
        exp_metric_ids=set(),
        exp_target_metric_id=None,
        lib=lib,
    )
    # 40 flag + 15 domain + at least some option shape points
    assert score >= 55
