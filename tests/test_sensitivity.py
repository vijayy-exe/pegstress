"""Sobol indices on functions whose indices are known exactly."""

import numpy as np

from pegstress.sensitivity import sobol


def test_additive_function():
    # f = x1 + 2 x2 on uniforms: variances 1/12 and 4/12, so S = 0.2 and 0.8, x3 is 0.
    r = sobol(lambda x: x[:, 0] + 2 * x[:, 1], ["a", "b", "c"], n=20_000, seed=1, bootstrap=50)
    assert np.allclose(r.first, [0.2, 0.8, 0.0], atol=0.03)
    assert np.allclose(r.total, [0.2, 0.8, 0.0], atol=0.03)


def test_ishigami_function():
    # Ishigami with a = 7, b = 0.1 on [-pi, pi]^3. Known: S1 0.314, S2 0.442, S3 0,
    # T1 0.558, T2 0.442, T3 0.244.
    def f(u):
        x = -np.pi + 2 * np.pi * u
        return np.sin(x[:, 0]) + 7 * np.sin(x[:, 1]) ** 2 + 0.1 * x[:, 2] ** 4 * np.sin(x[:, 0])
    r = sobol(f, ["x1", "x2", "x3"], n=50_000, seed=2, bootstrap=50)
    assert np.allclose(r.first, [0.314, 0.442, 0.0], atol=0.03)
    assert np.allclose(r.total, [0.558, 0.442, 0.244], atol=0.03)
    assert np.all(r.first_ci[:, 0] <= r.first + 1e-12)
