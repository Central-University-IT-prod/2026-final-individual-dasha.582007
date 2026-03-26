import pytest
from dataclasses import dataclass

from domain.target_dsl import DSLError, Parser, parse_rule_string, tokenize
import domain.traffic_hash as th
from domain.metric_utils import ExprEvalError, safe_eval_expr
from domain.scoring_utils import score_exp_to_lib


def test_parse_empty_string_raises():
    with pytest.raises(DSLError):
        parse_rule_string("")


def test_parse_unmatched_parenthesis_raises():
    with pytest.raises(DSLError):
        parse_rule_string("(country == 'ru'")


def test_parse_missing_rhs_raises():
    with pytest.raises(DSLError):
        parse_rule_string("country ==")


def test_parse_in_list_missing_closing_bracket_raises():
    with pytest.raises(DSLError):
        parse_rule_string("country IN ['ru','ee'")


def test_parser_rejects_only_tokens_without_expression():
    # Token stream with just an operator should not parse.
    with pytest.raises(DSLError):
        toks = tokenize("==")
        Parser(toks).parse()


def test_decide_experiment_rejects_empty_options():
    with pytest.raises(ValueError):
        th.decide_experiment(
            subject_key="u1", exp_id=1, version=1, traffic=1.0, options=[], salt="s"
        )


def test_safe_eval_expr_rejects_power_operator():
    with pytest.raises(ExprEvalError):
        safe_eval_expr("a ** 2", {"a": 2.0})


def test_safe_eval_expr_rejects_attribute_access():
    with pytest.raises(ExprEvalError):
        safe_eval_expr("a.__class__", {"a": 1.0})


@dataclass
class FakeLib:
    flagKey: str
    domain: str
    targetMetricId: int | None
    targetRule: str | None
    config: dict


def test_score_exp_to_lib_flag_mismatch_is_much_lower():
    lib = FakeLib(
        flagKey="flagA",
        domain="prod",
        targetMetricId=10,
        targetRule="country == 'ru'",
        config={
            "metrics": [{"metricId": 1}],
            "options": [{"weight": 0.5}, {"weight": 0.5}],
        },
    )
    good = score_exp_to_lib(
        exp_flag_key="flagA",
        exp_domain="prod",
        exp_target_rule="country == 'ru'",
        exp_opt_shape=(2, [0.5, 0.5]),
        exp_metric_ids={1},
        exp_target_metric_id=10,
        lib=lib,
    )
    bad = score_exp_to_lib(
        exp_flag_key="flagB",
        exp_domain="prod",
        exp_target_rule="country == 'ru'",
        exp_opt_shape=(2, [0.5, 0.5]),
        exp_metric_ids={1},
        exp_target_metric_id=10,
        lib=lib,
    )
    assert bad < good
    # should lose at least the strong flag-key points
    assert bad <= good - 30
