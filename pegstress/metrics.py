"""Distributional metrics over a set of paths.

Every function takes the array dictionary the core returns and gives back plain
numbers, so that a report, a sweep and a test all read the same values from the
same place.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np


@dataclass(frozen=True)
class Summary:
    paths: int
    breach_probability: float
    mean_time_to_first_breach: float      # over breaching paths only, NaN if none
    median_time_to_first_breach: float
    mean_peak_unmet: float
    max_peak_unmet: float
    shortfall_quantile: float             # the quantile the two figures below use
    peak_unmet_at_quantile: float
    expected_shortfall: float             # mean peak unmet in the worst tail
    mean_terminal_par_coverage: float
    min_terminal_par_coverage: float
    mean_liquidation_cost: float
    mean_total_demand: float
    mean_total_paid: float
    unmet_share_of_circulation: float     # mean peak unmet over the float
    mean_arrivals: float
    truncated_paths: int                  # paths where demand hit the circulation cap

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def _standard_error(values: np.ndarray) -> float:
    if values.size < 2:
        return float("nan")
    return float(np.std(values, ddof=1) / np.sqrt(values.size))


def breach_probability(arrays: dict) -> float:
    """Share of paths with demand unpaid past the redemption window. The window
    itself is a scenario parameter, so this is already a within window figure."""
    breached = np.asarray(arrays["breached"], dtype=bool)
    return float(breached.mean()) if breached.size else float("nan")


def breach_probability_stderr(arrays: dict) -> float:
    """Monte Carlo standard error of the breach probability. Reported because a
    probability from a finite number of paths is an estimate, not a fact."""
    breached = np.asarray(arrays["breached"], dtype=float)
    return _standard_error(breached)


def expected_shortfall(arrays: dict, quantile: float = 0.99) -> float:
    """Mean peak unmet demand over the worst tail of paths. With quantile 0.99
    this is the average over the worst one percent, so it reads across to the
    usual expected shortfall even though the quantity is a shortfall of cash
    rather than a loss."""
    if not 0.0 < quantile < 1.0:
        raise ValueError(f"quantile must be strictly between 0 and 1, got {quantile}")
    unmet = np.asarray(arrays["peak_unmet"], dtype=float)
    if unmet.size == 0:
        return float("nan")
    cut = np.quantile(unmet, quantile)
    tail = unmet[unmet >= cut]
    return float(tail.mean()) if tail.size else float(cut)


def summarise(arrays: dict, circulation: float, quantile: float = 0.99) -> Summary:
    breached = np.asarray(arrays["breached"], dtype=bool)
    times = np.asarray(arrays["time_to_first_breach"], dtype=float)
    unmet = np.asarray(arrays["peak_unmet"], dtype=float)
    coverage = np.asarray(arrays["terminal_par_coverage"], dtype=float)
    cost = np.asarray(arrays["liquidation_cost"], dtype=float)
    demand = np.asarray(arrays["total_demand"], dtype=float)
    paid = np.asarray(arrays["total_paid"], dtype=float)
    produced = np.asarray(arrays["arrivals"], dtype=float)
    admitted = np.asarray(arrays["arrivals_admitted"], dtype=float)

    breach_times = times[breached]
    return Summary(
        paths=int(unmet.size),
        breach_probability=float(breached.mean()) if breached.size else float("nan"),
        mean_time_to_first_breach=float(breach_times.mean()) if breach_times.size else float("nan"),
        median_time_to_first_breach=(
            float(np.median(breach_times)) if breach_times.size else float("nan")
        ),
        mean_peak_unmet=float(unmet.mean()) if unmet.size else float("nan"),
        max_peak_unmet=float(unmet.max()) if unmet.size else float("nan"),
        shortfall_quantile=quantile,
        peak_unmet_at_quantile=float(np.quantile(unmet, quantile)) if unmet.size else float("nan"),
        expected_shortfall=expected_shortfall(arrays, quantile),
        mean_terminal_par_coverage=float(coverage.mean()) if coverage.size else float("nan"),
        min_terminal_par_coverage=float(coverage.min()) if coverage.size else float("nan"),
        mean_liquidation_cost=float(cost.mean()) if cost.size else float("nan"),
        mean_total_demand=float(demand.mean()) if demand.size else float("nan"),
        mean_total_paid=float(paid.mean()) if paid.size else float("nan"),
        unmet_share_of_circulation=(
            float(unmet.mean() / circulation) if circulation > 0 and unmet.size else float("nan")
        ),
        mean_arrivals=float(produced.mean()) if produced.size else float("nan"),
        truncated_paths=int(np.sum(admitted < produced)),
    )


def histogram(arrays: dict, key: str = "peak_unmet", bins: int = 40):
    """Counts and bin edges, for the report's charts."""
    values = np.asarray(arrays[key], dtype=float)
    values = values[np.isfinite(values)]
    if values.size == 0:
        return np.zeros(0), np.zeros(0)
    counts, edges = np.histogram(values, bins=bins)
    return counts, edges
