"""Price impact that lingers between sales, worked by hand and checked in all
three engines.

One asset of face 100, no haircut, square root impact with coefficient 0.1, no
settlement lag. 19 is asked on day one and 19 on day two. With no memory each
sale is priced alone. With a half life of one day, half of day one's selling
still weighs on day two's price.
"""

from __future__ import annotations

import math

import pytest

from pegstress import _core as core
from pegstress import reference as ref

K, N, ASK = 0.1, 100.0, 19.0


def solve(pressure):
    """Face f with f (1 - K sqrt(pressure + f / N)) = ASK, by bisection."""
    lo, hi = 0.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if mid * (1 - K * math.sqrt(pressure + mid / N)) < ASK:
            lo = mid
        else:
            hi = mid
    return hi


F1 = solve(0.0)
COST_NO_MEMORY = 2 * (F1 - ASK)
F2 = solve(0.5 * F1 / N)
COST_HALF_LIFE_ONE = F1 + F2 - 2 * ASK


def config(half_life):
    cfg = core.SimConfig()
    cfg.circulation = 100.0
    cfg.redemption_window_days = 5
    cfg.horizon_days = 2
    cfg.step_days = 1.0
    cfg.arrival_model = core.ArrivalModel.Schedule
    cfg.arrivals = core.ArrivalParams(schedule_amounts=[ASK, ASK])
    cfg.buckets = [core.Bucket("bill", N, 0.0, 0, K)]
    cfg.impact_half_life_days = half_life
    cfg.paths = 1
    return cfg


def test_the_hand_worked_numbers_are_what_they_should_be():
    # 19.887 x (1 - 0.1 x sqrt(0.19887)) = 19.000, checked by hand.
    assert F1 == pytest.approx(19.887, abs=0.001)
    assert COST_HALF_LIFE_ONE > COST_NO_MEMORY


@pytest.mark.parametrize("half_life, expected", [(0.0, COST_NO_MEMORY), (1.0, COST_HALF_LIFE_ONE)])
def test_core_matches_the_hand_worked_cost(half_life, expected):
    r = core.run_path(config(half_life), 0)
    assert r.liquidation_cost == pytest.approx(expected, rel=1e-9)
    assert r.total_paid == pytest.approx(2 * ASK)


@pytest.mark.parametrize("half_life, expected", [(0.0, COST_NO_MEMORY), (1.0, COST_HALF_LIFE_ONE)])
def test_reference_matches_the_hand_worked_cost(half_life, expected):
    r = ref.run_path(ref.from_core(config(half_life)), 0)
    assert r["liquidation_cost"] == pytest.approx(expected, rel=1e-9)


def test_a_long_half_life_costs_more_than_a_short_one():
    costs = [core.run_path(config(h), 0).liquidation_cost for h in (0.0, 0.5, 1.0, 5.0, 100.0)]
    assert costs == sorted(costs)


def test_a_negative_half_life_is_refused():
    with pytest.raises(ValueError):
        core.run_path(config(-1.0), 0)
