"""A pure numpy implementation of exactly the model in the C++ core.

This exists for two reasons. It cross checks the core: the two are run on the
same parameters and their distributions must agree within Monte Carlo error. And
it gives the benchmark something honest to quote a speedup against.

It is written to be read, not to be fast. Where the core and this file differ in
structure the core is the one that was changed to match, and any behaviour
change in the core must be mirrored here in the same commit.

The two do not produce identical paths. They use different generators, so they
agree in distribution, not path by path.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EPS = 1e-6


@dataclass
class RefBucket:
    name: str
    notional: float
    haircut: float
    lag_days: int
    impact_k: float


@dataclass
class RefConfig:
    circulation: float
    redemption_window_days: float
    horizon_days: float
    step_days: float
    arrival_model: str  # "poisson" or "hawkes"
    baseline_intensity: float
    excitation: float
    decay: float
    size_mu: float
    size_sigma: float
    buckets: list[RefBucket]
    impact: str  # "sqrt" or "linear"
    seed: int
    paths: int
    size_empirical: tuple[float, ...] = ()


def from_core(cfg, paths: int | None = None) -> RefConfig:
    """Build a reference configuration from a core SimConfig, so a test cannot
    accidentally compare two different scenarios."""
    from pegstress import _core as core

    return RefConfig(
        circulation=cfg.circulation,
        redemption_window_days=cfg.redemption_window_days,
        horizon_days=cfg.horizon_days,
        step_days=cfg.step_days,
        arrival_model="hawkes" if cfg.arrival_model == core.ArrivalModel.Hawkes else "poisson",
        baseline_intensity=cfg.arrivals.baseline_intensity,
        excitation=cfg.arrivals.excitation,
        decay=cfg.arrivals.decay,
        size_mu=cfg.size.mu,
        size_sigma=cfg.size.sigma,
        size_empirical=tuple(cfg.size.empirical),
        buckets=[
            RefBucket(b.name, b.notional, b.haircut, b.lag_days, b.impact_k)
            for b in cfg.buckets
        ],
        impact="linear" if cfg.impact == core.ImpactModel.Linear else "sqrt",
        seed=cfg.seed,
        paths=paths if paths is not None else cfg.paths,
    )


def _arrival_times(cfg: RefConfig, rng: np.random.Generator) -> np.ndarray:
    if cfg.arrival_model == "poisson":
        mu = cfg.baseline_intensity
        if mu <= 0.0:
            return np.zeros(0)
        # Draw a generous block of gaps at once and extend if the block runs
        # short, which is the numpy way of writing the core's while loop.
        times: list[float] = []
        t = 0.0
        block = max(16, int(mu * cfg.horizon_days * 1.5) + 16)
        while True:
            gaps = rng.exponential(1.0 / mu, size=block)
            cumulative = t + np.cumsum(gaps)
            inside = cumulative[cumulative < cfg.horizon_days]
            times.extend(inside.tolist())
            if inside.size < block:
                break
            t = float(cumulative[-1])
        return np.array(times)

    # Hawkes by Ogata thinning, the same loop as the core.
    mu, alpha, beta = cfg.baseline_intensity, cfg.excitation, cfg.decay
    if mu <= 0.0 and alpha <= 0.0:
        return np.zeros(0)
    times = []
    t = 0.0
    excitation = 0.0
    while True:
        bound = mu + excitation
        if bound <= 0.0:
            break
        wait = rng.exponential(1.0 / bound)
        t += wait
        if t >= cfg.horizon_days:
            break
        excitation *= math.exp(-beta * wait)
        if rng.random() * bound <= mu + excitation:
            times.append(t)
            excitation += alpha
    return np.array(times)


def _proceeds(cfg: RefConfig, bucket: RefBucket, face: float) -> float:
    if face <= 0.0 or bucket.notional <= 0.0:
        return 0.0
    fraction = face / bucket.notional
    impact = (
        bucket.impact_k * math.sqrt(fraction)
        if cfg.impact == "sqrt"
        else bucket.impact_k * fraction
    )
    unit = 1.0 - bucket.haircut - impact
    return face * unit if unit > 0.0 else 0.0


def _max_useful_face(cfg: RefConfig, bucket: RefBucket, remaining: float) -> float:
    if bucket.impact_k <= 0.0:
        return remaining
    headroom = 1.0 - bucket.haircut
    if cfg.impact == "sqrt":
        turning = bucket.notional * (2.0 * headroom / (3.0 * bucket.impact_k)) ** 2
    else:
        turning = bucket.notional * headroom / (2.0 * bucket.impact_k)
    return min(remaining, turning)


def _size_sale(cfg: RefConfig, bucket: RefBucket, remaining: float, target: float):
    cap = _max_useful_face(cfg, bucket, remaining)
    if cap <= EPS or target <= 0.0:
        return 0.0, 0.0
    cap_proceeds = _proceeds(cfg, bucket, cap)
    if cap_proceeds <= target:
        return cap, cap_proceeds
    lo, hi = 0.0, cap
    tolerance = 1e-12 * max(target, 1.0)
    for _ in range(80):
        if hi - lo <= tolerance:
            break
        mid = 0.5 * (lo + hi)
        if _proceeds(cfg, bucket, mid) < target:
            lo = mid
        else:
            hi = mid
    return hi, _proceeds(cfg, bucket, hi)


def run_path(cfg: RefConfig, path_index: int) -> dict:
    rng = np.random.default_rng([cfg.seed, path_index])
    times = _arrival_times(cfg, rng)
    if times.size == 0:
        sizes = np.zeros(0)
    elif cfg.size_empirical:
        # Resampled uniformly with replacement, as the core does.
        table = np.asarray(cfg.size_empirical, dtype=float)
        sizes = table[rng.integers(0, table.size, size=times.size)]
    else:
        sizes = rng.lognormal(cfg.size_mu, cfg.size_sigma, size=times.size)

    remaining = [b.notional for b in cfg.buckets]
    pending: list[tuple[float, float]] = []  # amount, settles at
    cash = 0.0
    liquidation_cost = 0.0

    queue: list[list[float]] = []  # arrival time, outstanding
    total_demand = 0.0
    total_paid = 0.0
    peak_unmet = 0.0
    admitted = 0.0
    breached = False
    breach_time = float("nan")
    arrivals_admitted = 0

    run_to = cfg.horizon_days + cfg.redemption_window_days
    steps = math.ceil(run_to / cfg.step_days - EPS)
    next_arrival = 0

    for step in range(steps):
        now = min((step + 1) * cfg.step_days, run_to)

        still_pending = []
        for amount, settles_at in pending:
            if settles_at <= now + EPS:
                cash += amount
            else:
                still_pending.append((amount, settles_at))
        pending = still_pending

        while next_arrival < times.size and times[next_arrival] <= now + EPS:
            size = min(float(sizes[next_arrival]), cfg.circulation - admitted)
            arrived_at = float(times[next_arrival])
            next_arrival += 1
            if size <= EPS:
                continue
            admitted += size
            total_demand += size
            arrivals_admitted += 1
            queue.append([arrived_at, size])

        demand = sum(item[1] for item in queue)

        if demand > cash + EPS:
            want = demand - cash
            while want > EPS:
                best = None
                best_cost = float("inf")
                best_sale = (0.0, 0.0)
                for i, bucket in enumerate(cfg.buckets):
                    if remaining[i] <= EPS:
                        continue
                    face, proceeds = _size_sale(cfg, bucket, remaining[i], want)
                    if proceeds <= EPS:
                        continue
                    unit_cost = (face - proceeds) / face
                    shorter_lag = (
                        best is not None
                        and abs(unit_cost - best_cost) <= 1e-12
                        and bucket.lag_days < cfg.buckets[best].lag_days
                    )
                    if unit_cost < best_cost - 1e-12 or shorter_lag:
                        best, best_cost, best_sale = i, unit_cost, (face, proceeds)
                if best is None:
                    break
                face, proceeds = best_sale
                remaining[best] -= face
                if remaining[best] < EPS:
                    remaining[best] = 0.0
                liquidation_cost += face - proceeds
                want -= proceeds
                if cfg.buckets[best].lag_days == 0:
                    cash += proceeds
                else:
                    pending.append((proceeds, now + cfg.buckets[best].lag_days))

        payable = min(demand, cash)
        if payable > EPS:
            cash -= payable
            total_paid += payable
            left = payable
            while left > EPS and queue:
                take = min(left, queue[0][1])
                queue[0][1] -= take
                left -= take
                if queue[0][1] <= EPS:
                    queue.pop(0)

        unmet = sum(item[1] for item in queue)
        peak_unmet = max(peak_unmet, unmet)

        if not breached:
            for arrived_at, _ in queue:
                deadline = arrived_at + cfg.redemption_window_days
                if now >= deadline - EPS:
                    breached = True
                    breach_time = deadline
                    break

    liabilities = cfg.circulation - total_paid
    assets = cash + sum(amount for amount, _ in pending) + sum(remaining)
    coverage = assets / liabilities if liabilities > EPS else 1.0

    return {
        "breached": breached,
        "time_to_first_breach": breach_time,
        "peak_unmet": peak_unmet,
        "terminal_par_coverage": coverage,
        "liquidation_cost": liquidation_cost,
        "total_demand": total_demand,
        "total_paid": total_paid,
        "arrivals": int(times.size),
        "arrivals_admitted": arrivals_admitted,
    }


def run_paths_arrays(cfg: RefConfig) -> dict:
    """Same shape of output as the core's run_paths_arrays, so metrics code and
    tests can take either without knowing which."""
    results = [run_path(cfg, i) for i in range(cfg.paths)]
    out = {
        "breached": np.array([r["breached"] for r in results], dtype=bool),
        "arrivals": np.array([r["arrivals"] for r in results], dtype=np.uint64),
        "arrivals_admitted": np.array(
            [r["arrivals_admitted"] for r in results], dtype=np.uint64
        ),
    }
    for key in (
        "time_to_first_breach",
        "peak_unmet",
        "terminal_par_coverage",
        "liquidation_cost",
        "total_demand",
        "total_paid",
    ):
        out[key] = np.array([r[key] for r in results], dtype=float)
    return out
