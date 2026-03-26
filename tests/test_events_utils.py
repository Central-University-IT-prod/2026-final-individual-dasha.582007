from domain.events_utils import validate_fields_spec


def test_validate_fields_spec_empty_required_is_true():
    assert validate_fields_spec([], {"a": 1}) is True
    assert validate_fields_spec(None, {"a": 1}) is True


def test_validate_fields_spec_requires_list():
    assert validate_fields_spec({"name": "x"}, {"x": 1}) is False


def test_validate_fields_spec_required_item_must_be_dict():
    assert validate_fields_spec(["x"], {"x": 1}) is False


def test_validate_fields_spec_name_must_be_nonempty_string():
    assert validate_fields_spec([{"name": "", "type": "STRING"}], {"": "a"}) is False
    assert validate_fields_spec([{"name": 1, "type": "STRING"}], {"1": "a"}) is False


def test_validate_fields_spec_type_must_be_allowed():
    assert validate_fields_spec([{"name": "x", "type": "NOPE"}], {"x": "a"}) is False


def test_validate_fields_spec_missing_prop_is_false():
    req = [{"name": "x", "type": "STRING"}]
    assert validate_fields_spec(req, {"y": "a"}) is False


def test_validate_fields_spec_none_value_is_false():
    req = [{"name": "x", "type": "STRING"}]
    assert validate_fields_spec(req, {"x": None}) is False


def test_validate_fields_spec_string_type():
    req = [{"name": "x", "type": "STRING"}]
    assert validate_fields_spec(req, {"x": "ok"}) is True
    assert validate_fields_spec(req, {"x": 1}) is False


def test_validate_fields_spec_int_type_bool_rejected():
    req = [{"name": "x", "type": "INT"}]
    assert validate_fields_spec(req, {"x": 10}) is True
    assert validate_fields_spec(req, {"x": True}) is False


def test_validate_fields_spec_float_type_accepts_int_float_but_not_bool():
    req = [{"name": "x", "type": "FLOAT"}]
    assert validate_fields_spec(req, {"x": 1}) is True
    assert validate_fields_spec(req, {"x": 1.5}) is True
    assert validate_fields_spec(req, {"x": False}) is False


def test_validate_fields_spec_bool_type():
    req = [{"name": "x", "type": "BOOL"}]
    assert validate_fields_spec(req, {"x": True}) is True
    assert validate_fields_spec(req, {"x": 1}) is False


def test_validate_fields_spec_datetime_type_regex():
    req = [{"name": "ts", "type": "DATETIME"}]
    assert validate_fields_spec(req, {"ts": "2026-02-24T12:34:56Z"}) is True
    assert validate_fields_spec(req, {"ts": "2026-02-24T12:34:56.123+02:00"}) is True
    assert validate_fields_spec(req, {"ts": "2026-02-24 12:34:56"}) is False


def test_validate_fields_spec_multiple_fields_all_must_pass():
    req = [
        {"name": "a", "type": "STRING"},
        {"name": "b", "type": "INT"},
        {"name": "c", "type": "BOOL"},
    ]
    assert validate_fields_spec(req, {"a": "x", "b": 1, "c": False}) is True
    assert validate_fields_spec(req, {"a": "x", "b": 1, "c": 0}) is False
