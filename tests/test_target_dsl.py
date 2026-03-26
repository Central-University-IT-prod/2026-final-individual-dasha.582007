import pytest

from domain.target_dsl import (
    DSLError,
    Parser,
    eval_ast,
    parse_rule_string,
    tokenize,
    validate_rule_semantics,
)


def test_tokenize_basic_ident_op_string():
    toks = tokenize("country == 'russia'")
    assert [t.type for t in toks[:3]] == ["IDENT", "OP", "STRING"]
    assert toks[0].value == "country"
    assert toks[1].value == "=="
    assert toks[2].value == "russia"


def test_tokenize_number_bool_date():
    # Date literal without quotes is not tokenized ("-" breaks number parsing).
    # Use a quoted date string instead.
    toks = tokenize("age >= 18 AND isActive == TRUE AND country == '2026-02-24'")
    types = [t.type for t in toks]
    assert "NUMBER" in types
    assert "BOOL" in types
    assert "STRING" in types


def test_tokenize_not_in_as_single_op():
    toks = tokenize("country NOT IN ['ru','ee']")
    op = [t for t in toks if t.type == "OP"][0]
    assert op.value == "NOT IN"


def test_tokenize_unclosed_string_raises():
    with pytest.raises(DSLError):
        tokenize("country == 'ru")


def test_tokenize_unexpected_char_raises():
    with pytest.raises(DSLError):
        tokenize("country == @")


def test_parse_unknown_field_raises():
    with pytest.raises(DSLError):
        parse_rule_string("unknown == 'x'")


def test_parse_unknown_operator_raises():
    with pytest.raises(DSLError):
        parse_rule_string("country ~= 'ru'")


def test_parse_parentheses():
    ast = parse_rule_string("(country == 'ru')")
    assert ast is not None


def test_parse_and_or_precedence_and_binds_tighter():
    ast = parse_rule_string("country == 'ru' OR platform == 'ios' AND age >= 18")
    # OR at the root: A OR (B AND C)
    assert ast.__class__.__name__ == "Or"
    assert ast.right.__class__.__name__ == "And"


def test_eval_simple_eq_true():
    ast = parse_rule_string("country == 'ru'")
    assert eval_ast(ast, {"country": "ru"}) is True


def test_eval_simple_eq_false_on_missing():
    ast = parse_rule_string("country == 'ru'")
    assert eval_ast(ast, {}) is False


def test_eval_int_comparisons():
    ast = parse_rule_string("age >= 18")
    assert eval_ast(ast, {"age": 18}) is True
    assert eval_ast(ast, {"age": 17}) is False


def test_eval_bool_comparison():
    ast = parse_rule_string("isActive == TRUE")
    assert eval_ast(ast, {"isActive": True}) is True
    assert eval_ast(ast, {"isActive": False}) is False


def test_eval_in_list_true_false():
    ast = parse_rule_string("country IN ['ru','ee']")
    assert eval_ast(ast, {"country": "ru"}) is True
    assert eval_ast(ast, {"country": "lv"}) is False


def test_eval_not_in_list_true_false():
    ast = parse_rule_string("country NOT IN ['ru','ee']")
    assert eval_ast(ast, {"country": "lv"}) is True
    assert eval_ast(ast, {"country": "ee"}) is False


def test_eval_not_operator():
    ast = parse_rule_string("NOT (country == 'ru')")
    assert eval_ast(ast, {"country": "ru"}) is False
    assert eval_ast(ast, {"country": "ee"}) is True


def test_eval_and_operator():
    ast = parse_rule_string("country == 'ru' AND platform == 'ios'")
    assert eval_ast(ast, {"country": "ru", "platform": "ios"}) is True
    assert eval_ast(ast, {"country": "ru", "platform": "android"}) is False


def test_eval_or_operator():
    ast = parse_rule_string("country == 'ru' OR platform == 'ios'")
    assert eval_ast(ast, {"country": "ee", "platform": "ios"}) is True
    assert eval_ast(ast, {"country": "ru", "platform": "android"}) is True
    assert eval_ast(ast, {"country": "ee", "platform": "android"}) is False


def test_semver_comparison():
    ast = parse_rule_string("appVersion >= '1.2.3'")
    assert eval_ast(ast, {"appVersion": "1.2.3"}) is True
    assert eval_ast(ast, {"appVersion": "1.2.4"}) is True
    assert eval_ast(ast, {"appVersion": "1.2.2"}) is False


def test_semver_accepts_two_part_version():
    ast = parse_rule_string("appVersion >= '1.2'")
    assert eval_ast(ast, {"appVersion": "1.2.0"}) is True


def test_invalid_semver_value_makes_cmp_false():
    ast = parse_rule_string("appVersion >= '1.2.3'")
    assert eval_ast(ast, {"appVersion": "bad"}) is False


def test_validate_rule_semantics_ok_simple():
    ast = parse_rule_string("country == 'ru' AND age >= 18")
    validate_rule_semantics(ast)  # no exception


def test_validate_rule_semantics_rejects_list_for_eq():
    ast = parse_rule_string("country == ['ru','ee']")
    with pytest.raises(DSLError):
        validate_rule_semantics(ast)


def test_validate_rule_semantics_requires_list_for_in():
    ast = parse_rule_string("country IN 'ru'")
    with pytest.raises(DSLError):
        validate_rule_semantics(ast)


def test_validate_rule_semantics_rejects_invalid_int():
    ast = parse_rule_string("age >= '18'")
    with pytest.raises(DSLError):
        validate_rule_semantics(ast)


def test_validate_rule_semantics_rejects_invalid_enum():
    ast = parse_rule_string("role == 'GODMODE'")
    with pytest.raises(DSLError):
        validate_rule_semantics(ast)


def test_validate_rule_semantics_accepts_enum():
    ast = parse_rule_string("role == 'ADMIN'")
    validate_rule_semantics(ast)


def test_parser_rejects_trailing_tokens():
    toks = tokenize("country == 'ru' garbage")
    with pytest.raises(DSLError):
        Parser(toks).parse()
