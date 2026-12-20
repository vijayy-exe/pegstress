"""The C++ core against the numpy reference.

The two use different generators, so they agree in distribution rather than path
by path. Each check is stated as a number of Monte Carlo standard errors, so a
failure means the models disagree rather than that the dice fell oddly. Four
standard errors on a handful of statistics will raise a false alarm roughly once
in sixteen thousand runs per statistic.
"""

from __future__ import annotations

import numpy as np
import pytest

from pegstress import _core as core
from pegstress import reference
from pegstress.config import load_scenario
from tests.test_config import SCENARIOS

TOLERANCE_IN_STANDARD_ERRORS = 4.0
PATHS = 3000


def _config(**overrides):
    cfg = core.SimConfig()
    cfg.circulation = 1e9
    cfg.redemption_window_days = 3.0
    cfg.horizon_days = 30.0
    cfg.step_days = 1.0
    cfg.arrival_model = core.ArrivalModel.Hawkes
    cfg.arrivals = core.ArrivalParams(1.5, 0.6, 1.0)
    cfg.size = core.SizeDist(14.3, 1.0)
    cfg.buckets = [
        core.Bucket("cash", 1.0e8, 0.0, 0, 0.0),
        core.Bucket("bills", 5.0e8, 0.002, 1, 0.03),
        core.Bucket("sgs", 4.0e8, 0.01, 3, 0.10),
    ]
    cfg.impact = core.ImpactModel.SquareRoot
    cfg.seed = 20261221
    cfg.paths = PATHS
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _assert_agrees(core_values, reference_values, name):
    a = np.asarray(core_values, dtype=float)
    b = np.asarray(reference_values, dtype=float)
    difference = a.mean() - b.mean()
    # Both means are estimates, so the error on the difference combines them.
    pooled = np.sqrt(
        a.var(ddof=1) / a.size + b.var(ddof=1) / b.size
    )
    if pooled == 0.0:
        assert difference == pytest.approx(0.0, abs=1e-6 * max(abs(a.mean()), 1.0)), name
        return
    assert abs(difference) <= TOLERANCE_IN_STANDARD_ERRORS * pooled, (
        f"{name}: core {a.mean():.6g} against reference {b.mean():.6g}, "
        f"{abs(difference) / pooled:.2f} standard errors apart"
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"arrival_model": core.ArrivalModel.Poisson, "arrivals": core.ArrivalParams(3.0, 0.0, 1.0)},
        {"impact": core.ImpactModel.Linear},
        {"step_days": 0.5},
        {"redemption_window_days": 1.0},
    ],
    ids=["hawkes", "poisson", "linear_impact", "half_day_steps", "tight_window"],
)
def test_core_and_reference_agree(overrides):
    cfg = _config(**overrides)
    from_core = core.run_paths_arrays(cfg)
    from_reference = reference.run_paths_arrays(reference.from_core(cfg, paths=PATHS))
    for key in (
        "arrivals",
        "total_demand",
        "total_paid",
        "peak_unmet",
        "liquidation_cost",
        "terminal_par_coverage",
        "breached",
    ):
        _assert_agrees(from_core[key], from_reference[key], key)


def test_the_shipped_base_scenario_agrees():
    scenario = load_scenario(SCENARIOS / "base.yaml")
    cfg = scenario.to_core(paths=PATHS)
    from_core = core.run_paths_arrays(cfg)
    from_reference = reference.run_paths_arrays(reference.from_core(cfg, paths=PATHS))
    for key in ("arrivals", "total_demand", "peak_unmet", "liquidation_cost"):
        _assert_agrees(from_core[key], from_reference[key], key)


def test_the_reference_is_reproducible():
    cfg = reference.from_core(_config(), paths=20)
    first = reference.run_paths_arrays(cfg)
    second = reference.run_paths_arrays(cfg)
    for key, values in first.items():
        assert np.array_equal(values, second[key], equal_nan=values.dtype.kind == "f")


def test_the_reference_obeys_the_same_invariants():
    cfg = reference.from_core(_config(), paths=200)
    arrays = reference.run_paths_arrays(cfg)
    # Relative slack: these are sums of hundreds of payments on a float of a
    # billion, so their rounding error is far above any fixed epsilon.
    slack = 1e-9 * cfg.circulation
    assert np.all(arrays["total_paid"] <= arrays["total_demand"] + slack)
    assert np.all(arrays["total_demand"] <= cfg.circulation + slack)
    assert np.all(arrays["peak_unmet"] >= 0.0)
    assert np.all(arrays["liquidation_cost"] >= 0.0)
