"""The event time estimator, checked against brute force and against simulated data
with known parameters."""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from pegstress import eventfit as E


def brute_sums(t, beta):
    return np.array([sum(np.exp(-beta * (ti - tj)) for tj in t if tj < ti) for ti in t])


@settings(max_examples=60, deadline=None)
@given(st.lists(st.floats(0, 500, allow_nan=False), min_size=1, max_size=40),
       st.floats(0.01, 50))
def test_excitation_sums_match_brute_force(times, beta):
    t = np.sort(np.round(np.array(times), 2))  # rounding makes ties likely
    assert np.allclose(E.excitation_sums(t, beta), brute_sums(t, beta), rtol=1e-9, atol=1e-12)


def test_compensator_by_hand():
    # Two events at 1 and 3 hours on a flat rate of 0.5 an hour, alpha 1, beta 2.
    bg = E.Background(rate=np.full(10, 0.5), week=np.ones(1), hour=np.ones(24),
                      dow=np.ones(7), start_dow=0)
    lam = E.compensator(np.array([1.0, 3.0]), bg, 1.0, 1.0, 2.0)
    assert lam[0] == pytest.approx(0.5)
    assert lam[1] == pytest.approx(1.5 + 0.5 * (1 - np.exp(-4.0)))


def test_loglik_by_hand():
    # One event at 2 on [0, 4), flat rate 1, c 1, alpha 0.5, beta 1.
    bg = E.Background(rate=np.ones(4), week=np.ones(1), hour=np.ones(24),
                      dow=np.ones(7), start_dow=0)
    ll = E.hawkes_loglik(np.array([2.0]), bg, 1.0, 0.5, 1.0)
    assert ll == pytest.approx(np.log(1.0) - 4.0 - 0.5 * (1 - np.exp(-2.0)))


def test_background_recovers_factors():
    rng = np.random.default_rng(1)
    n_hours = 168 * 20
    w, h, d = E._factors(n_hours, 2)
    W = np.linspace(0.5, 2.0, 20)
    H = 1 + 0.5 * np.sin(np.arange(24) / 24 * 2 * np.pi)
    D = np.array([1.2, 1.2, 1.2, 1.2, 1.2, 0.5, 0.5])
    D /= D.mean()
    rate = 3 * W[w] * H[h] * D[d]
    k = rng.poisson(rate)
    t = np.sort(np.repeat(np.arange(n_hours), k) + rng.random(k.sum()))
    bg = E.fit_background(t, n_hours, start_dow=2)
    assert np.corrcoef(bg.dow, D)[0, 1] > 0.98
    assert np.corrcoef(bg.hour, H)[0, 1] > 0.95
    assert np.sum(bg.rate) == pytest.approx(len(t), rel=1e-6)


@pytest.mark.parametrize("n_true", [0.0, 0.5])
def test_hawkes_fit_recovers_branching_ratio(n_true):
    rng = np.random.default_rng(7)
    bg = E.Background(rate=np.full(2000, 1.0), week=np.ones(12), hour=np.ones(24),
                      dow=np.ones(7), start_dow=0)
    t = E.simulate(bg, 1.0 - n_true, n_true, 2.0, rng)
    fit = E.fit_hawkes(t, E.fit_background(t, 2000))
    assert abs(fit.n - n_true) < 0.12
    if n_true > 0:
        assert fit.beta == pytest.approx(2.0, rel=0.5)


def test_merge_close():
    t = np.array([0.0, 0.0, 0.5, 2.0, 2.01])
    a = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    t0, a0 = E.merge_close(t, a, 0.0)
    assert list(t0) == [0.0, 0.5, 2.0, 2.01] and list(a0) == [3.0, 3.0, 4.0, 5.0]
    t1, a1 = E.merge_close(t, a, 0.6)
    assert list(t1) == [0.0, 2.0] and list(a1) == [6.0, 9.0]
    assert a1.sum() == a.sum()


def test_nelder_mead_finds_a_quadratic_minimum():
    x, v = E.nelder_mead(lambda x: (x[0] - 3) ** 2 + 2 * (x[1] + 1) ** 2, [0.0, 0.0])
    assert np.allclose(x, [3, -1], atol=1e-3) and v < 1e-6
