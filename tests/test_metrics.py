"""Metrics, checked against hand worked arrays rather than simulator output."""

from __future__ import annotations

import numpy as np
import pytest

from pegstress.metrics import (
    breach_probability,
    breach_probability_stderr,
    expected_shortfall,
    histogram,
    summarise,
)


def arrays(breached, unmet, times=None, coverage=None):
    n = len(breached)
    return {
        "breached": np.array(breached, dtype=bool),
        "peak_unmet": np.array(unmet, dtype=float),
        "time_to_first_breach": np.array(
            times if times is not None else [np.nan] * n, dtype=float
        ),
        "terminal_par_coverage": np.array(
            coverage if coverage is not None else [1.0] * n, dtype=float
        ),
        "liquidation_cost": np.zeros(n),
        "total_demand": np.zeros(n),
        "total_paid": np.zeros(n),
        "arrivals": np.zeros(n, dtype=np.uint64),
        "arrivals_admitted": np.zeros(n, dtype=np.uint64),
    }


def test_breach_probability_is_the_share_of_breaching_paths():
    assert breach_probability(arrays([True, False, False, False], [1, 0, 0, 0])) == 0.25
    assert breach_probability(arrays([], [])) != breach_probability(arrays([], []))  # NaN


def test_breach_probability_standard_error_shrinks_with_paths():
    few = breach_probability_stderr(arrays([True, False] * 5, [1, 0] * 5))
    many = breach_probability_stderr(arrays([True, False] * 500, [1, 0] * 500))
    assert many < few


def test_expected_shortfall_averages_the_worst_tail():
    unmet = list(range(100))  # 0 to 99
    data = arrays([True] * 100, unmet)
    # The worst one percent of a hundred paths is the single largest value.
    assert expected_shortfall(data, 0.99) == pytest.approx(99.0)
    # The worst decile averages 90 to 99.
    assert expected_shortfall(data, 0.90) == pytest.approx(np.mean(range(90, 100)))


def test_expected_shortfall_refuses_a_quantile_outside_the_unit_interval():
    data = arrays([True], [1.0])
    for bad in (0.0, 1.0, -0.5, 2.0):
        with pytest.raises(ValueError, match="strictly between 0 and 1"):
            expected_shortfall(data, bad)


def test_summary_reports_breach_times_over_breaching_paths_only():
    data = arrays(
        [True, True, False],
        [10.0, 20.0, 0.0],
        times=[4.0, 6.0, np.nan],
    )
    summary = summarise(data, circulation=100.0)
    assert summary.paths == 3
    assert summary.breach_probability == pytest.approx(2 / 3)
    assert summary.mean_time_to_first_breach == pytest.approx(5.0)
    assert summary.median_time_to_first_breach == pytest.approx(5.0)
    assert summary.max_peak_unmet == pytest.approx(20.0)
    assert summary.unmet_share_of_circulation == pytest.approx(0.1)


def test_summary_of_a_clean_run_has_no_breach_time():
    summary = summarise(arrays([False, False], [0.0, 0.0]), circulation=100.0)
    assert summary.breach_probability == 0.0
    assert np.isnan(summary.mean_time_to_first_breach)


def test_summary_counts_truncated_paths():
    data = arrays([False, False], [0.0, 0.0])
    data["arrivals"] = np.array([10, 10], dtype=np.uint64)
    data["arrivals_admitted"] = np.array([10, 7], dtype=np.uint64)
    assert summarise(data, circulation=100.0).truncated_paths == 1


def test_summary_is_serialisable():
    summary = summarise(arrays([True], [1.0], times=[2.0]), circulation=10.0)
    as_dict = summary.as_dict()
    assert as_dict["paths"] == 1
    assert set(as_dict) == set(summary.__dataclass_fields__)


def test_histogram_ignores_non_finite_values():
    data = arrays([True, True], [1.0, 2.0])
    data["time_to_first_breach"] = np.array([np.nan, 3.0])
    counts, edges = histogram(data, "time_to_first_breach", bins=4)
    assert counts.sum() == 1
    assert edges.size == 5
