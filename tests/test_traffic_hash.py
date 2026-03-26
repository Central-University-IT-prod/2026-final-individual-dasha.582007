import pytest

import domain.traffic_hash as th


def test_hash_to_unit_interval_in_range():
    r = th.hash_to_unit_interval("hello")
    assert 0.0 <= r < 1.0


def test_hash_to_unit_interval_deterministic():
    assert th.hash_to_unit_interval("k") == th.hash_to_unit_interval("k")
    assert th.hash_to_unit_interval("k") != th.hash_to_unit_interval("k2")


def test_is_in_traffic_zero_is_false():
    assert (
        th.is_in_traffic(subject_key="u1", exp_id=1, version=1, traffic=0.0, salt="s")
        is False
    )


def test_is_in_traffic_one_is_true():
    assert (
        th.is_in_traffic(subject_key="u1", exp_id=1, version=1, traffic=1.0, salt="s")
        is True
    )


def test_is_in_traffic_negative_is_false():
    assert (
        th.is_in_traffic(subject_key="u1", exp_id=1, version=1, traffic=-0.1, salt="s")
        is False
    )


def test_choose_option_requires_non_empty_options():
    with pytest.raises(ValueError):
        th.choose_option(
            subject_key="u1", exp_id=1, version=1, traffic=1.0, options=[], salt="s"
        )


def test_choose_option_requires_positive_traffic():
    with pytest.raises(ValueError):
        th.choose_option(
            subject_key="u1",
            exp_id=1,
            version=1,
            traffic=0.0,
            options=[th.Option(id=1, weight=1.0, value="A")],
            salt="s",
        )


def test_choose_option_rejects_negative_weights():
    with pytest.raises(ValueError):
        th.choose_option(
            subject_key="u1",
            exp_id=1,
            version=1,
            traffic=1.0,
            options=[th.Option(id=1, weight=-1.0, value="A")],
            salt="s",
        )


def test_choose_option_rejects_zero_total_weight():
    with pytest.raises(ValueError):
        th.choose_option(
            subject_key="u1",
            exp_id=1,
            version=1,
            traffic=1.0,
            options=[
                th.Option(id=1, weight=0.0, value="A"),
                th.Option(id=2, weight=0.0, value="B"),
            ],
            salt="s",
        )


def test_choose_option_deterministic_for_same_inputs(monkeypatch):
    # Make hashing deterministic and force selection into the first bucket
    monkeypatch.setattr(th, "hash_to_unit_interval", lambda _k: 0.01)

    opts = [
        th.Option(id=1, weight=0.7, value="A"),
        th.Option(id=2, weight=0.3, value="B"),
    ]
    o1 = th.choose_option(
        subject_key="u1", exp_id=1, version=1, traffic=1.0, options=opts, salt="s"
    )
    o2 = th.choose_option(
        subject_key="u1", exp_id=1, version=1, traffic=1.0, options=opts, salt="s"
    )
    assert o1 == o2
    assert o1.id == 1


def test_choose_option_selects_second_bucket(monkeypatch):
    monkeypatch.setattr(th, "hash_to_unit_interval", lambda _k: 0.95)
    opts = [
        th.Option(id=1, weight=0.7, value="A"),
        th.Option(id=2, weight=0.3, value="B"),
    ]
    o = th.choose_option(
        subject_key="u1", exp_id=1, version=1, traffic=1.0, options=opts, salt="s"
    )
    assert o.id == 2


def test_choose_option_returns_last_on_float_edge(monkeypatch):
    # If r is extremely close to 1, it should still return the last option.
    monkeypatch.setattr(th, "hash_to_unit_interval", lambda _k: 0.999999999999)
    opts = [
        th.Option(id=1, weight=0.5, value="A"),
        th.Option(id=2, weight=0.5, value="B"),
    ]
    o = th.choose_option(
        subject_key="u1", exp_id=1, version=1, traffic=1.0, options=opts, salt="s"
    )
    assert o.id == 2


def test_decide_experiment_returns_not_applied_when_outside_traffic(monkeypatch):
    monkeypatch.setattr(th, "hash_to_unit_interval", lambda _k: 0.9)
    opts = [th.Option(id=1, weight=1.0, value="A")]
    res = th.decide_experiment(
        subject_key="u1", exp_id=1, version=1, traffic=0.1, options=opts, salt="s"
    )
    assert res.experiment_applied is False
    assert res.option is None


def test_decide_experiment_returns_option_when_in_traffic(monkeypatch):
    # First call for traffic, second for option
    calls = {"n": 0}

    def fake_hash(_k: str) -> float:
        calls["n"] += 1
        return 0.01

    monkeypatch.setattr(th, "hash_to_unit_interval", fake_hash)
    opts = [th.Option(id=1, weight=1.0, value="A")]
    res = th.decide_experiment(
        subject_key="u1", exp_id=1, version=1, traffic=0.5, options=opts, salt="s"
    )
    assert res.experiment_applied is True
    assert res.option is not None and res.option.id == 1
