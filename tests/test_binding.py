"""The binding, exercised from Python. The model itself is tested in C++ and,
from week 2, against the numpy reference."""

import math

import numpy as np
import pytest

from pegstress import _core as core


def base_config(**overrides):
    cfg = core.SimConfig()
    cfg.circulation = 1_000_000.0
    cfg.redemption_window_days = 5.0
    cfg.horizon_days = 30.0
    cfg.step_days = 1.0
    cfg.arrival_model = core.ArrivalModel.Poisson
    cfg.arrivals = core.ArrivalParams(baseline_intensity=2.0)
    cfg.size = core.SizeDist(mu=9.0, sigma=1.0)
    cfg.buckets = [core.Bucket("cash", 1_000_000.0, 0.0, 0, 0.0)]
    cfg.impact = core.ImpactModel.SquareRoot
    cfg.seed = 12345
    cfg.paths = 64
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def test_module_states_it_is_unofficial():
    assert "not endorsed by MAS" in core.__doc__


def test_run_path_is_reproducible():
    cfg = base_config()
    first = core.run_path(cfg, 7)
    second = core.run_path(cfg, 7)
    assert first.total_demand == second.total_demand
    assert first.total_paid == second.total_paid
    assert first.arrivals == second.arrivals


def test_a_different_seed_gives_a_different_path():
    a = core.run_path(base_config(seed=1), 0)
    b = core.run_path(base_config(seed=2), 0)
    assert a.total_demand != b.total_demand


def test_arrays_and_objects_agree():
    cfg = base_config(paths=32)
    objects = core.run_paths(cfg)
    arrays = core.run_paths_arrays(cfg)
    assert len(objects) == 32
    assert arrays["total_demand"].shape == (32,)
    for i, result in enumerate(objects):
        assert result.total_demand == arrays["total_demand"][i]
        assert result.breached == arrays["breached"][i]


def test_breach_time_is_nan_when_there_is_no_breach():
    arrays = core.run_paths_arrays(base_config(paths=16))
    for breached, when in zip(arrays["breached"], arrays["time_to_first_breach"]):
        assert math.isnan(when) != bool(breached)


def test_demand_never_exceeds_circulation():
    cfg = base_config(paths=200)
    cfg.arrivals = core.ArrivalParams(baseline_intensity=40.0)
    cfg.size = core.SizeDist(mu=11.0, sigma=1.0)
    arrays = core.run_paths_arrays(cfg)
    assert np.all(arrays["total_demand"] <= cfg.circulation + 1e-6)


def test_paid_never_exceeds_demand():
    arrays = core.run_paths_arrays(base_config(paths=200))
    assert np.all(arrays["total_paid"] <= arrays["total_demand"] + 1e-6)


def test_a_reserve_that_cannot_pay_breaches():
    cfg = base_config(paths=32)
    cfg.arrivals = core.ArrivalParams(baseline_intensity=30.0)
    cfg.size = core.SizeDist(mu=12.0, sigma=0.5)
    cfg.buckets = [core.Bucket("cash", 1000.0, 0.0, 0, 0.0)]
    arrays = core.run_paths_arrays(cfg)
    assert arrays["breached"].all()
    assert np.all(arrays["peak_unmet"] > 0.0)


def test_a_reserve_that_covers_everything_does_not_breach():
    cfg = base_config(paths=32)
    cfg.buckets = [core.Bucket("cash", 1e12, 0.0, 0, 0.0)]
    arrays = core.run_paths_arrays(cfg)
    assert not arrays["breached"].any()
    assert np.allclose(arrays["peak_unmet"], 0.0)


def test_a_breach_arriving_on_the_last_day_is_still_seen():
    # The path runs one redemption window past the horizon. Without that, a
    # request arriving on the final day would be recorded as met.
    cfg = base_config(paths=1)
    cfg.horizon_days = 2.0
    cfg.redemption_window_days = 3.0
    cfg.arrivals = core.ArrivalParams(baseline_intensity=20.0)
    cfg.size = core.SizeDist(mu=12.0, sigma=0.1)
    cfg.buckets = [core.Bucket("cash", 1.0, 0.0, 0, 0.0)]
    result = core.run_path(cfg, 0)
    assert result.breached
    assert result.time_to_first_breach <= cfg.horizon_days + cfg.redemption_window_days


def test_the_hawkes_model_runs():
    cfg = base_config()
    cfg.arrival_model = core.ArrivalModel.Hawkes
    cfg.arrivals = core.ArrivalParams(2.0, 0.5, 1.0)
    result = core.run_path(cfg, 0)
    assert result.arrivals > 0


def test_a_hawkes_process_that_explodes_is_refused():
    cfg = base_config()
    cfg.arrival_model = core.ArrivalModel.Hawkes
    cfg.arrivals = core.ArrivalParams(2.0, 1.0, 1.0)
    with pytest.raises(ValueError, match="branching ratio"):
        core.validate(cfg)


@pytest.mark.parametrize(
    "field,value",
    [
        ("circulation", 0.0),
        ("horizon_days", 0.0),
        ("step_days", 0.0),
        ("redemption_window_days", -1.0),
        ("buckets", []),
    ],
)
def test_validate_rejects_bad_configuration(field, value):
    cfg = base_config()
    setattr(cfg, field, value)
    with pytest.raises(ValueError):
        core.validate(cfg)


def test_sample_arrivals_is_ordered_and_bounded():
    cfg = base_config()
    arrivals = core.sample_arrivals(cfg, 0)
    assert arrivals
    times = [a.time for a in arrivals]
    assert times == sorted(times)
    assert max(times) < cfg.horizon_days
    assert all(a.size > 0 for a in arrivals)
