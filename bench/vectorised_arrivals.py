"""Hawkes arrivals in numpy, vectorised across paths, as a speed baseline.

Arrival generation only: no waterfall and no queue. Every path still inside the
horizon takes one thinning step per iteration. Used by bench/benchmark.py.
"""

from __future__ import annotations

import numpy as np


def generate_arrivals_vectorised(
    *,
    paths: int,
    horizon: float,
    baseline: float,
    excitation: float,
    decay: float,
    size_mu: float,
    size_sigma: float,
    seed: int,
    max_steps: int = 200_000,
) -> tuple[np.ndarray, np.ndarray]:
    """Arrival counts and total size per path.

    Returns counts and totals rather than the times themselves, because a padded
    times array across paths with very different event counts is what makes this
    approach expensive in memory, and the benchmark does not need them.
    """
    rng = np.random.default_rng(seed)
    time_now = np.zeros(paths)
    excitation_state = np.zeros(paths)
    counts = np.zeros(paths, dtype=np.int64)
    totals = np.zeros(paths)
    live = np.ones(paths, dtype=bool)

    for _ in range(max_steps):
        n_live = int(live.sum())
        if n_live == 0:
            break
        bound = baseline + excitation_state[live]
        # A zero bound means no further events are possible on that path.
        dead = bound <= 0.0
        if dead.any():
            index = np.flatnonzero(live)
            live[index[dead]] = False
            continue

        wait = rng.exponential(1.0 / bound)
        candidate = time_now[live] + wait
        index = np.flatnonzero(live)

        past = candidate >= horizon
        if past.any():
            live[index[past]] = False

        keep = ~past
        if not keep.any():
            continue
        kept = index[keep]
        decayed = excitation_state[kept] * np.exp(-decay * wait[keep])
        excitation_state[kept] = decayed
        time_now[kept] = candidate[keep]

        intensity = baseline + decayed
        accept = rng.random(kept.size) * bound[keep] <= intensity
        if accept.any():
            accepted = kept[accept]
            sizes = rng.lognormal(size_mu, size_sigma, accepted.size)
            counts[accepted] += 1
            totals[accepted] += sizes
            excitation_state[accepted] += excitation

    return counts, totals
