"""Estimating the clustering parameter instead of choosing it.

`docs/clustering.md` measures what a branching ratio does to the tail, but the
ratios there are chosen. This fits one to observed redemption behaviour, so the
number has a provenance.

What the data allows, and what it does not. Public stablecoin data is a daily
supply series. A day on which supply fell is read as one redemption event, which
is the finest resolution available and is a real limitation: a day holding one
large redemption and a day holding forty small ones look identical here. The
estimate is therefore about the clustering of redemption *days*, not of
individual requests, and a branching ratio fitted this way should not be read as
the branching ratio of the arrival process the simulator runs. It is the closest
anchor the data supports.

The likelihood is the standard one for an exponential kernel, in its recursive
form so it costs O(n) rather than O(n squared). The approach follows
`mlassst/stablecoin-depeg-risk`, MIT licensed, which fits the same likelihood;
the optimiser here is a grid refinement rather than Nelder-Mead so that no new
dependency is needed.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

__all__ = [
    "SupplySeries",
    "read_supply",
    "redemption_days",
    "hawkes_log_likelihood",
    "HawkesFit",
    "fit_hawkes",
]


@dataclass(frozen=True)
class SupplySeries:
    dates: tuple[str, ...]
    values: tuple[float, ...]  # circulating supply, in the file's own units

    def window(self, first: str, last: str) -> "SupplySeries":
        keep = [i for i, d in enumerate(self.dates) if first <= d <= last]
        if not keep:
            raise ValueError(f"no rows between {first} and {last}")
        return SupplySeries(
            tuple(self.dates[i] for i in keep), tuple(self.values[i] for i in keep)
        )


def read_supply(path: str | Path) -> SupplySeries:
    """Read a two column date and value series, sorted by date."""
    rows: list[tuple[str, float]] = []
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                rows.append((row["date"].strip()[:10], float(row["value"])))
            except (KeyError, TypeError, ValueError):
                continue
    if not rows:
        raise ValueError(f"{path} holds no usable date and value rows")
    rows.sort()
    return SupplySeries(tuple(r[0] for r in rows), tuple(r[1] for r in rows))


def redemption_days(series: SupplySeries, *, min_fraction: float = 0.0) -> np.ndarray:
    """Days on which supply fell, as event times measured in days from the start.

    `min_fraction` ignores falls smaller than that share of the previous day's
    supply, which is how rounding noise in the published series is kept out of
    the event set. Zero keeps every fall.
    """
    values = np.asarray(series.values, dtype=float)
    if values.size < 2:
        return np.zeros(0)
    change = np.diff(values)
    previous = values[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        fraction = np.where(previous > 0, -change / previous, 0.0)
    fell = (change < 0) & (fraction >= min_fraction)
    # Day i + 1 of the series is time i + 1 from the start.
    return (np.flatnonzero(fell) + 1).astype(float)


def hawkes_log_likelihood(
    times: np.ndarray, mu: float, alpha: float, beta: float, horizon: float
) -> float:
    """Log likelihood of an exponential kernel Hawkes process on [0, horizon].

    Recursive form: the excitation carried into event i is
    exp(-beta * gap) * (1 + excitation at i - 1), so the sum over past events
    never has to be recomputed.
    """
    if mu <= 0.0 or alpha < 0.0 or beta <= 0.0:
        return -math.inf
    total = 0.0
    recursion = 0.0
    for i in range(times.size):
        if i > 0:
            recursion = math.exp(-beta * (times[i] - times[i - 1])) * (1.0 + recursion)
        intensity = mu + alpha * recursion
        if intensity <= 0.0:
            return -math.inf
        total += math.log(intensity)
    compensator = mu * horizon + (alpha / beta) * float(
        np.sum(1.0 - np.exp(-beta * (horizon - times)))
    )
    return total - compensator


@dataclass(frozen=True)
class HawkesFit:
    mu: float
    alpha: float
    beta: float
    log_likelihood: float
    events: int
    horizon: float
    at_bound: bool  # the search ended on an edge of its own grid

    @property
    def branching_ratio(self) -> float:
        return self.alpha / self.beta

    @property
    def poisson_log_likelihood(self) -> float:
        rate = self.events / self.horizon if self.horizon > 0 else 0.0
        if rate <= 0:
            return -math.inf
        return self.events * math.log(rate) - rate * self.horizon

    @property
    def likelihood_ratio(self) -> float:
        """Twice the log likelihood gain over a Poisson process with the same
        event count. Two extra parameters, so about 6.0 is the five percent
        point of a chi squared with two degrees of freedom."""
        return 2.0 * (self.log_likelihood - self.poisson_log_likelihood)


def fit_hawkes(
    times: np.ndarray,
    horizon: float,
    *,
    rounds: int = 6,
    per_axis: int = 9,
) -> HawkesFit:
    """Maximum likelihood by grid refinement on the log scale.

    A coarse grid over log mu, log alpha and log beta is scored, then the grid is
    recentred on the best point and narrowed, `rounds` times. Grid refinement
    rather than a gradient method because the likelihood is cheap, the space is
    three dimensional, and it avoids adding an optimiser dependency.

    `at_bound` reports whether the answer sat on an edge of the final grid, which
    means the search was still moving and the estimate should not be trusted.
    """
    times = np.asarray(times, dtype=float)
    if times.size < 3:
        raise ValueError("need at least three events to fit a Hawkes process")

    rate = times.size / horizon
    centre = np.array([math.log(max(rate, 1e-6)), math.log(max(rate, 1e-6)), math.log(1.0)])
    half_width = np.array([2.5, 2.5, 2.5])

    best = centre.copy()
    best_value = -math.inf
    at_bound = False

    for _ in range(rounds):
        axes = [
            np.linspace(best[k] - half_width[k], best[k] + half_width[k], per_axis)
            for k in range(3)
        ]
        found = best.copy()
        found_value = -math.inf
        for log_mu in axes[0]:
            for log_alpha in axes[1]:
                for log_beta in axes[2]:
                    mu, alpha, beta = math.exp(log_mu), math.exp(log_alpha), math.exp(log_beta)
                    # A branching ratio at or above one is not stationary and the
                    # simulator refuses it, so it is excluded here too.
                    if alpha >= beta:
                        continue
                    value = hawkes_log_likelihood(times, mu, alpha, beta, horizon)
                    if value > found_value:
                        found_value, found = value, np.array([log_mu, log_alpha, log_beta])
        if found_value > best_value:
            best_value, best = found_value, found
        at_bound = any(
            abs(best[k] - axes[k][0]) < 1e-12 or abs(best[k] - axes[k][-1]) < 1e-12
            for k in range(3)
        )
        half_width = half_width / 2.5

    mu, alpha, beta = (float(math.exp(v)) for v in best)
    return HawkesFit(mu, alpha, beta, float(best_value), int(times.size), float(horizon), at_bound)
