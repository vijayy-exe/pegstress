"""Running a scenario, and sweeping it across the regulatory levers."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from typing import Any, Iterable, Sequence

from pegstress import _core as core
from pegstress.config import SWEEPABLE, ConfigError, Scenario, parse_sweep
from pegstress.metrics import Summary, summarise

__all__ = [
    "SweepPoint",
    "run_scenario",
    "summarise_scenario",
    "variant",
    "parse_sweep",
    "run_sweep",
    "sensitivity",
    "REGULATORY_LEVERS",
    "SWEEPABLE",
]

# The levers that come from the consultation draft rather than from the
# issuer's own balance sheet or the modeller's assumptions.
REGULATORY_LEVERS = ("redemption_window_days", "min_reserve_ratio")


@dataclass(frozen=True)
class SweepPoint:
    overrides: dict[str, Any]
    summary: Summary

    def label(self) -> str:
        return ", ".join(f"{k}={v}" for k, v in sorted(self.overrides.items()))


def run_scenario(scenario: Scenario, **core_overrides: Any) -> dict:
    """Run one scenario and give back the raw per path arrays."""
    return core.run_paths_arrays(scenario.to_core(**core_overrides))


def summarise_scenario(scenario: Scenario, quantile: float = 0.99, **core_overrides: Any) -> Summary:
    arrays = run_scenario(scenario, **core_overrides)
    return summarise(arrays, scenario.circulation, quantile)


def variant(scenario: Scenario, **overrides: Any) -> Scenario:
    """A copy of the scenario with some fields replaced, validated by rebuilding
    the core configuration from it."""
    unknown = sorted(set(overrides) - SWEEPABLE)
    if unknown:
        raise ConfigError(
            f"sweep: cannot vary {', '.join(unknown)}; "
            f"the fields a sweep may vary are {', '.join(sorted(SWEEPABLE))}"
        )
    changed = replace(scenario, **overrides)
    changed.to_core()  # raises if the combination is not simulable
    return changed


def run_sweep(
    scenario: Scenario,
    sweep: dict[str, Sequence[Any]],
    quantile: float = 0.99,
) -> list[SweepPoint]:
    """Every combination of the swept values, in a stable order.

    Each point reruns from the same seed, so differences between points are
    differences in the parameter and not in the draws.
    """
    if not sweep:
        return [SweepPoint({}, summarise_scenario(scenario, quantile))]
    fields = sorted(sweep)
    points: list[SweepPoint] = []
    for combination in itertools.product(*(sweep[f] for f in fields)):
        overrides = dict(zip(fields, combination))
        points.append(
            SweepPoint(overrides, summarise_scenario(variant(scenario, **overrides), quantile))
        )
    return points


def sensitivity(
    scenario: Scenario,
    field: str,
    values: Iterable[Any],
    metric: str = "breach_probability",
    quantile: float = 0.99,
) -> list[tuple[Any, float, float]]:
    """One lever at a time: the metric at each value, and the slope between
    consecutive values.

    Returns triples of value, metric, slope. The slope at the first value is not
    defined and comes back as NaN. Slopes are a finite difference across the
    values given, so they are only as good as the spacing asked for.
    """
    rows: list[tuple[Any, float, float]] = []
    previous: tuple[float, float] | None = None
    for value in values:
        summary = summarise_scenario(variant(scenario, **{field: value}), quantile)
        current = getattr(summary, metric)
        slope = float("nan")
        if previous is not None and isinstance(value, (int, float)):
            prior_value, prior_metric = previous
            spread = float(value) - prior_value
            slope = (current - prior_metric) / spread if spread else float("nan")
        rows.append((value, current, slope))
        if isinstance(value, (int, float)):
            previous = (float(value), current)
    return rows
