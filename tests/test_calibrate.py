"""Fitting the clustering parameter.

The likelihood is checked against cases where the answer is known analytically,
because a maximum likelihood routine that is quietly wrong will still return a
number and that number will look like a measurement.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from pegstress.calibrate import (
    SupplySeries,
    fit_hawkes,
    fit_hawkes_fixed_decay,
    hawkes_log_likelihood,
    piecewise_poisson_log_likelihood,
    poisson_log_likelihood,
    read_supply,
    redemption_days,
)

SERIES = "data/external/usdc_supply_daily.csv"


# --- the likelihood ---------------------------------------------------------


def test_with_no_excitation_the_likelihood_is_the_poisson_one():
    """At alpha zero the process is Poisson, whose log likelihood is
    n log(mu) minus mu times the horizon. Any disagreement means the
    compensator is wrong."""
    times = np.array([1.0, 2.5, 4.0, 7.5])
    mu, horizon = 0.6, 10.0
    expected = times.size * math.log(mu) - mu * horizon
    assert hawkes_log_likelihood(times, mu, 0.0, 1.0, horizon) == pytest.approx(expected)


def test_a_single_event_matches_the_closed_form():
    """One event at t: log(mu), less mu*T, less the integral of the kernel from
    t to T, which is alpha/beta times one minus exp(-beta(T - t))."""
    times = np.array([3.0])
    mu, alpha, beta, horizon = 0.5, 0.4, 1.3, 9.0
    expected = (
        math.log(mu) - mu * horizon - (alpha / beta) * (1 - math.exp(-beta * (horizon - 3.0)))
    )
    assert hawkes_log_likelihood(times, mu, alpha, beta, horizon) == pytest.approx(expected)


def test_invalid_parameters_give_negative_infinity():
    times = np.array([1.0, 2.0, 3.0])
    assert hawkes_log_likelihood(times, 0.0, 0.1, 1.0, 5.0) == -math.inf
    assert hawkes_log_likelihood(times, 0.5, 0.1, 0.0, 5.0) == -math.inf


def test_clustered_data_scores_better_under_excitation_than_under_poisson():
    """Two tight bursts. If the likelihood cannot tell that apart from a flat
    process, nothing fitted with it means anything."""
    times = np.array([1.0, 1.1, 1.2, 1.3, 6.0, 6.1, 6.2, 6.3])
    flat = hawkes_log_likelihood(times, times.size / 10.0, 0.0, 1.0, 10.0)
    excited = hawkes_log_likelihood(times, 0.15, 3.0, 4.0, 10.0)
    assert excited > flat


# --- the fit ----------------------------------------------------------------


def test_the_fit_recovers_clustering_from_clustered_data():
    times = np.array([1.0, 1.05, 1.1, 1.2, 5.0, 5.1, 5.15, 5.3, 9.0, 9.1, 9.2])
    fit = fit_hawkes(times, 12.0)
    assert fit.branching_ratio > 0.3
    assert fit.likelihood_ratio > 6.0  # past the five percent point
    assert fit.events == times.size


def test_the_fit_finds_little_clustering_in_evenly_spaced_data():
    times = np.arange(1.0, 20.0, 1.0)
    fit = fit_hawkes(times, 20.0)
    assert fit.likelihood_ratio < 6.0


def test_the_branching_ratio_stays_below_one():
    """A ratio at or above one is not stationary and the simulator refuses it,
    so the search must not return one."""
    times = np.array([1.0, 1.01, 1.02, 1.03, 1.04, 1.05, 1.06, 5.0, 5.01, 5.02])
    assert fit_hawkes(times, 8.0).branching_ratio < 1.0


def test_too_few_events_is_refused():
    with pytest.raises(ValueError, match="at least three"):
        fit_hawkes(np.array([1.0, 2.0]), 5.0)


def test_the_poisson_comparison_uses_the_observed_rate():
    times = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    fit = fit_hawkes(times, 10.0)
    rate = 5 / 10.0
    assert fit.poisson_log_likelihood == pytest.approx(5 * math.log(rate) - rate * 10.0)


# --- reading the series -----------------------------------------------------


def test_redemption_days_are_the_days_supply_fell():
    series = SupplySeries(
        ("2021-01-01", "2021-01-02", "2021-01-03", "2021-01-04"), (10.0, 9.0, 9.5, 8.0)
    )
    assert list(redemption_days(series)) == [1.0, 3.0]


def test_a_threshold_drops_small_falls():
    series = SupplySeries(
        ("2021-01-01", "2021-01-02", "2021-01-03"), (100.0, 99.9, 90.0)
    )
    assert list(redemption_days(series, min_fraction=0.0)) == [1.0, 2.0]
    assert list(redemption_days(series, min_fraction=0.01)) == [2.0]


def test_a_flat_or_rising_series_has_no_events():
    series = SupplySeries(("2021-01-01", "2021-01-02", "2021-01-03"), (1.0, 2.0, 2.0))
    assert redemption_days(series).size == 0


def test_the_shipped_series_loads_and_is_sorted():
    series = read_supply(SERIES)
    assert len(series.dates) > 1000
    assert list(series.dates) == sorted(series.dates)
    assert all(v > 0 for v in series.values)


def test_a_window_keeps_only_its_range():
    series = read_supply(SERIES).window("2023-03-01", "2023-03-31")
    assert series.dates[0] >= "2023-03-01"
    assert series.dates[-1] <= "2023-03-31"
    assert len(series.dates) == 31


def test_an_empty_window_is_refused():
    with pytest.raises(ValueError, match="no rows between"):
        read_supply(SERIES).window("1999-01-01", "1999-12-31")


# --- telling clustering apart from drift ------------------------------------


def test_a_fixed_decay_fit_finds_no_excitation_in_poisson_data():
    rng = np.random.default_rng(7)
    times = np.sort(rng.uniform(0.0, 200.0, 180))
    fit = fit_hawkes_fixed_decay(times, 200.0, 1.0)
    assert fit.branching_ratio < 0.15


def test_a_fixed_decay_fit_finds_excitation_in_clustered_data():
    bursts = []
    for start in (5.0, 40.0, 90.0, 150.0):
        bursts.extend([start + 0.1 * k for k in range(8)])
    times = np.array(sorted(bursts))
    fit = fit_hawkes_fixed_decay(times, 200.0, 1.0)
    assert fit.branching_ratio > 0.3


def test_a_drifting_rate_is_better_explained_by_blocks_than_by_excitation():
    """The check that corrected this project's first calibration. A rate that
    steps up halfway through is drift, not clustering, and a piecewise Poisson
    with one extra parameter must explain it at least as well as a Hawkes
    process fitted at a burst timescale."""
    rng = np.random.default_rng(11)
    early = np.sort(rng.uniform(0.0, 100.0, 30))
    late = np.sort(rng.uniform(100.0, 200.0, 150))
    times = np.concatenate([early, late])
    flat = poisson_log_likelihood(times.size, 200.0)
    stepped = piecewise_poisson_log_likelihood(times, 200.0, 2)
    excited = fit_hawkes_fixed_decay(times, 200.0, 1.0).log_likelihood
    assert stepped - flat > excited - flat


def test_the_piecewise_likelihood_reduces_to_the_flat_one_at_a_single_block():
    times = np.array([1.0, 4.0, 9.0, 16.0])
    assert piecewise_poisson_log_likelihood(times, 20.0, 1) == pytest.approx(
        poisson_log_likelihood(times.size, 20.0)
    )


def test_more_blocks_never_fit_worse():
    rng = np.random.default_rng(3)
    times = np.sort(rng.uniform(0.0, 100.0, 90))
    values = [piecewise_poisson_log_likelihood(times, 100.0, b) for b in (1, 2, 4, 8)]
    for earlier, later in zip(values, values[1:]):
        assert later >= earlier - 1e-9


def test_a_non_positive_decay_is_refused():
    with pytest.raises(ValueError, match="decay must be positive"):
        fit_hawkes_fixed_decay(np.array([1.0, 2.0, 3.0]), 10.0, 0.0)


def test_the_shipped_series_shows_no_excitation_at_a_burst_timescale():
    """The headline of docs/calibration.md, as a test. If this ever fails the
    file is out of date and says something the data no longer supports."""
    series = read_supply(SERIES).window("2021-01-01", "2023-12-31")
    horizon = float(len(series.dates) - 1)
    times = redemption_days(series)
    fit = fit_hawkes_fixed_decay(times, horizon, 1.0)
    assert fit.branching_ratio < 0.01
