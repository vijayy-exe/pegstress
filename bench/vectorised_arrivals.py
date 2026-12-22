"""A numpy arrival generator vectorised across paths, for an honest benchmark.

`docs/benchmarks.md` compared the C++ core against `pegstress/reference.py`,
which is written to be read and loops in Python one path at a time. That is a
readability baseline, not a speed one, and the page said so. This is the speed
one, for the component that profiling shows dominates.

Scope, stated up front because it bounds what the numbers mean. This vectorises
arrival generation only, across paths, for the Poisson and Hawkes models with no
feedback. It does not run the waterfall, the queue or the payout, so it is not a
second implementation of the model and it is not checked against the core for
path by path agreement. It answers one question: on the part that costs the most,
can well written numpy keep up?

The thinning loop vectorises because every path can take one candidate step at a
time. Each iteration draws a wait and a uniform for every path still inside the
horizon, decays every excitation, and accepts or rejects in one masked
comparison. The iteration count is the number of candidate steps the busiest
path needs, not the total number of events, so the work per iteration is O(paths)
and numpy does it at memory speed.
"""

from __future__ import annotations

import argparse
import math
import sys
import time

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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--paths", type=int, default=20000)
    parser.add_argument("--scenario", default="scenarios/severe.yaml")
    args = parser.parse_args()

    from dataclasses import replace

    from pegstress import _core as core
    from pegstress.config import load_scenario

    scenario = replace(load_scenario(args.scenario), paths=args.paths)

    start = time.perf_counter()
    counts, totals = generate_arrivals_vectorised(
        paths=args.paths,
        horizon=scenario.horizon_days,
        baseline=scenario.baseline_intensity,
        excitation=scenario.excitation,
        decay=scenario.decay,
        size_mu=scenario.size_mu,
        size_sigma=scenario.size_sigma,
        seed=scenario.seed,
    )
    vectorised = time.perf_counter() - start

    cfg = scenario.to_core()
    start = time.perf_counter()
    core_counts = [len(core.sample_arrivals(cfg, i)) for i in range(args.paths)]
    compiled = time.perf_counter() - start

    print(f"scenario: {args.scenario}, {args.paths:,} paths, arrival generation only")
    print(f"  numpy across paths : {vectorised:8.3f} s  {args.paths / vectorised:12,.0f} paths/s")
    print(f"  C++ one at a time  : {compiled:8.3f} s  {args.paths / compiled:12,.0f} paths/s")
    print(f"  ratio              : {compiled / vectorised:8.2f} x in numpy's favour"
          if vectorised < compiled
          else f"  ratio              : {vectorised / compiled:8.2f} x in the core's favour")
    print(f"  mean arrivals/path : numpy {counts.mean():.2f}  core {np.mean(core_counts):.2f}")
    print(f"  (distributional check only; the two use different generators)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
