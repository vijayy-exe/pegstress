"""Scenario files: load, validate, and turn into a core configuration.

Validation is deliberately strict. An unknown key is an error rather than a
silently ignored line, because a typo in a scenario file would otherwise change
a result without saying so.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

from pegstress import _core as core

WEIGHT_TOLERANCE = 1e-9

# Fields a sweep may vary. Restricted on purpose: a sweep over an arbitrary
# field would let a scenario file reach into anything, and the levers worth
# sweeping are the regulatory ones plus the shape of the run.
SWEEPABLE = {
    "redemption_window_days",
    "min_reserve_ratio",
    "baseline_intensity",
    "excitation",
    "decay",
    "size_mu",
    "size_sigma",
    "horizon_days",
    "step_days",
    "paths",
    "seed",
    "impact",
    "arrival_model",
    "front_load",
    "coverage_sensitivity",
    "depletion",
    "direct_share",
}


class ConfigError(ValueError):
    """Raised with the path of the offending field and what was wrong with it."""


def _fail(where: str, message: str) -> None:
    raise ConfigError(f"{where}: {message}")


def _require(mapping: Any, where: str, keys: Iterable[str]) -> None:
    if not isinstance(mapping, dict):
        _fail(where, f"expected a mapping, found {type(mapping).__name__}")
    missing = [k for k in keys if k not in mapping]
    if missing:
        _fail(where, f"missing {', '.join(sorted(missing))}")


def _reject_unknown(mapping: dict, where: str, allowed: Iterable[str]) -> None:
    unknown = sorted(set(mapping) - set(allowed))
    if unknown:
        _fail(where, f"unknown {'key' if len(unknown) == 1 else 'keys'} {', '.join(unknown)}")


def _number(mapping: dict, where: str, key: str, *, minimum=None, maximum=None,
            allow_none: bool = False):
    value = mapping.get(key)
    if value is None:
        if allow_none:
            return None
        _fail(f"{where}.{key}", "must be set, no default is assumed")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(f"{where}.{key}", f"must be a number, found {type(value).__name__}")
    if not math.isfinite(value):
        _fail(f"{where}.{key}", f"must be a finite number, found {value}")
    if minimum is not None and value < minimum:
        _fail(f"{where}.{key}", f"must be at least {minimum}, found {value}")
    if maximum is not None and value > maximum:
        _fail(f"{where}.{key}", f"must be at most {maximum}, found {value}")
    return float(value)


def _flag(mapping: dict, where: str, key: str) -> bool:
    value = mapping.get(key, False)
    if not isinstance(value, bool):
        _fail(f"{where}.{key}", f"must be true or false, found {value!r}")
    return value


@dataclass(frozen=True)
class BucketSpec:
    name: str
    asset_class: str
    weight: float
    haircut: float
    lag_days: int
    impact_k: float
    reflexive: float = 0.0
    at_risk: bool = False
    yield_pa: float | None = None
    yield_source: str | None = None


@dataclass(frozen=True)
class Scenario:
    """One scenario file, validated. Every field here came from the file or was
    reported as missing; nothing is defaulted silently except where noted."""

    name: str
    basis: str
    data_retrieved: str | None
    min_reserve_ratio: float
    redemption_window_days: float
    circulation: float
    buckets: tuple[BucketSpec, ...]
    arrival_model: str
    baseline_intensity: float
    excitation: float
    decay: float
    size_dist: str
    size_mu: float
    size_sigma: float
    paths: int
    horizon_days: float
    step_days: float
    seed: int
    impact: str
    impact_half_life_days: float = 0.0
    front_load: float = 0.0
    schedule_file: str | None = None
    schedule_amounts: tuple[float, ...] = ()
    feedback_driver: str = "coverage_book"
    feedback_lag_days: float = 0.0
    market_required_return_pa: float = 0.0
    market_writedown: float = 0.0
    market_fear_premium: float = 0.0
    depeg_threshold: float = 0.99
    market_doubt_until_day: float = 0.0
    business_days: bool = False
    start_weekday: int = 0
    holidays: tuple[int, ...] = ()
    coverage_sensitivity: float = 0.0
    reference_coverage: float = 0.0
    depletion: float = 0.0
    direct_share: float = 1.0
    size_file: str | None = None
    size_samples: tuple[float, ...] = ()
    source: Path | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)
    sweep: dict[str, list] = field(default_factory=dict)

    @property
    def reserve_total(self) -> float:
        """Opening reserve at face value: the float times the required ratio."""
        return self.circulation * self.min_reserve_ratio

    def to_core(self, **overrides: Any) -> "core.SimConfig":
        cfg = core.SimConfig()
        cfg.circulation = self.circulation
        cfg.redemption_window_days = self.redemption_window_days
        cfg.horizon_days = self.horizon_days
        cfg.step_days = self.step_days
        cfg.arrival_model = {
            "hawkes": core.ArrivalModel.Hawkes,
            "schedule": core.ArrivalModel.Schedule,
        }.get(self.arrival_model, core.ArrivalModel.Poisson)
        cfg.arrivals = core.ArrivalParams(
            baseline_intensity=self.baseline_intensity,
            excitation=self.excitation,
            decay=self.decay,
            front_load=self.front_load,
            schedule_amounts=list(self.schedule_amounts),
        )
        cfg.size = core.SizeDist(
            mu=self.size_mu,
            sigma=self.size_sigma,
            empirical=list(self.size_samples),
        )
        cfg.buckets = [
            core.Bucket(
                b.name,
                b.weight * self.reserve_total,
                b.haircut,
                b.lag_days,
                b.impact_k,
                b.reflexive,
                b.at_risk,
            )
            for b in self.buckets
        ]
        cfg.impact = (
            core.ImpactModel.Linear if self.impact == "linear" else core.ImpactModel.SquareRoot
        )
        cfg.impact_half_life_days = self.impact_half_life_days
        cfg.feedback = core.FeedbackParams(
            driver={
                "peg_deviation": core.FeedbackDriver.PegDeviation,
                "market_price": core.FeedbackDriver.MarketPrice,
            }.get(self.feedback_driver, core.FeedbackDriver.CoverageBook),
            coverage_sensitivity=self.coverage_sensitivity,
            reference_coverage=self.reference_coverage,
            depletion=self.depletion,
            lag_days=self.feedback_lag_days,
        )
        cfg.holders = core.HolderParams(direct_share=self.direct_share)
        cfg.market = core.MarketParams(
            required_return_pa=self.market_required_return_pa,
            writedown=self.market_writedown,
            fear_premium=self.market_fear_premium,
        )
        cfg.market.doubt_until_day = self.market_doubt_until_day
        cfg.calendar = core.CalendarParams(
            business_days=self.business_days,
            start_weekday=self.start_weekday,
            holidays=list(self.holidays),
        )
        cfg.depeg_threshold = self.depeg_threshold
        cfg.seed = self.seed
        cfg.paths = self.paths
        for key, value in overrides.items():
            setattr(cfg, key, value)
        core.validate(cfg)
        return cfg

    def assumptions(self) -> dict[str, Any]:
        """Every parameter that shapes a result, flat, for printing in a report.
        A number that is not in here cannot have changed the output."""
        out: dict[str, Any] = {
            "scenario.name": self.name,
            "scenario.basis": self.basis,
            "scenario.source_file": str(self.source) if self.source else None,
            "data.retrieved": self.data_retrieved,
            "regulatory.min_reserve_ratio": self.min_reserve_ratio,
            "regulatory.redemption_window_days": self.redemption_window_days,
            "issuer.circulation": self.circulation,
            "reserve.total_face_value": self.reserve_total,
            "redemptions.model": self.arrival_model,
            "redemptions.front_load": (
                self.front_load
                if self.arrival_model == "schedule" and not self.schedule_amounts
                else None
            ),
            "redemptions.schedule_file": self.schedule_file,
            "redemptions.schedule_days": len(self.schedule_amounts) or None,
            "redemptions.schedule_total": (
                sum(self.schedule_amounts) if self.schedule_amounts else None
            ),
            "redemptions.baseline_intensity_per_day": self.baseline_intensity,
            "redemptions.excitation": self.excitation,
            "redemptions.decay": self.decay,
            "redemptions.branching_ratio": (
                self.excitation / self.decay if self.arrival_model == "hawkes" else 0.0
            ),
            "redemptions.size_dist": self.size_dist,
            "redemptions.size_mu": self.size_mu if self.size_dist == "lognormal" else None,
            "redemptions.size_sigma": (
                self.size_sigma if self.size_dist == "lognormal" else None
            ),
            "redemptions.size_file": self.size_file,
            "redemptions.size_samples": len(self.size_samples) or None,
            "redemptions.size_sample_mean": (
                sum(self.size_samples) / len(self.size_samples) if self.size_samples else None
            ),
            "feedback.driver": self.feedback_driver,
            "market.required_return_pa": self.market_required_return_pa,
            "market.writedown": self.market_writedown,
            "market.fear_premium": self.market_fear_premium,
            "market.depeg_threshold": self.depeg_threshold,
            "market.doubt_until_day": self.market_doubt_until_day or None,
            "calendar.business_days": self.business_days,
            "calendar.start_weekday": (
                _WEEKDAYS[self.start_weekday] if self.business_days else None
            ),
            "calendar.holidays": list(self.holidays) or None,
            "feedback.lag_days": self.feedback_lag_days,
            "feedback.coverage_sensitivity": self.coverage_sensitivity,
            "feedback.reference_coverage": self.reference_coverage or None,
            "feedback.depletion": self.depletion,
            "feedback.effective_branching_ceiling": (
                self.excitation * (1.0 + self.coverage_sensitivity) / self.decay
                if self.arrival_model == "hawkes"
                else 0.0
            ),
            "holders.direct_share": self.direct_share,
            "simulation.paths": self.paths,
            "simulation.horizon_days": self.horizon_days,
            "simulation.step_days": self.step_days,
            "simulation.seed": self.seed,
            "simulation.impact_model": self.impact,
            "simulation.impact_half_life_days": self.impact_half_life_days,
        }
        for b in self.buckets:
            prefix = f"reserve.{b.name}"
            out[f"{prefix}.class"] = b.asset_class
            out[f"{prefix}.weight"] = b.weight
            out[f"{prefix}.face_value"] = b.weight * self.reserve_total
            out[f"{prefix}.haircut"] = b.haircut
            out[f"{prefix}.lag_days"] = b.lag_days
            out[f"{prefix}.impact_k"] = b.impact_k
            out[f"{prefix}.reflexive"] = b.reflexive
            out[f"{prefix}.at_risk"] = b.at_risk
            out[f"{prefix}.yield_pa"] = b.yield_pa
            out[f"{prefix}.yield_source"] = b.yield_source
        return out


_TOP_LEVEL = {
    "meta", "regulatory", "issuer", "reserve", "redemptions", "simulation", "sweep",
    "feedback", "holders", "market", "calendar",
}
_WEEKDAYS = (
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
)
_BUCKET_KEYS = {
    "name", "class", "weight", "haircut", "lag_days", "impact_k", "reflexive",
    "at_risk", "yield_pa", "yield_source",
}


def read_sizes(path: str | Path, *, field: str = "redemptions.size.file",
               allow_zero: bool = False) -> tuple[float, ...]:
    """Read an empirical redemption size file: one positive number a line.

    Blank lines and lines beginning with a hash are ignored, and a single non
    numeric first line is taken as a header. Sizes are resampled uniformly with
    replacement during simulation, so the file is the distribution.
    """
    source = Path(path)
    if not source.exists():
        _fail(field, f"{source}: no such file")
    values: list[float] = []
    for number, line in enumerate(source.read_text().splitlines(), start=1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        try:
            value = float(text.split(",")[0])
        except ValueError:
            if number == 1 and not values:
                continue  # a header line
            _fail(field, f"{source} line {number}: {text!r} is not a number")
        else:
            if value < 0.0 or (value == 0.0 and not allow_zero) or not math.isfinite(value):
                need = "must not be negative" if allow_zero else "must be positive"
                _fail(field, f"{source} line {number}: values {need}, found {value}")
            values.append(value)
    if not values:
        _fail(field, f"{source}: holds no sizes")
    return tuple(values)


def parse_sweep(raw: Any) -> dict[str, list]:
    """The optional `sweep` block: a mapping of field to the values to try."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        _fail("sweep", "expected a mapping of field to list of values")
    out: dict[str, list] = {}
    for field_name, values in raw.items():
        if field_name not in SWEEPABLE:
            _fail(
                f"sweep.{field_name}",
                "cannot be swept; the fields a sweep may vary are "
                + ", ".join(sorted(SWEEPABLE)),
            )
        if not isinstance(values, list) or not values:
            _fail(f"sweep.{field_name}", "expected a non empty list of values")
        out[field_name] = list(values)
    return out


