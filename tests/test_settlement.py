"""Selling, settling and deadlines, on the real calendar and off it.

Several of these are worked by hand. The core and the numpy reference once
shared the same selling error and agreed with each other perfectly, so agreement
between them is not enough on its own.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from pegstress import _core as core
from pegstress import reference as ref
from pegstress.config import load_scenario

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"

MON, FRI, SAT = 0, 4, 5


def _config(amounts, buckets, *, window=5, circulation=1000.0, **calendar):
    cfg = core.SimConfig()
    cfg.circulation = circulation
    cfg.redemption_window_days = window
    cfg.horizon_days = len(amounts)
    cfg.step_days = 1.0
    cfg.arrival_model = core.ArrivalModel.Schedule
    cfg.arrivals = core.ArrivalParams(schedule_amounts=[float(a) for a in amounts])
    cfg.buckets = buckets
    cfg.paths = 1
    if calendar:
        cfg.calendar = core.CalendarParams(business_days=True, **calendar)
    return cfg


def _bond(notional=1000.0, haircut=0.1, lag=3, impact=0.0):
    return core.Bucket("bond", notional, haircut, lag, impact)


def test_a_request_is_sold_for_once_and_not_again_each_day():
    """90 asked on day one, a ten percent haircut, three days to settle. Exactly
    100 of face must go, costing 10. Forgetting proceeds in flight sold it three
    times and cost 30."""
    result = core.run_path(_config([90, 0, 0, 0], [_bond()]), 0)
    assert result.liquidation_cost == pytest.approx(10.0)
    assert result.total_paid == pytest.approx(90.0)
    assert not result.breached


def test_overdue_measures_the_size_of_the_miss():
    """Reserve worth 90 after its haircut, 100 asked. Ten is never paid."""
    cfg = _config([100], [_bond(notional=100.0, lag=0)], circulation=100.0)
    result = core.run_path(cfg, 0)
    assert result.breached
    assert result.peak_overdue == pytest.approx(10.0)


def test_rounding_dust_is_not_a_missed_deadline():
    """About one miss in a hundred on the severe scenario was once a millionth of a
    dollar that floating point had left on a paid request."""
    scenario = load_scenario(SCENARIOS / "severe.yaml")
    arrays = core.run_paths_arrays(scenario.to_core(paths=20_000))
    misses = arrays["peak_overdue"][arrays["breached"]]
    assert len(misses) > 1000
    assert misses.min() > 1.0


def test_nothing_is_paid_on_a_weekend():
    cash = core.Bucket("cash", 1000.0, 0.0, 0, 0.0)
    trace = core.run_path_traced(_config([50, 50, 50], [cash], start_weekday=SAT), 0)
    paid = [round(step.paid_cumulative, 9) for step in trace.steps[:3]]
    assert paid == [0.0, 0.0, 150.0]


def test_a_friday_sale_settling_in_two_business_days_pays_on_tuesday():
    trace = core.run_path_traced(_config([90], [_bond(lag=2)], start_weekday=FRI), 0)
    first = next(step.time for step in trace.steps if step.paid_cumulative > 0)
    assert first == 5.0  # Friday is day 1, so Tuesday is day 5


def test_the_window_counts_business_days():
    """Five business days from a Monday is the next Monday, day 8."""
    result = core.run_path(_config([100], [_bond(notional=100.0, lag=60)], start_weekday=MON), 0)
    assert result.breached
    assert result.time_to_first_breach == 8.0


def test_a_holiday_is_a_closed_day():
    stuck = [_bond(notional=100.0, lag=60)]
    result = core.run_path(_config([100], stuck, start_weekday=MON, holidays=[3]), 0)
    assert result.time_to_first_breach == 9.0


def test_market_doubt_ends_when_told_to():
    good = core.Bucket("good", 900.0, 0.0, 0, 0.0)
    doubted = core.Bucket("doubted", 100.0, 0.0, 0, 0.0, 0.0, True)
    cfg = _config([0, 0, 0, 0, 1], [good, doubted])
    cfg.market = core.MarketParams(writedown=1.0)
    cfg.market.doubt_until_day = 2.0
    prices = [step.market_price for step in core.run_path_traced(cfg, 0).steps[:4]]
    assert prices == pytest.approx([0.9, 0.9, 1.0, 1.0])


@pytest.mark.parametrize("impact", [core.ImpactModel.SquareRoot, core.ImpactModel.Linear])
@pytest.mark.parametrize("calendar", [{}, {"start_weekday": SAT}, {"start_weekday": 2, "holidays": [6, 7]}])
def test_the_two_implementations_agree_path_for_path(impact, calendar):
    """A schedule has no randomness, so there is no Monte Carlo error to hide
    behind. The core solves each sale by Newton and the reference by bisection."""
    rng = np.random.default_rng(5)
    for _ in range(25):
        weights = rng.dirichlet(np.ones(4)) * 1000.0
        buckets = [
            core.Bucket(f"b{i}", w, rng.uniform(0, 0.05), int(rng.integers(0, 5)), rng.uniform(0, 0.3))
            for i, w in enumerate(weights)
        ]
        cfg = _config(rng.uniform(0, 220, 8), buckets, **calendar)
        cfg.impact = impact
        a, b = core.run_paths_arrays(cfg), ref.run_paths_arrays(ref.from_core(cfg))
        for key in ("liquidation_cost", "total_paid", "peak_unmet", "peak_overdue"):
            assert float(a[key][0]) == pytest.approx(float(b[key][0]), rel=1e-6, abs=1e-4), key
        assert bool(a["breached"][0]) == bool(b["breached"][0])


def test_a_fractional_window_is_refused_on_a_business_calendar():
    with pytest.raises(ValueError, match="whole number"):
        core.validate(_config([1], [_bond()], window=2.5, start_weekday=MON))
