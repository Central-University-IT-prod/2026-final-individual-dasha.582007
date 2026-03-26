from datetime import datetime, timezone

import pytest

from domain.metric_utils import ExprEvalError, compare, iter_buckets, safe_eval_expr


def test_safe_eval_expr_constant():
    assert safe_eval_expr("1", {}) == 1.0


def test_safe_eval_expr_arithmetic_with_vars():
    assert safe_eval_expr("a + b * 2", {"a": 1.0, "b": 3.0}) == 7.0


def test_safe_eval_expr_unary_minus():
    assert safe_eval_expr("-a", {"a": 2.0}) == -2.0


def test_safe_eval_expr_unknown_var_raises():
    with pytest.raises(ExprEvalError):
        safe_eval_expr("a + b", {"a": 1.0})


def test_safe_eval_expr_invalid_syntax_raises():
    with pytest.raises(ExprEvalError):
        safe_eval_expr("a +", {"a": 1.0})


def test_safe_eval_expr_none_propagates():
    assert safe_eval_expr("a + b", {"a": None, "b": 1.0}) is None
    assert safe_eval_expr("a * 2", {"a": None}) is None


def test_safe_eval_expr_divide_by_zero_returns_none():
    assert safe_eval_expr("a / 0", {"a": 1.0}) is None
    assert safe_eval_expr("a / b", {"a": 1.0, "b": 0.0}) is None


def test_safe_eval_expr_rejects_unsupported_nodes():
    # Function call is not supported
    with pytest.raises(ExprEvalError):
        safe_eval_expr("abs(a)", {"a": 1.0})


def test_iter_buckets_exact_division():
    start = datetime(2026, 2, 24, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 2, 24, 1, 0, tzinfo=timezone.utc)
    buckets = list(iter_buckets(start, end, bucket_minutes=15))
    assert len(buckets) == 4
    assert buckets[0][0] == start
    assert buckets[-1][1] == end


def test_iter_buckets_last_bucket_partial():
    start = datetime(2026, 2, 24, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 2, 24, 0, 10, tzinfo=timezone.utc)
    buckets = list(iter_buckets(start, end, bucket_minutes=15))
    assert buckets == [(start, end)]


def test_compare_all_ops():
    assert compare(">", 2, 1) is True
    assert compare(">=", 2, 2) is True
    assert compare("<", 1, 2) is True
    assert compare("<=", 2, 2) is True
    assert compare("==", 2, 2) is True
    assert compare("!=", 2, 3) is True


def test_compare_unknown_op_raises():
    with pytest.raises(ValueError):
        compare("~~", 1, 1)