def load_scenario(path: str | Path) -> Scenario:
    source = Path(path)
    if not source.exists():
        raise ConfigError(f"{source}: no such scenario file")
    try:
        raw = yaml.safe_load(source.read_text())
    except yaml.YAMLError as exc:
        raise ConfigError(f"{source}: not valid YAML: {exc}") from exc
    return parse_scenario(raw, source=source)


def parse_scenario(raw: Any, source: Path | None = None) -> Scenario:
    where = str(source) if source else "scenario"
    if not isinstance(raw, dict):
        _fail(where, "expected a mapping at the top level")
    _reject_unknown(raw, where, _TOP_LEVEL)
    _require(raw, where, ["regulatory", "issuer", "reserve", "redemptions", "simulation"])

    meta = raw.get("meta") or {}
    _reject_unknown(meta, "meta", {"name", "basis", "data_retrieved", "notes"})

    regulatory = raw["regulatory"]
    _reject_unknown(regulatory, "regulatory", {"min_reserve_ratio", "redemption_window_days"})
    min_ratio = _number(regulatory, "regulatory", "min_reserve_ratio", minimum=0.0)
    window = _number(regulatory, "regulatory", "redemption_window_days", minimum=0.0)

    issuer = raw["issuer"]
    _reject_unknown(issuer, "issuer", {"circulation"})
    circulation = _number(issuer, "issuer", "circulation", minimum=0.0)
    if circulation <= 0.0:
        _fail("issuer.circulation", "must be positive")

    feedback = raw.get("feedback") or {}
    _reject_unknown(
        feedback,
        "feedback",
        {"driver", "coverage_sensitivity", "reference_coverage", "depletion", "lag_days"},
    )
    feedback_driver = str(feedback.get("driver", "coverage_book"))
    if feedback_driver not in {"coverage_book", "peg_deviation", "market_price"}:
        _fail(
            "feedback.driver",
            "expected coverage_book, peg_deviation or market_price, got "
            f"{feedback_driver}",
        )
    coverage_sensitivity = (
        _number(feedback, "feedback", "coverage_sensitivity", minimum=0.0)
        if "coverage_sensitivity" in feedback
        else 0.0
    )
    reference_coverage = (
        _number(feedback, "feedback", "reference_coverage", minimum=0.0)
        if "reference_coverage" in feedback
        else 0.0
    )
    depletion = (
        _number(feedback, "feedback", "depletion", minimum=0.0, maximum=1.0)
        if "depletion" in feedback
        else 0.0
    )
    feedback_lag_days = (
        _number(feedback, "feedback", "lag_days", minimum=0.0)
        if "lag_days" in feedback
        else 0.0
    )

    holders = raw.get("holders") or {}
    _reject_unknown(holders, "holders", {"direct_share"})
    direct_share = (
        _number(holders, "holders", "direct_share", minimum=0.0, maximum=1.0)
        if "direct_share" in holders
        else 1.0
    )
    if direct_share <= 0.0:
        _fail("holders.direct_share", "must be above 0; nobody could redeem at all")

    market = raw.get("market") or {}
    _reject_unknown(
        market,
        "market",
        {"required_return_pa", "writedown", "fear_premium", "depeg_threshold", "doubt_until_day"},
    )
    market_required_return_pa = (
        _number(market, "market", "required_return_pa", minimum=0.0)
        if "required_return_pa" in market
        else 0.0
    )
    market_writedown = (
        _number(market, "market", "writedown", minimum=0.0, maximum=1.0)
        if "writedown" in market
        else 0.0
    )
    market_fear_premium = (
        _number(market, "market", "fear_premium", minimum=0.0, maximum=1.0)
        if "fear_premium" in market
        else 0.0
    )
    depeg_threshold = (
        _number(market, "market", "depeg_threshold", minimum=0.0, maximum=1.0)
        if "depeg_threshold" in market
        else 0.99
    )

    market_doubt_until_day = (
        _number(market, "market", "doubt_until_day", minimum=0.0)
        if "doubt_until_day" in market
        else 0.0
    )

    calendar = raw.get("calendar") or {}
    _reject_unknown(calendar, "calendar", {"business_days", "start_weekday", "holidays"})
    business_days = calendar.get("business_days", False)
    if not isinstance(business_days, bool):
        _fail("calendar.business_days", "must be true or false")
    weekday = str(calendar.get("start_weekday", "monday")).lower()
    if weekday not in _WEEKDAYS:
        _fail("calendar.start_weekday", f"expected a weekday name, found {weekday!r}")
    holidays = calendar.get("holidays") or []
    if not all(isinstance(h, int) and not isinstance(h, bool) and h >= 1 for h in holidays):
        _fail("calendar.holidays", "expected whole day numbers counted from 1")

    reserve = raw["reserve"]
    if not isinstance(reserve, list) or not reserve:
        _fail("reserve", "expected a non empty list of asset buckets")
    buckets = []
    seen_names: set[str] = set()
    for i, entry in enumerate(reserve):
        at = f"reserve[{i}]"
        if not isinstance(entry, dict):
            _fail(at, "expected a mapping")
        _reject_unknown(entry, at, _BUCKET_KEYS)
        _require(entry, at, ["name", "class", "weight", "haircut", "lag_days", "impact_k"])
        name = str(entry["name"])
        if name in seen_names:
            _fail(at, f"duplicate bucket name {name}")
        seen_names.add(name)
        lag = entry["lag_days"]
        if isinstance(lag, bool) or not isinstance(lag, int) or lag < 0:
            _fail(f"{at}.lag_days", f"must be a whole number of days, found {lag!r}")
        buckets.append(
            BucketSpec(
                name=name,
                asset_class=str(entry["class"]),
                weight=_number(entry, at, "weight", minimum=0.0, maximum=1.0),
                haircut=_number(entry, at, "haircut", minimum=0.0, maximum=0.999),
                lag_days=lag,
                impact_k=_number(entry, at, "impact_k", minimum=0.0),
                reflexive=(
                    _number(entry, at, "reflexive", minimum=0.0)
                    if "reflexive" in entry
                    else 0.0
                ),
                at_risk=_flag(entry, f"reserve[{i}]", "at_risk"),
                yield_pa=_number(entry, at, "yield_pa", allow_none=True),
                yield_source=entry.get("yield_source"),
            )
        )
    weight_total = sum(b.weight for b in buckets)
    if abs(weight_total - 1.0) > WEIGHT_TOLERANCE:
        _fail("reserve", f"bucket weights must sum to 1, they sum to {weight_total!r}")

    redemptions = raw["redemptions"]
    _reject_unknown(
        redemptions,
        "redemptions",
        {"model", "baseline_intensity", "excitation", "decay", "size", "front_load",
         "schedule_file"},
    )
    _require(redemptions, "redemptions", ["model", "baseline_intensity", "size"])
    model = redemptions["model"]
    if model not in {"poisson", "hawkes", "schedule"}:
        _fail(
            "redemptions.model",
            f"must be poisson, hawkes or schedule, found {model!r}",
        )
    baseline = _number(redemptions, "redemptions", "baseline_intensity", minimum=0.0)
    decay = _number(redemptions, "redemptions", "decay", minimum=1e-12) if "decay" in redemptions else 1.0
    excitation = (
        _number(redemptions, "redemptions", "excitation", minimum=0.0)
        if "excitation" in redemptions
        else 0.0
    )
    if model in {"poisson", "schedule"} and excitation:
        _fail(
            "redemptions.excitation",
            f"must be zero or absent when the model is {model}",
        )
    front_load = (
        _number(redemptions, "redemptions", "front_load", minimum=0.0, maximum=0.95)
        if "front_load" in redemptions
        else 0.0
    )
    schedule_file = redemptions.get("schedule_file")
    schedule_amounts: tuple[float, ...] = ()
    if schedule_file is not None:
        if model != "schedule":
            _fail(
                "redemptions.schedule_file",
                "only applies to the schedule model, which is the deterministic one",
            )
        path = Path(schedule_file)
        if source is not None and not path.is_absolute():
            path = (source.parent / path).resolve()
        schedule_amounts = read_sizes(path, field="redemptions.schedule_file", allow_zero=True)
    if model != "schedule" and front_load:
        _fail(
            "redemptions.front_load",
            "only applies to the schedule model, which is the deterministic one",
        )
    if model == "hawkes" and excitation >= decay:
        _fail(
            "redemptions.excitation",
            f"must be below decay ({decay}); at or above it the branching ratio reaches "
            "one and the process explodes",
        )

    size = redemptions["size"]
    _reject_unknown(size, "redemptions.size", {"dist", "mu", "sigma", "file"})
    _require(size, "redemptions.size", ["dist"])
    size_dist = size["dist"]
    if size_dist not in {"lognormal", "empirical"}:
        _fail(
            "redemptions.size.dist",
            f"must be lognormal or empirical, found {size_dist!r}",
        )
    size_file = None
    size_samples: tuple[float, ...] = ()
    if size_dist == "lognormal":
        _require(size, "redemptions.size", ["mu", "sigma"])
        size_mu = _number(size, "redemptions.size", "mu")
        size_sigma = _number(size, "redemptions.size", "sigma", minimum=0.0)
    else:
        _require(size, "redemptions.size", ["file"])
        size_mu, size_sigma = 0.0, 1.0
        size_file = str(size["file"])
        # Relative to the scenario file, so a scenario can be run from anywhere.
        base = source.parent if source else Path.cwd()
        size_samples = read_sizes(base / size_file)

    simulation = raw["simulation"]
    _reject_unknown(simulation, "simulation", {"paths", "horizon_days", "step_days", "seed", "impact", "impact_half_life_days"})
    _require(simulation, "simulation", ["paths", "horizon_days", "seed"])
    paths = simulation["paths"]
    if isinstance(paths, bool) or not isinstance(paths, int) or paths < 1:
        _fail("simulation.paths", f"must be a whole number of paths, found {paths!r}")
    horizon = _number(simulation, "simulation", "horizon_days", minimum=1e-12)
    step = _number(simulation, "simulation", "step_days", minimum=1e-12) if "step_days" in simulation else 1.0
    if step > horizon:
        _fail("simulation.step_days", f"is longer than the horizon of {horizon} days")
    seed = simulation["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        _fail("simulation.seed", f"must be a non negative whole number, found {seed!r}")
    impact = simulation.get("impact", "sqrt")
    if impact not in {"sqrt", "linear"}:
        _fail("simulation.impact", f"must be sqrt or linear, found {impact!r}")
    impact_half_life = (
        _number(simulation, "simulation", "impact_half_life_days", minimum=0.0)
        if "impact_half_life_days" in simulation else 0.0
    )

    notes = meta.get("notes") or []
    if isinstance(notes, str):
        notes = [notes]

    return Scenario(
        name=str(meta.get("name") or (source.stem if source else "unnamed")),
        basis=str(meta.get("basis") or "unstated"),
        data_retrieved=meta.get("data_retrieved"),
        min_reserve_ratio=min_ratio,
        redemption_window_days=window,
        circulation=circulation,
        buckets=tuple(buckets),
        arrival_model=model,
        front_load=front_load,
        schedule_file=str(schedule_file) if schedule_file is not None else None,
        schedule_amounts=schedule_amounts,
        baseline_intensity=baseline,
        excitation=excitation,
        decay=decay,
        size_dist=size_dist,
        size_mu=size_mu,
        size_sigma=size_sigma,
        size_file=size_file,
        size_samples=size_samples,
        paths=paths,
        horizon_days=horizon,
        step_days=step,
        seed=seed,
        impact=impact,
        impact_half_life_days=impact_half_life,
        feedback_driver=feedback_driver,
        feedback_lag_days=feedback_lag_days,
        market_required_return_pa=market_required_return_pa,
        market_writedown=market_writedown,
        market_fear_premium=market_fear_premium,
        depeg_threshold=depeg_threshold,
        market_doubt_until_day=market_doubt_until_day,
        business_days=business_days,
        start_weekday=_WEEKDAYS.index(weekday),
        holidays=tuple(holidays),
        coverage_sensitivity=coverage_sensitivity,
        reference_coverage=reference_coverage,
        depletion=depletion,
        direct_share=direct_share,
        source=source,
        notes=tuple(str(n) for n in notes),
        sweep=parse_sweep(raw.get("sweep")),
    )
