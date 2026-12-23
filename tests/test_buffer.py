"""The buffer search and its importance sampling."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from pegstress import _core as core
from pegstress import buffer as B
from pegstress.config import load_scenario

SEVERE = load_scenario(Path(__file__).resolve().parents[1] / "scenarios/severe.yaml")


def test_crossing_interpolates_between_grid_points():
    grid = np.array([0.0, 0.01, 0.02])
    assert B._crossing(grid, np.array([0.05, 0.03, 0.01]), 0.02) == pytest.approx(0.015)
    assert B._crossing(grid, np.array([0.005, 0.0, 0.0]), 0.01) == 0.0
    assert np.isnan(B._crossing(grid, np.array([0.5, 0.4, 0.3]), 0.01))


@pytest.mark.parametrize("scale, shift", [(1.1, 0.0), (1.2, 0.1), (1.0, 0.15)])
def test_importance_weights_average_one(scale, shift):
    w = B.weights(SEVERE, 20_000, B.tilt(scale, shift))
    assert abs(w.mean() - 1.0) < 4 * w.std() / np.sqrt(len(w))


def test_importance_estimate_agrees_with_plain_simulation():
    s = replace(SEVERE, min_reserve_ratio=1.03, seed=11)
    plain = B._late(s, 0.0, 60_000, 8)
    p0 = (plain > B.SERIOUS).mean()
    se0 = np.sqrt(p0 * (1 - p0) / len(plain))
    edit = B.tilt(1.1, 0.05)
    w = B.weights(s, 30_000, edit)
    late = B._late(s, 0.0, 30_000, 8, edit)[:, None]
    p1, se1 = B._estimate(late, w)
    assert abs(p1[0] - p0) < 4 * np.hypot(se0, se1[0])


def test_the_weights_refuse_what_they_cannot_handle():
    t = SEVERE.to_core(paths=10)
    p = SEVERE.to_core(paths=10)
    p.arrivals = core.ArrivalParams(baseline_intensity=t.arrivals.baseline_intensity * 2,
                                    excitation=t.arrivals.excitation, decay=t.arrivals.decay)
    with pytest.raises(ValueError):
        core.importance_log_weights(t, p)


def test_buffer_search_on_the_severe_scenario():
    r = B.find_buffer(SEVERE, paths=8_000, threads=8, bootstrap=50)
    assert np.all(np.diff(r.chance) <= 1e-12)  # common random numbers: never rises
    assert 0.03 < r.buffer < 0.06
    assert r.sim_low <= r.buffer <= r.sim_high
