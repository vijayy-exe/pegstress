"""Variance based sensitivity: which assumption moves the answer most.

First order index S_i is the share of the output's variance explained by input i
alone; the total index T_i adds every interaction it takes part in. Estimators:
Saltelli et al. (2010) for S_i and Jansen (1999) for T_i, on two independent
uniform samples A and B and the matrices A with column i taken from B. Error bars
from a bootstrap over rows. Inputs are uniform on [0, 1]; the caller maps them to
real ranges.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Indices:
    names: list[str]
    first: np.ndarray
    total: np.ndarray
    first_ci: np.ndarray  # shape (k, 2), 2.5% and 97.5%
    total_ci: np.ndarray
    variance: float
    evaluations: int


def design(k: int, n: int, rng: np.random.Generator):
    a = rng.random((n, k))
    b = rng.random((n, k))
    ab = np.repeat(a[None, :, :], k, axis=0)
    for i in range(k):
        ab[i, :, i] = b[:, i]
    return a, b, ab


def _indices(fa, fb, fab):
    var = np.var(np.concatenate([fa, fb]), ddof=1)
    if var <= 0:
        z = np.zeros(fab.shape[0])
        return z, z, 0.0
    first = np.mean(fb[None, :] * (fab - fa[None, :]), axis=1) / var
    total = 0.5 * np.mean((fa[None, :] - fab) ** 2, axis=1) / var
    return first, total, var


def sobol(f, names: list[str], n: int, seed: int = 0, bootstrap: int = 500,
          noise_var: float = 0.0) -> Indices:
    """f maps an (m, k) array of points in [0, 1]^k to m outputs.

    noise_var is the variance of the noise in each evaluation, when f is itself a
    Monte Carlo estimate. It is subtracted from the total output variance, and
    from the total index's numerator, where noise otherwise inflates both."""
    rng = np.random.default_rng(seed)
    k = len(names)
    a, b, ab = design(k, n, rng)
    fa, fb = f(a), f(b)
    fab = np.array([f(ab[i]) for i in range(k)])

    def compute(idx):
        first, total, var = _indices(fa[idx], fb[idx], fab[:, idx])
        if noise_var > 0 and var > noise_var:
            scale = var / (var - noise_var)
            first = first * scale
            total = (total * var - noise_var) / (var - noise_var)
        return first, total, var

    first, total, var = compute(np.arange(n))
    bf, bt = [], []
    for _ in range(bootstrap):
        idx = rng.integers(0, n, n)
        x, y, _ = compute(idx)
        bf.append(x)
        bt.append(y)
    bf, bt = np.array(bf), np.array(bt)
    return Indices(names=names, first=first, total=total,
                   first_ci=np.quantile(bf, [0.025, 0.975], axis=0).T,
                   total_ci=np.quantile(bt, [0.025, 0.975], axis=0).T,
                   variance=float(var), evaluations=n * (k + 2))
