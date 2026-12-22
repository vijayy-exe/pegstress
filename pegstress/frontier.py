"""Reverse stress testing.

The headline output of this project. Instead of asking what the probability of
breach is, which is mostly a transformation of parameters nobody has
calibrated, this asks the question a treasury can act on: how much of the
reserve has to sit in cash before par redemption is met within the window, and
how does that figure move with the size of the run, how clustered it is, and
how long settlement takes.

Every figure here is still conditional on the scenario's assumptions. What
changes is that the assumptions become the axes of the answer rather than
hidden inputs to a single number.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Sequence

from pegstress.config import BucketSpec, ConfigError, Scenario
from pegstress.metrics import breach_probability, breach_probability_stderr

__all__ = [
    "CASH_CLASS",
    "cash_share",
    "set_cash_share",
    "mean_redemption_size",
    "expected_arrivals",
    "expected_demand_fraction",
    "with_demand_fraction",
    "matched_poisson",
    "CriticalShare",
    "critical_cash_share",
    "critical_reserve_ratio",
    "FrontierPoint",
    "frontier",
]

CASH_CLASS = "cash"


def cash_share(scenario: Scenario) -> float:
    """The share of the opening reserve held in cash class buckets."""
    return sum(b.weight for b in scenario.buckets if b.asset_class == CASH_CLASS)


def set_cash_share(scenario: Scenario, share: float) -> Scenario:
    """Move reserve between cash and everything else, keeping the total fixed.

    Cash class buckets are scaled to sum to `share` and the rest are scaled pro
    rata to sum to the remainder, so `reserve_total` does not change and the
    only thing varying along a frontier axis is liquidity, not size.

    A scenario with no cash bucket, or with no non cash bucket, cannot have its
    cash share varied and says so rather than silently inventing a bucket.
    """
    if not 0.0 <= share <= 1.0:
        raise ConfigError(f"cash share must be between 0 and 1, got {share}")

    cash = [b for b in scenario.buckets if b.asset_class == CASH_CLASS]
    rest = [b for b in scenario.buckets if b.asset_class != CASH_CLASS]
    if not cash:
        raise ConfigError(
            "this scenario has no bucket with asset class 'cash', so its cash "
            "share cannot be varied"
        )
    if not rest and share < 1.0:
        raise ConfigError(
            "this scenario is entirely cash, so its cash share cannot be reduced"
        )

    cash_weight = sum(b.weight for b in cash)
    rest_weight = sum(b.weight for b in rest)
    if cash_weight <= 0.0 and share > 0.0:
        # Nothing to scale up from. Split the requested share evenly instead of
        # picking a bucket arbitrarily, and record that this happened.
        new_cash = [replace(b, weight=share / len(cash)) for b in cash]
    else:
        factor = share / cash_weight if cash_weight > 0 else 0.0
        new_cash = [replace(b, weight=b.weight * factor) for b in cash]

    remainder = 1.0 - share
    if rest_weight <= 0.0:
        new_rest = [replace(b, weight=remainder / len(rest)) for b in rest] if rest else []
    else:
        factor = remainder / rest_weight
        new_rest = [replace(b, weight=b.weight * factor) for b in rest]

    # replace() returns new objects, so file order is recovered by name. Bucket
    # names are unique; config validation rejects duplicates.
    by_name = {b.name: b for b in new_cash + new_rest}
    merged = tuple(by_name[b.name] for b in scenario.buckets)

    changed = replace(scenario, buckets=merged)
    changed.to_core()  # refuse a combination the core will not accept
    return changed


def mean_redemption_size(scenario: Scenario) -> float:
    """Expected size of one redemption request, before any cap.

    Lognormal mean is exp(mu + sigma squared over two). An empirical table is
    resampled uniformly, so its mean is the sample mean.
    """
    if scenario.size_samples:
        return sum(scenario.size_samples) / len(scenario.size_samples)
    return math.exp(scenario.size_mu + 0.5 * scenario.size_sigma**2)


def expected_arrivals(scenario: Scenario) -> float:
    """Expected number of arrivals over the horizon.

    Poisson gives baseline times horizon. A Hawkes process started empty takes
    time to build up its clustering, so the long run rate, baseline over one
    minus the branching ratio, overstates a short horizon. With branching ratio
    n and gap g = decay - excitation, the exact figure is
        baseline / (1 - n) * (T - n * (1 - exp(-g T)) / g).
    An earlier version used the long run rate, which on the severe scenario said
    225 arrivals where the process produces 195, so comparisons described as
    matched on expected demand were not.
    """
    mu, horizon = scenario.baseline_intensity, scenario.horizon_days
    if scenario.arrival_model != "hawkes" or scenario.excitation == 0.0:
        return mu * horizon
    n = scenario.excitation / scenario.decay
    gap = scenario.decay - scenario.excitation
    return mu / (1.0 - n) * (horizon - n * (1.0 - math.exp(-gap * horizon)) / gap)


def expected_demand_fraction(scenario: Scenario) -> float:
    """Expected cumulative redemption demand as a fraction of circulation.

    This is the uncapped expectation. The simulation caps admitted demand at the
    circulation, so a scenario whose fraction here exceeds one does not mean
    holders redeem more than exists; it means the run saturates.
    """
    if scenario.circulation <= 0:
        raise ConfigError("circulation must be positive to compute a demand fraction")
    return expected_arrivals(scenario) * mean_redemption_size(scenario) / scenario.circulation


def with_demand_fraction(scenario: Scenario, fraction: float) -> Scenario:
    """Scale the baseline intensity so that expected demand is `fraction` of the
    circulation, leaving clustering and size distribution untouched.

    This is what makes the size of the run an axis rather than a parameter
    buried in an intensity. Because only the baseline moves, the branching ratio
    and therefore the degree of clustering is unchanged.
    """
    if fraction <= 0.0:
        raise ConfigError(f"demand fraction must be positive, got {fraction}")
    current = expected_demand_fraction(scenario)
    if current <= 0.0:
        raise ConfigError(
            "this scenario has no expected demand, so it cannot be rescaled to a "
            "target fraction"
        )
    factor = fraction / current
    return replace(scenario, baseline_intensity=scenario.baseline_intensity * factor)


def matched_poisson(scenario: Scenario) -> Scenario:
    """A Poisson version of a Hawkes scenario with the same expected cumulative
    demand over the horizon.

    Without this match, comparing the two says only that the Hawkes case
    produced more redemptions. With it, the comparison is about the shape of the
    arrivals rather than their number.
    """
    if scenario.arrival_model != "hawkes":
        return scenario
    target = expected_demand_fraction(scenario)
    flat = replace(scenario, arrival_model="poisson", excitation=0.0)
    return with_demand_fraction(flat, target)


@dataclass(frozen=True)
class CriticalShare:
    """The answer at one point of the frontier."""

    share: float | None          # None when no share in range clears the bar
    breach_probability: float    # at `share`, or at share 1 when None
    stderr: float
    evaluations: int
    monotone: bool               # False when the bisection saw a reversal
    bracketed: bool              # False when even all cash breaches

    def label(self) -> str:
        if self.share is None:
            return "no share clears"
        return f"{self.share:.3f}"


def _breach_at(scenario: Scenario, share: float) -> tuple[float, float]:
    from pegstress.scenarios import run_scenario

    arrays = run_scenario(set_cash_share(scenario, share))
    return breach_probability(arrays), breach_probability_stderr(arrays)


def critical_cash_share(
    scenario: Scenario,
    *,
    max_breach_probability: float = 0.01,
    tolerance: float = 0.005,
    max_evaluations: int = 24,
) -> CriticalShare:
    """The smallest cash share at which breach probability is at or below the
    bar, found by bisection.

    Bisection assumes the breach probability falls as cash rises. That holds
    here by construction rather than by luck: the opening reserve is held fixed,
    so moving face value into cash removes both a settlement lag and a haircut
    and can only make a request easier to meet. The search still checks for a
    reversal and reports one in `monotone` rather than hiding it, because a
    reversal would mean the assumption is wrong for that scenario.

    Every evaluation runs at the scenario's own seed, so all points along the
    search share their random draws and differences between them are the cash
    share alone.
    """
    if not 0.0 < max_breach_probability < 1.0:
        raise ConfigError("max_breach_probability must be between 0 and 1")

    lo, hi = 0.0, 1.0
    p_hi, se_hi = _breach_at(scenario, hi)
    evaluations = 1
    if p_hi > max_breach_probability:
        # Even an all cash reserve breaches. There is nothing to bisect.
        return CriticalShare(None, p_hi, se_hi, evaluations, True, False)

    p_lo, se_lo = _breach_at(scenario, lo)
    evaluations += 1
    monotone = p_lo >= p_hi
    if p_lo <= max_breach_probability:
        # Even a reserve with no cash clears the bar.
        return CriticalShare(lo, p_lo, se_lo, evaluations, monotone, True)

    best, best_p, best_se = hi, p_hi, se_hi
    while hi - lo > tolerance and evaluations < max_evaluations:
        mid = 0.5 * (lo + hi)
        p_mid, se_mid = _breach_at(scenario, mid)
        evaluations += 1
        if p_mid > p_lo or p_mid < p_hi:
            monotone = False
        if p_mid <= max_breach_probability:
            hi, p_hi, se_hi = mid, p_mid, se_mid
            best, best_p, best_se = mid, p_mid, se_mid
        else:
            lo, p_lo = mid, p_mid

    return CriticalShare(best, best_p, best_se, evaluations, monotone, True)


def critical_reserve_ratio(
    scenario: Scenario,
    *,
    max_breach_probability: float = 0.01,
    upper: float = 1.20,
    tolerance: float = 0.001,
    max_evaluations: int = 24,
) -> CriticalShare:
    """The smallest reserve, as a multiple of par, at which breach probability
    is at or below the bar.

    This lever exists because of what the cash share frontier showed. When a run
    saturates, so that cumulative demand approaches the whole circulation, a
    reserve held at exactly par has nothing left to absorb liquidation cost, and
    full payment becomes arithmetically impossible whatever the cash share. The
    margin above par is then the binding constraint, and this is the frontier
    over it.

    `share` on the returned object carries the ratio, not a share. The field is
    reused rather than duplicated because the search is the same search.
    """
    if upper <= 1.0:
        raise ConfigError("upper must exceed 1.0, since a reserve below par cannot clear")

    lo, hi = 1.0, upper
    p_hi, se_hi = _breach_at(replace(scenario, min_reserve_ratio=hi), cash_share(scenario))
    evaluations = 1
    if p_hi > max_breach_probability:
        return CriticalShare(None, p_hi, se_hi, evaluations, True, False)

    p_lo, se_lo = _breach_at(replace(scenario, min_reserve_ratio=lo), cash_share(scenario))
    evaluations += 1
    monotone = p_lo >= p_hi
    if p_lo <= max_breach_probability:
        return CriticalShare(lo, p_lo, se_lo, evaluations, monotone, True)

    best, best_p, best_se = hi, p_hi, se_hi
    while hi - lo > tolerance and evaluations < max_evaluations:
        mid = 0.5 * (lo + hi)
        p_mid, se_mid = _breach_at(replace(scenario, min_reserve_ratio=mid), cash_share(scenario))
        evaluations += 1
        if p_mid > p_lo or p_mid < p_hi:
            monotone = False
        if p_mid <= max_breach_probability:
            hi, p_hi, se_hi = mid, p_mid, se_mid
            best, best_p, best_se = mid, p_mid, se_mid
        else:
            lo, p_lo = mid, p_mid

    return CriticalShare(best, best_p, best_se, evaluations, monotone, True)


@dataclass(frozen=True)
class FrontierPoint:
    demand_fraction: float
    branching_ratio: float
    settlement_lag_days: int
    critical: CriticalShare


def _with_lag(scenario: Scenario, lag_days: int) -> Scenario:
    """Set the settlement lag on every non cash bucket. Cash settles at once by
    definition and is left alone."""
    buckets: list[BucketSpec] = []
    for b in scenario.buckets:
        if b.asset_class == CASH_CLASS:
            buckets.append(b)
        else:
            buckets.append(replace(b, lag_days=lag_days))
    return replace(scenario, buckets=tuple(buckets))


def _with_branching(scenario: Scenario, ratio: float) -> Scenario:
    """Set the Hawkes branching ratio, keeping decay and therefore the kernel
    timescale fixed, then restore the expected demand that changing it moved."""
    if scenario.arrival_model != "hawkes":
        if ratio == 0.0:
            return scenario
        raise ConfigError("branching ratio can only be varied for a hawkes scenario")
    if not 0.0 <= ratio < 1.0:
        raise ConfigError(f"branching ratio must be in [0, 1), got {ratio}")
    target = expected_demand_fraction(scenario)
    changed = replace(scenario, excitation=ratio * scenario.decay)
    return with_demand_fraction(changed, target)


def frontier(
    scenario: Scenario,
    *,
    demand_fractions: Sequence[float],
    branching_ratios: Sequence[float] | None = None,
    settlement_lags: Sequence[int] | None = None,
    max_breach_probability: float = 0.01,
    tolerance: float = 0.005,
) -> list[FrontierPoint]:
    """The critical cash share over a grid of run size, clustering and
    settlement delay.

    Expected demand is held at the requested fraction while the branching ratio
    moves, so clustering changes the shape of the run and not its size. That
    separation is the point of the exercise: without it a frontier over
    clustering would mostly be a frontier over how much was redeemed.
    """
    ratios = list(branching_ratios) if branching_ratios is not None else [
        scenario.excitation / scenario.decay if scenario.arrival_model == "hawkes" else 0.0
    ]
    lags = list(settlement_lags) if settlement_lags is not None else [
        max((b.lag_days for b in scenario.buckets if b.asset_class != CASH_CLASS), default=0)
    ]

    points: list[FrontierPoint] = []
    for fraction in demand_fractions:
        for ratio in ratios:
            for lag in lags:
                case = _with_lag(scenario, lag)
                case = _with_branching(case, ratio)
                case = with_demand_fraction(case, fraction)
                critical = critical_cash_share(
                    case,
                    max_breach_probability=max_breach_probability,
                    tolerance=tolerance,
                )
                points.append(FrontierPoint(fraction, ratio, lag, critical))
    return points
