"""The answer to the question this project asks, for one reserve.

For a given reserve, how much buffer above par keeps a serious missed deadline (more
than 1% of all coins unpaid past it) below a target chance, and how sure is that?

A reserve file gives only the mix of assets and where it came from. Everything else,
the run and the selling costs, comes from scenarios/calibrated.yaml. Uncertain
inputs are drawn from the ranges listed there and in docs/selling_costs.md, each
mapped from a uniform number in [0, 1] so random draws and the sensitivity design
use one mapping.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import NormalDist

import numpy as np
import yaml

from pegstress import buffer as B
from pegstress.config import ConfigError, parse_scenario

ROOT = Path(__file__).resolve().parents[1]
CALIBRATED = ROOT / "scenarios" / "calibrated.yaml"

# Fitted March 2023 values, from docs/calibration_v2.json (hourly, stress).
EVENTS, DAYS = 104, 31
RATE = EVENTS / DAYS          # hourly burn events a day
DECAY = 2.208                 # a day
N_CENTRAL = 0.15

# (name, plain words, low, high, how to map); see docs/selling_costs.md
INPUTS = [
    ("clustering", "how much one redemption sets off others", 0.0, 0.95, "linear"),
    ("pace", "how fast requests arrive", None, None, "normal"),
    ("decay", "how long a burst lasts", 0.5, 2.0, "log"),
    ("sizes", "which observed request sizes", 0.0, 1.0, "seed"),
    ("haircut", "loss on selling an asset", 0.1, 10.0, "log"),
    ("impact", "extra loss from selling a lot at once", 0.19, 10.0, "log"),
    ("impact memory", "how long a sale depresses prices", 0.0, 5.0, "linear"),
    ("start day", "which weekday the run starts", 0.0, 1.0, "weekday"),
]
NAMES = [i[0] for i in INPUTS]
# A low and high end means nothing for these two: one is a resampling seed and the
# other a weekday. They vary in the draws but get no one at a time swing.
SWUNG_OUT = ("sizes", "start day")
WORDS = {i[0]: i[1] for i in INPUTS}
# The central point is the calibrated scenario exactly: for each log range, the u
# that maps to a multiplier of one, so the central impact is 0.0016 and not the
# range's geometric midpoint.
CENTRAL_U = np.array([N_CENTRAL / 0.95, 0.5, 0.5, -1.0, 0.5,
                      math.log(1 / 0.19) / math.log(10.0 / 0.19), 0.2, 0.0])


class ReserveError(ValueError):
    pass


@dataclass
class Reserve:
    name: str
    source: str
    as_of: str
    buckets: list[dict]


def load_reserve(path: str | Path) -> Reserve:
    p = Path(path)
    if not p.exists():
        raise ReserveError(f"{p}: no such file")
    try:
        raw = yaml.safe_load(p.read_text())
    except yaml.YAMLError as e:
        raise ReserveError(f"{p}: not valid YAML ({e})") from None
    return reserve_from_dict(raw, str(p))


def reserve_from_dict(raw, where: str = "reserve") -> Reserve:
    if not isinstance(raw, dict):
        raise ReserveError(f"{where}: expected a mapping with name, source and reserve")
    for key in ("name", "source", "reserve"):
        if key not in raw:
            raise ReserveError(f"{where}: missing '{key}'")
    extra = set(raw) - {"name", "source", "as_of", "reserve"}
    if extra:
        raise ReserveError(f"{where}: unknown keys {sorted(extra)}")
    buckets = raw["reserve"]
    if not isinstance(buckets, list) or not buckets:
        raise ReserveError(f"{where}: 'reserve' must be a list of assets")
    total = 0.0
    for i, b in enumerate(buckets):
        if not isinstance(b, dict):
            raise ReserveError(f"{where}: asset {i + 1} is not a mapping")
        w = b.get("weight")
        if not isinstance(w, (int, float)) or isinstance(w, bool):
            raise ReserveError(f"{where}: asset {i + 1} needs a weight written as a number, "
                               f"found {w!r}")
        if not math.isfinite(w) or w < 0:
            raise ReserveError(f"{where}: asset {i + 1} needs a weight of zero or more")
        total += w
    if abs(total - 1.0) > 1e-6:
        raise ReserveError(f"{where}: weights add to {total:.6f}, they must add to 1")
    return Reserve(name=str(raw["name"]), source=str(raw["source"]),
                   as_of=str(raw.get("as_of", "")), buckets=copy.deepcopy(buckets))


def scenario_for(reserve: Reserve, scale: float = 1.0, window: int = 5, paths: int = 20_000):
    """The calibrated scenario with this reserve, a run `scale` times the March 2023
    pace, and a window of `window` business days. Pass the same scale to draw(),
    which rebuilds the arrival rate from the fitted values."""
    if not scale > 0 or not math.isfinite(scale) or scale > 100:
        raise ReserveError("the run scale must be above zero and at most 100")
    if int(window) != window or window < 0:
        raise ReserveError("the window must be a whole number of business days")
    raw = yaml.safe_load(CALIBRATED.read_text())
    raw["reserve"] = reserve.buckets
    raw["regulatory"]["redemption_window_days"] = int(window)
    raw["simulation"]["paths"] = paths
    # Only the baseline scales: the expected count is baseline / (1 - n), so this
    # scales the run and leaves the branching ratio n alone.
    raw["redemptions"]["baseline_intensity"] *= scale
    try:
        return parse_scenario(raw, source=CALIBRATED)
    except ConfigError as e:
        raise ReserveError(f"{reserve.name}: {e}") from None


def _log(lo, hi, u):
    return lo * (hi / lo) ** u


def _count_factor(n: float, decay: float, horizon: float) -> float:
    """Expected Hawkes arrivals over [0, horizon] per unit baseline, starting empty:
    (T - n (1 - exp(-g T)) / g) / (1 - n) with g = decay (1 - n)."""
    g = decay * (1.0 - n)
    return (horizon - n * (1.0 - math.exp(-g * horizon)) / g) / (1.0 - n)


def draw(base, u, scale: float):
    """The scenario at one point u in [0, 1]^8 of the uncertain inputs. A negative
    entry means the central value. Clustering and its decay are varied at the same
    expected number of requests over the horizon, counted exactly for a path that
    starts empty, so they change how bursty the run is, not how big."""
    u = np.asarray(u, float)
    c = np.where(u < 0, CENTRAL_U, u)
    n = 0.95 * c[0]
    z = NormalDist().inv_cdf(min(max(c[1], 1e-9), 1 - 1e-9))
    rate = RATE * max(0.05, 1 + z / math.sqrt(EVENTS)) * scale
    decay = DECAY * _log(0.5, 2.0, c[2])
    sizes = base.size_samples
    if u[3] >= 0:
        rng = np.random.default_rng(int(u[3] * 2**31))
        sizes = tuple(rng.choice(np.array(base.size_samples), len(base.size_samples)))
    hc, im = _log(0.1, 10.0, c[4]), _log(0.19, 10.0, c[5])
    # The haircut range is the bill selling cost range, so it scales bills only;
    # other haircuts in a reserve file are that file's own stated assumptions.
    buckets = tuple(replace(b, haircut=min(0.95, b.haircut * hc) if b.asset_class == "mas_bill"
                            else b.haircut, impact_k=b.impact_k * im) for b in base.buckets)
    T = base.horizon_days
    baseline = (rate * (1 - N_CENTRAL) * _count_factor(N_CENTRAL, DECAY, T)
                / _count_factor(n, decay, T))
    return replace(base, baseline_intensity=baseline, excitation=n * decay, decay=decay,
                   size_samples=sizes, buckets=buckets,
                   impact_half_life_days=5.0 * c[6],
                   start_weekday=int(min(6, math.floor(7 * c[7]))))


@dataclass
class Answer:
    reserve: str
    scale: float
    window: int
    target: float
    central: B.BufferResult
    draws: np.ndarray          # buffer for each parameter draw; inf above the range
    swing: dict                # input name -> (buffer at low, buffer at high)
    curves: list = None        # (grid, chance) for each draw
    us: list = None            # the point u in [0, 1]^8 of each draw

    def averaged(self):
        """The chance of a serious miss averaged over the draws, which treats the input
        ranges as what is believed about the inputs. Returns the buffer where that
        average first falls to the target (inf if it never does on the grid) and the
        averaged chance at par. Each draw's curve is linear between its own grid
        points, so the answer is coarser than the central one."""
        if not self.curves:
            return float("nan"), float("nan")
        grid = np.unique(np.concatenate([g for g, _ in self.curves]))
        mean = np.mean([np.interp(grid, g, c) for g, c in self.curves], axis=0)
        b = B._crossing(grid, mean, self.target)
        return (float("inf") if not np.isfinite(b) else b), float(mean[0])

    def subset(self, keep):
        """The same answer restricted to the draws where keep(u) is true: a valid
        sample from the narrower range, to show what the averaged answer rests on."""
        idx = [i for i, u in enumerate(self.us) if keep(np.asarray(u))]
        return replace(self, draws=self.draws[idx], curves=[self.curves[i] for i in idx],
                       us=[self.us[i] for i in idx])

    def boot_averaged(self, n: int = 1000, seed: int = 0):
        """2.5% and 97.5% of the averaged buffer over draws resampled with
        replacement: the error from using a finite number of draws."""
        rng = np.random.default_rng(seed)
        k = len(self.curves)
        out = []
        for _ in range(n):
            idx = rng.integers(0, k, k)
            out.append(replace(self, curves=[self.curves[i] for i in idx]).averaged()[0])
        out = np.sort(np.where(np.isfinite(out), out, np.inf))
        return float(out[int(0.025 * (n - 1))]), float(out[int(np.ceil(0.975 * (n - 1)))])

    def share_above(self, x: float) -> float:
        """Share of draws that need a buffer above x."""
        return float(np.mean(self.draws > x))

    def range(self):
        d = self.draws
        # Sorting puts inf (above the range) last; a quantile that lands on or
        # between two infs is inf, never the nan that interpolation would give.
        s = np.sort(d)
        def q(p):
            pos = p * (len(s) - 1)
            lo, hi = int(np.floor(pos)), int(np.ceil(pos))
            if np.isinf(s[hi]):
                return float("inf")
            return float(s[lo] + (s[hi] - s[lo]) * (pos - lo))
        return q(0.05), q(0.5), q(0.95)

    def moves_most(self) -> str | None:
        """The input whose low to high swing moves the buffer most; None if none moves it."""
        size = {k: abs(_cap(v[1]) - _cap(v[0])) for k, v in self.swing.items()}
        top = max(size, key=size.get)
        return top if size[top] > 1e-6 else None


def _cap(x):
    return 0.5 if not np.isfinite(x) else x


def _buffer(s, target, paths, threads, bootstrap=0, seed=0):
    r = B.find_buffer(s, target=target, paths=paths, threads=threads, bootstrap=bootstrap,
                      seed=seed)
    return r, (math.inf if r.above_range else r.buffer)


def answer(reserve: Reserve, target: float = 0.01, scale: float = 1.0, window: int = 5,
           draws: int = 40, paths: int = 4000, central_paths: int = 20_000, threads: int = 4,
           seed: int = 0) -> Answer:
    if not 0 < target < 1:
        raise ReserveError("the target must be a chance between 0 and 1, such as 0.01")
    base = scenario_for(reserve, scale, window)
    central, _ = _buffer(draw(base, -np.ones(8), scale), target, central_paths, threads,
                         bootstrap=200, seed=seed)
    rng = np.random.default_rng(seed)
    vals, curves, us = [], [], []
    for _ in range(draws):
        u = rng.random(8)
        r, v = _buffer(draw(base, u, scale), target, paths, threads)
        us.append(u.tolist())
        vals.append(v)
        curves.append((np.asarray(r.grid, float), np.asarray(r.chance, float)))
    vals = np.array(vals)
    swing = {}
    for i, name in enumerate(NAMES):
        if name in SWUNG_OUT:
            continue
        # The 5th and 95th percentile of each range, one input at a time.
        lo_u, hi_u = 0.05, 0.95
        u = -np.ones(8)
        u[i] = lo_u
        lo = _buffer(draw(base, u, scale), target, paths, threads)[1]
        u[i] = hi_u
        hi = _buffer(draw(base, u, scale), target, paths, threads)[1]
        swing[name] = (lo, hi)
    return Answer(reserve=reserve.name, scale=scale, window=window, target=target,
                  central=central, draws=vals, swing=swing, curves=curves, us=us)


def caveat(reserve: Reserve, ans: Answer) -> str:
    slow = [b for b in reserve.buckets if b.get("lag_days", 0) > ans.window]
    if slow:
        names = ", ".join(str(b.get("name")) for b in slow)
        return (f"{names} cannot be turned into cash inside the {ans.window} day window, so "
                f"the answer rests on the rest of the reserve.")
    edge = [b for b in reserve.buckets if b.get("lag_days", 0) == ans.window
            and b.get("lag_days", 0) > 0]
    if edge:
        names = ", ".join(str(b.get("name")) for b in edge)
        return (f"{names} settles on the last day of the {ans.window} day window, so a request "
                f"made on a closed day, which can only be sold for on the next open day, "
                f"misses. The model sells only for requests already made; holding cash over "
                f"the weekend is not modelled.")
    if ans.central.above_range:
        return ("Even the largest buffer tried is not enough under these assumptions: what "
                "cannot be paid in time is not a share of the reserve that a buffer can fix.")
    top = ans.moves_most()
    if top is None:
        return ("Nothing in the ranges tried moves the buffer: a serious miss needs a loss of over "
                "1% of the float or assets locked past the deadline, and this reserve has neither "
                "under these assumptions.")
    if top in ("impact", "haircut", "impact memory"):
        return ("The cost of selling in a hurry is the least supported input; no public source "
                "fixes it.")
    return ("The run is March 2023 USDC pace times the scale you chose. Real runs can be "
            "bigger, and clustering at the scale of days could not be measured.")


def fmt(x: float) -> str:
    if not np.isfinite(x):
        return "more than 50%"
    return f"{100 * x:.2f}%"
