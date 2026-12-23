"""Fit arrival models to event times: a Poisson process with a varying rate, and a
Hawkes process on top of the same rate.

Time is in hours. The background rate is piecewise constant on hourly bins and
multiplicative: a level for each 7 day week counted from the start, times a factor
for the hour of day, times a factor for the day of week. numpy only, so the package
keeps its three runtime dependencies; the optimiser is a plain Nelder Mead.

This module is what docs/analysis_plan.md describes. It is tested on simulated data
with known parameters in tests/test_eventfit.py and bench/estimator_check.py.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

HOURS_PER_WEEK = 168


# ---------------------------------------------------------------- optimiser
def nelder_mead(f, x0, step=0.5, max_evals=2000, tol=1e-7):
    """Minimise f from x0. Returns (x, f(x)). Standard coefficients."""
    x0 = np.asarray(x0, float)
    n = len(x0)
    pts = [x0] + [x0 + step * np.eye(n)[i] for i in range(n)]
    vals = [f(p) for p in pts]
    evals = n + 1
    while evals < max_evals:
        order = np.argsort(vals)
        pts = [pts[i] for i in order]
        vals = [vals[i] for i in order]
        if abs(vals[-1] - vals[0]) <= tol * (abs(vals[0]) + tol):
            break
        centroid = np.mean(pts[:-1], axis=0)
        xr = centroid + (centroid - pts[-1])
        fr = f(xr)
        evals += 1
        if fr < vals[0]:
            xe = centroid + 2 * (centroid - pts[-1])
            fe = f(xe)
            evals += 1
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = centroid + 0.5 * (pts[-1] - centroid)
            fc = f(xc)
            evals += 1
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                for i in range(1, n + 1):
                    pts[i] = pts[0] + 0.5 * (pts[i] - pts[0])
                    vals[i] = f(pts[i])
                evals += n
    i = int(np.argmin(vals))
    return pts[i], vals[i]


# ---------------------------------------------------------------- background
@dataclass
class Background:
    """Hourly rate shape b on [0, T). rate[k] is events per hour in bin k."""

    rate: np.ndarray
    week: np.ndarray
    hour: np.ndarray
    dow: np.ndarray
    start_dow: int  # day of week of hour 0, Monday 0

    @property
    def horizon(self) -> float:
        return float(len(self.rate))

    def at(self, t: np.ndarray) -> np.ndarray:
        k = np.minimum(np.floor(t).astype(int), len(self.rate) - 1)
        return self.rate[k]

    def integral(self, upto: np.ndarray | float) -> np.ndarray:
        """Integral of the rate from 0 to each time."""
        cum = np.concatenate([[0.0], np.cumsum(self.rate)])
        t = np.asarray(upto, float)
        k = np.minimum(np.floor(t).astype(int), len(self.rate) - 1)
        return cum[k] + (t - k) * self.rate[k]


def _factors(n_hours: int, start_dow: int):
    k = np.arange(n_hours)
    return k // HOURS_PER_WEEK, k % 24, (start_dow + k // 24) % 7


def fit_background(times: np.ndarray, n_hours: int, start_dow: int = 0,
                   mask: np.ndarray | None = None, iters: int = 200,
                   weights: np.ndarray | None = None) -> Background:
    """Poisson maximum likelihood for rate = week x hour x dow, by iterative scaling.

    mask marks the hourly bins that are observed; unobserved bins are ignored in the
    fit and their week level is left as nan.
    """
    counts = np.bincount(np.minimum(np.floor(times).astype(int), n_hours - 1),
                         weights=weights, minlength=n_hours).astype(float)
    obs = np.ones(n_hours, bool) if mask is None else mask.astype(bool)
    w, h, d = _factors(n_hours, start_dow)
    nw = w.max() + 1
    W, H, D = np.ones(nw), np.ones(24), np.ones(7)
    for _ in range(iters):
        old = (W.copy(), H.copy(), D.copy())
        for arr, idx, size in ((W, w, nw), (H, h, 24), (D, d, 7)):
            fitted = W[w] * H[h] * D[d]
            num = np.bincount(idx[obs], counts[obs], size)
            den = np.bincount(idx[obs], fitted[obs], size)
            with np.errstate(invalid="ignore", divide="ignore"):
                ratio = np.where(den > 0, num / den, np.nan)
            arr *= np.where(np.isnan(ratio), 1.0, ratio)
            if arr is W:
                arr[den == 0] = np.nan
        # Identify the scale: hour and dow factors average one.
        sh, sd = np.mean(H), np.mean(D)
        H /= sh
        D /= sd
        W *= sh * sd
        if all(np.allclose(a, b, rtol=1e-10, equal_nan=True) for a, b in zip((W, H, D), old)):
            break
    rate = np.nan_to_num(W[w] * H[h] * D[d], nan=0.0)
    return Background(rate=rate, week=W, hour=H, dow=D, start_dow=start_dow)


def with_week_levels(bg: Background, week: np.ndarray) -> Background:
    w, h, d = _factors(len(bg.rate), bg.start_dow)
    return Background(rate=week[w] * bg.hour[h] * bg.dow[d], week=week, hour=bg.hour,
                      dow=bg.dow, start_dow=bg.start_dow)


# ---------------------------------------------------------------- Hawkes
def excitation_sums(t: np.ndarray, beta: float) -> np.ndarray:
    """A_i = sum over earlier events j (t_j strictly before t_i) of exp(-beta (t_i - t_j)).

    Events at the same instant do not excite each other. Computed in segments short
    enough that exp(beta dt) cannot overflow, carrying the decayed sum between them.
    """
    n = len(t)
    out = np.zeros(n)
    if n == 0:
        return out
    seg = max(1e-9, 300.0 / beta)
    carry, carry_t = 0.0, t[0]
    i = 0
    while i < n:
        t0 = t[i]
        j = int(np.searchsorted(t, t0 + seg, "left"))
        j = max(j, i + 1)
        while j < n and t[j] == t[j - 1]:  # keep ties in one segment
            j += 1
        tt = t[i:j]
        e = np.exp(beta * (tt - t0))
        cs = np.concatenate([[0.0], np.cumsum(e)])
        first = np.searchsorted(tt, tt, "left")  # first index of each tie group
        within = np.exp(-beta * (tt - t0)) * cs[first]
        out[i:j] = carry * np.exp(-beta * (tt - carry_t)) + within
        carry = carry * np.exp(-beta * (tt[-1] - carry_t)) + np.exp(-beta * (tt[-1] - t0)) * cs[-1]
        carry_t = tt[-1]
        i = j
    return out


def hawkes_loglik(t: np.ndarray, bg: Background, c: float, alpha: float, beta: float,
                  start: float = 0.0, end: float | None = None) -> float:
    """Log likelihood on [start, end) of events t, with no history before start."""
    end = bg.horizon if end is None else end
    lam = c * bg.at(t)
    if alpha > 0:
        lam = lam + alpha * excitation_sums(t, beta)
    if np.any(lam <= 0):
        return -np.inf
    comp = c * (bg.integral(end) - bg.integral(start))
    if alpha > 0:
        comp += alpha / beta * np.sum(1.0 - np.exp(-beta * (end - t)))
    return float(np.sum(np.log(lam)) - comp)


def compensator(t: np.ndarray, bg: Background, c: float, alpha: float, beta: float) -> np.ndarray:
    """Lambda(t_i) from 0, for time rescaling."""
    lam = c * bg.integral(t)
    if alpha > 0 and len(t):
        # Integral of the excitation up to t_i: sum over j < i of (1 - exp(-beta (t_i - t_j))) / beta
        a = excitation_sums(t, beta)
        first = np.searchsorted(t, t, "left")
        lam = lam + alpha / beta * (first - a)
    return lam


@dataclass
class HawkesFit:
    c: float
    alpha: float
    beta: float
    loglik: float
    poisson_loglik: float

    @property
    def n(self) -> float:
        return self.alpha / self.beta


def _segments_loglik(t, bg, c, alpha, beta, segments):
    total = 0.0
    for a, b in segments:
        lo, hi = np.searchsorted(t, a, "left"), np.searchsorted(t, b, "left")
        total += hawkes_loglik(t[lo:hi], bg, c, alpha, beta, a, b)
    return total


def fit_hawkes(t: np.ndarray, bg: Background, segments=None, n_fixed: float | None = None,
               start=(0.3, 1.0)) -> HawkesFit:
    """Maximum likelihood for c, n = alpha / beta and beta, background shape fixed.

    segments: list of (start, end) windows, each with no history from before it.
    n_fixed: hold the branching ratio there (for profile likelihood).
    """
    segments = [(0.0, bg.horizon)] if segments is None else segments
    t = np.sort(np.asarray(t, float))

    def unpack(x):
        c = float(np.exp(x[0]))
        if n_fixed is None:
            n = float(1.0 / (1.0 + np.exp(-x[1])))
            beta = float(np.exp(x[2]))
        else:
            n, beta = n_fixed, float(np.exp(x[1]))
        return c, n * beta, beta

    def nll(x):
        c, a, b = unpack(x)
        if not (1e-4 < b < 1e4):
            return 1e300
        v = _segments_loglik(t, bg, c, a, b, segments)
        return -v if np.isfinite(v) else 1e300

    pois = _segments_loglik(t, bg, 1.0, 0.0, 1.0, segments)
    n0, b0 = start
    if n_fixed is None:
        x0 = [np.log(1 - n0), np.log(n0 / (1 - n0)), np.log(b0)]
    else:
        x0 = [np.log(max(1e-3, 1 - n_fixed)), np.log(b0)]
    best = None
    for b_try in (b0, b0 * 10, b0 / 10):  # a few starts, decay is often multimodal
        x0[-1] = np.log(b_try)
        x, v = nelder_mead(nll, x0, step=0.7, max_evals=1500)
        x, v = nelder_mead(nll, x, step=0.1, max_evals=800)
        if best is None or v < best[1]:
            best = (x, v)
    c, a, b = unpack(best[0])
    return HawkesFit(c=c, alpha=a, beta=b, loglik=-best[1], poisson_loglik=pois)


def background_share(t: np.ndarray, bg: Background, fit: "HawkesFit") -> np.ndarray:
    """Chance that each event came from the background rather than from an earlier
    event: c b(t_i) over the whole intensity at t_i."""
    base = fit.c * bg.at(t)
    return base / (base + fit.alpha * excitation_sums(t, fit.beta))


def fit_declustered(t: np.ndarray, n_hours: int, start_dow: int = 0, mask=None,
                    segments=None, rounds: int = 4):
    """Fit background and clustering together by stochastic declustering
    (Zhuang, Ogata and Vere-Jones, 2002). The background is first fitted to all
    events, which credits it with offspring and biases the branching ratio down.
    Each round refits it with every event weighted by its chance of being a
    background event, then refits the clustering. Returns (background, fit)."""
    t = np.sort(np.asarray(t, float))
    bg = fit_background(t, n_hours, start_dow, mask)
    fit = fit_hawkes(t, bg, segments)
    for _ in range(rounds):
        w = background_share(t, bg, fit)
        shape = fit_background(t, n_hours, start_dow, mask, weights=w)
        total = np.sum(shape.rate)
        if total <= 0:
            break
        # Keep the shape on the scale of all events; c absorbs the difference.
        scale = len(t) / total
        bg = E_scale(shape, scale)
        fit = fit_hawkes(t, bg, segments, start=(max(0.05, min(0.9, fit.n)), fit.beta))
    return bg, fit


def E_scale(bg: Background, k: float) -> Background:
    return Background(rate=bg.rate * k, week=bg.week * k, hour=bg.hour, dow=bg.dow,
                      start_dow=bg.start_dow)


def profile_loglik(t, bg, fit: HawkesFit, segments=None, grid=None):
    """Profile log likelihood of the branching ratio on a grid. At zero the model
    is the Poisson null with its constant free."""
    grid = np.linspace(0.0, 0.95, 39) if grid is None else np.asarray(grid, float)
    segs = [(0.0, bg.horizon)] if segments is None else segments
    prof = []
    for n in grid:
        if n == 0:
            prof.append(_poisson_scaled(np.sort(t), bg, segs))
        else:
            prof.append(fit_hawkes(t, bg, segments, n_fixed=float(n), start=(n, fit.beta)).loglik)
    return grid, np.array(prof)


def profile_interval(t, bg, fit: HawkesFit, segments=None, level_drop=1.92,
                     grid=None) -> tuple[float, float]:
    """95% profile likelihood interval for the branching ratio, with linear
    interpolation between grid points where the profile crosses the cut."""
    grid, prof = profile_loglik(t, bg, fit, segments, grid)
    g = np.append(grid, fit.n)
    p = np.append(prof, fit.loglik)
    order = np.argsort(g)
    g, p = g[order], p[order]
    best = p.max()
    cut = best - level_drop
    k = int(np.argmax(p))
    lo = g[0]
    for i in range(k, 0, -1):
        if p[i - 1] < cut:
            lo = g[i - 1] + (cut - p[i - 1]) / (p[i] - p[i - 1]) * (g[i] - g[i - 1])
            break
    hi = g[-1]
    for i in range(k, len(g) - 1):
        if p[i + 1] < cut:
            hi = g[i] + (p[i] - cut) / (p[i] - p[i + 1]) * (g[i + 1] - g[i])
            break
    return float(lo), float(hi)


def _poisson_scaled(t, bg, segments):
    # Poisson with the background scaled by its own best constant.
    n = sum(np.searchsorted(t, b) - np.searchsorted(t, a) for a, b in segments)
    mass = sum(bg.integral(b) - bg.integral(a) for a, b in segments)
    c = n / mass if mass > 0 else 1.0
    return _segments_loglik(t, bg, c, 0.0, 1.0, segments)


def ks_exponential(gaps: np.ndarray) -> float:
    """Kolmogorov Smirnov distance of gaps from an exponential with mean one."""
    g = np.sort(gaps)
    n = len(g)
    if n == 0:
        return float("nan")
    cdf = 1.0 - np.exp(-g)
    i = np.arange(1, n + 1)
    return float(max(np.max(i / n - cdf), np.max(cdf - (i - 1) / n)))


# ---------------------------------------------------------------- simulation
def simulate(bg: Background, c: float, n: float, beta: float, rng: np.random.Generator,
             batch_hours: float = 0.0) -> np.ndarray:
    """Hawkes by its cluster form: immigrants from c b(t), each event has
    Poisson(n) children at exponential delays with rate beta. With batch_hours set,
    every event is moved to the end of its batching interval, as a processor that
    acts in batches would record it."""
    T = bg.horizon
    counts = rng.poisson(c * bg.rate)
    hours = np.repeat(np.arange(len(bg.rate)), counts)
    gen = hours + rng.random(len(hours))
    out = [gen]
    while n > 0 and len(gen):
        kids = rng.poisson(n, len(gen))
        if kids.sum() == 0:
            break
        parent = np.repeat(gen, kids)
        gen = parent + rng.exponential(1.0 / beta, len(parent))
        gen = gen[gen < T]
        out.append(gen)
    t = np.sort(np.concatenate(out))
    if batch_hours > 0:
        t = np.minimum(np.ceil(t / batch_hours) * batch_hours, T - 1e-9)
        t = np.sort(t)
    return t


def merge_close(t: np.ndarray, amounts: np.ndarray, gap_hours: float):
    """Merge events closer than gap_hours to the previous one (chained), amounts
    summed, time of the first. gap 0 merges events at the same instant only."""
    if len(t) == 0:
        return t, amounts
    d = np.diff(t)
    new = np.concatenate([[True], d > gap_hours if gap_hours > 0 else d > 0])
    gid = np.cumsum(new) - 1
    return t[new], np.bincount(gid, amounts)
