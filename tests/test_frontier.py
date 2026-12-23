"""Reverse stress testing: the reserve transform, the demand match and the
bisection.

The properties worth testing here are the ones a frontier result rests on. The
reserve total must not change when liquidity is moved, so that a frontier axis
varies liquidity alone. The demand match must be exact, so that a comparison
across clustering is not secretly a comparison across run size. And the search
must return the smallest share that clears the bar, not merely one that does.
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from pegstress import _core as core
from pegstress import frontier as F
from pegstress.config import ConfigError, load_scenario

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@pytest.fixture(scope="module")
def base():
    return replace(load_scenario("scenarios/base.yaml"), paths=400)


@pytest.fixture(scope="module")
def severe():
    return replace(load_scenario("scenarios/severe.yaml"), paths=400)


# --- the reserve transform -------------------------------------------------

@settings(deadline=None, max_examples=40)
@given(share=st.floats(min_value=0.0, max_value=1.0))
def test_set_cash_share_keeps_the_reserve_total(share):
    scenario = replace(load_scenario("scenarios/base.yaml"), paths=1)
    moved = F.set_cash_share(scenario, share)
    assert math.isclose(sum(b.weight for b in moved.buckets), 1.0, rel_tol=1e-9)
    assert math.isclose(moved.reserve_total, scenario.reserve_total, rel_tol=1e-12)


@settings(deadline=None, max_examples=40)
@given(share=st.floats(min_value=0.0, max_value=1.0))
def test_set_cash_share_hits_the_requested_share(share):
    scenario = replace(load_scenario("scenarios/base.yaml"), paths=1)
    assert math.isclose(F.cash_share(F.set_cash_share(scenario, share)), share, abs_tol=1e-9)


def test_set_cash_share_preserves_bucket_order_and_names(base):
    moved = F.set_cash_share(base, 0.5)
    assert [b.name for b in moved.buckets] == [b.name for b in base.buckets]
    assert [b.asset_class for b in moved.buckets] == [b.asset_class for b in base.buckets]


def test_set_cash_share_leaves_the_other_fields_alone(base):
    moved = F.set_cash_share(base, 0.5)
    for a, b in zip(base.buckets, moved.buckets):
        assert (a.haircut, a.lag_days, a.impact_k) == (b.haircut, b.lag_days, b.impact_k)


def test_set_cash_share_keeps_non_cash_proportions(base):
    moved = F.set_cash_share(base, 0.5)
    before = {b.name: b.weight for b in base.buckets if b.asset_class != F.CASH_CLASS}
    after = {b.name: b.weight for b in moved.buckets if b.asset_class != F.CASH_CLASS}
    names = sorted(before)
    ratios_before = [before[n] / before[names[0]] for n in names]
    ratios_after = [after[n] / after[names[0]] for n in names]
    for x, y in zip(ratios_before, ratios_after):
        assert math.isclose(x, y, rel_tol=1e-9)


def test_set_cash_share_rejects_a_share_out_of_range(base):
    with pytest.raises(ConfigError):
        F.set_cash_share(base, 1.4)
    with pytest.raises(ConfigError):
        F.set_cash_share(base, -0.1)


def test_set_cash_share_refuses_a_reserve_with_no_cash_bucket(base):
    no_cash = replace(
        base,
        buckets=tuple(b for b in base.buckets if b.asset_class != F.CASH_CLASS),
    )
    with pytest.raises(ConfigError, match="no bucket with asset class"):
        F.set_cash_share(no_cash, 0.5)


# --- the demand match ------------------------------------------------------

def test_expected_arrivals_matches_the_poisson_mean(base):
    flat = replace(base, arrival_model="poisson", excitation=0.0)
    assert math.isclose(
        F.expected_arrivals(flat), flat.baseline_intensity * flat.horizon_days, rel_tol=1e-12
    )


def test_hawkes_expected_arrivals_matches_the_process_itself(severe):
    """Checked against the simulated count, not against a restatement of the
    formula. The version this replaces restated the long run formula and so
    agreed with a function that was fifteen percent wrong."""
    cfg = replace(severe, paths=20000).to_core()
    counts = core.run_paths_arrays(cfg)["arrivals"].astype(float)
    error = counts.std() / math.sqrt(counts.size)
    assert abs(counts.mean() - F.expected_arrivals(severe)) < 4 * error


def test_lognormal_mean_size(base):
    assert math.isclose(
        F.mean_redemption_size(base),
        math.exp(base.size_mu + 0.5 * base.size_sigma**2),
        rel_tol=1e-12,
    )


def test_empirical_mean_size_is_the_sample_mean(base):
    scenario = replace(base, size_samples=(1.0, 2.0, 6.0))
    assert math.isclose(F.mean_redemption_size(scenario), 3.0, rel_tol=1e-12)


@settings(deadline=None, max_examples=25)
@given(fraction=st.floats(min_value=0.01, max_value=3.0))
def test_with_demand_fraction_is_exact(fraction):
    scenario = replace(load_scenario("scenarios/severe.yaml"), paths=1)
    moved = F.with_demand_fraction(scenario, fraction)
    assert math.isclose(F.expected_demand_fraction(moved), fraction, rel_tol=1e-9)


def test_with_demand_fraction_leaves_clustering_alone(severe):
    moved = F.with_demand_fraction(severe, 0.5)
    assert math.isclose(
        moved.excitation / moved.decay, severe.excitation / severe.decay, rel_tol=1e-12
    )


def test_matched_poisson_keeps_expected_demand_and_drops_excitation(severe):
    flat = F.matched_poisson(severe)
    assert flat.arrival_model == "poisson"
    assert flat.excitation == 0.0
    assert math.isclose(
        F.expected_demand_fraction(flat), F.expected_demand_fraction(severe), rel_tol=1e-9
    )


def test_matched_poisson_produces_the_same_number_of_arrivals(severe):
    means = []
    for case in (severe, F.matched_poisson(severe)):
        counts = core.run_paths_arrays(replace(case, paths=20000).to_core())["arrivals"]
        means.append((counts.mean(), counts.std() / math.sqrt(counts.size)))
    (a, ea), (b, eb) = means
    assert abs(a - b) < 4 * math.hypot(ea, eb)


def test_matched_poisson_leaves_a_poisson_scenario_untouched(base):
    flat = replace(base, arrival_model="poisson", excitation=0.0)
    assert F.matched_poisson(flat) is flat


# --- the search ------------------------------------------------------------

def test_more_cash_never_raises_the_breach_probability(severe):
    """The assumption bisection rests on. The opening reserve is held fixed, so
    moving face value into cash removes a settlement lag, a haircut and a price
    impact term at once, and cannot make a request harder to meet."""
    probabilities = [F._breach_at(severe, x)[0] for x in (0.0, 0.25, 0.5, 0.75, 1.0)]
    for earlier, later in zip(probabilities, probabilities[1:]):
        assert later <= earlier + 1e-9


def test_critical_cash_share_returns_a_share_that_clears_the_bar(base):
    found = F.critical_cash_share(base, max_breach_probability=0.05, tolerance=0.05)
    assert found.bracketed
    assert found.share is not None
    assert found.breach_probability <= 0.05


def test_critical_cash_share_is_the_smallest_clearing_share(severe):
    """Below the answer the bar must actually fail, otherwise the search
    returned a share that merely works rather than the least one that does."""
    found = F.critical_cash_share(severe, max_breach_probability=0.05, tolerance=0.02)
    assert found.share is not None
    if found.share > 0.05:
        below, _ = F._breach_at(severe, max(0.0, found.share - 0.05))
        assert below > 0.05


def test_an_unreachable_bar_is_reported_rather_than_guessed(severe):
    short = replace(severe, min_reserve_ratio=0.9)  # not enough even as cash
    found = F.critical_cash_share(short, max_breach_probability=1e-9)
    assert found.share is None
    assert not found.bracketed


def test_an_all_cash_reserve_at_par_never_misses(severe):
    found = F.critical_cash_share(severe, max_breach_probability=1e-9)
    assert found.share is not None
    assert found.share > 0.99


def test_critical_reserve_ratio_rejects_an_upper_bound_at_par(base):
    with pytest.raises(ConfigError, match="must exceed 1.0"):
        F.critical_reserve_ratio(base, upper=1.0)


def test_critical_reserve_ratio_clears_the_bar_when_it_can(severe):
    found = F.critical_reserve_ratio(severe, max_breach_probability=0.05, upper=1.2, tolerance=0.01)
    assert found.bracketed
    assert found.share is not None
    assert 1.0 <= found.share <= 1.2
    assert found.breach_probability <= 0.05


# --- the grid --------------------------------------------------------------

def test_frontier_covers_the_grid_and_labels_each_point(severe):
    points = F.frontier(
        severe,
        demand_fractions=[0.3, 0.6],
        branching_ratios=[0.0, 0.4],
        settlement_lags=[1],
        max_breach_probability=0.05,
        tolerance=0.1,
    )
    assert len(points) == 4
    assert {(p.demand_fraction, p.branching_ratio) for p in points} == {
        (0.3, 0.0), (0.3, 0.4), (0.6, 0.0), (0.6, 0.4)
    }
    assert all(p.settlement_lag_days == 1 for p in points)


def test_frontier_holds_expected_demand_fixed_across_clustering(severe):
    """The separation the frontier depends on. If changing the branching ratio
    also changed how much was redeemed, a frontier over clustering would mostly
    be a frontier over run size."""
    for ratio in (0.0, 0.3, 0.6):
        case = F._with_branching(severe, ratio)
        case = F.with_demand_fraction(case, 0.5)
        assert math.isclose(F.expected_demand_fraction(case), 0.5, rel_tol=1e-9)
        if ratio > 0:
            assert math.isclose(case.excitation / case.decay, ratio, rel_tol=1e-9)


def test_with_lag_leaves_cash_settling_at_once(severe):
    laggy = F._with_lag(severe, 4)
    for b in laggy.buckets:
        assert b.lag_days == (0 if b.asset_class == F.CASH_CLASS else 4)
