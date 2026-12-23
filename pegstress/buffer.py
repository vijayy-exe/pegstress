"""How much reserve above par keeps a serious miss below a target chance.

A serious miss is more than 1% of all coins unpaid past their deadline. The buffer
is the reserve above par, in the scenario's own mix of assets: a buffer of 0.02
means every asset is 2% larger than at par.

Every buffer on the grid is run on the same paths (common random numbers), so the
miss chance falls smoothly as the buffer grows and differences between buffers are
not noise. Simulation error in the buffer comes from a bootstrap over paths.
Optionally, paths are drawn from a tilted proposal and reweighted
(importance sampling); the weights depend only on the arrivals, never on the
reserve, so one set of weights serves the whole grid.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from pegstress import _core as core
from pegstress.config import Scenario

SERIOUS = 0.01
COARSE = (0.0, 0.0025, 0.005, 0.01, 0.015, 0.02, 0.03, 0.04, 0.06, 0.08, 0.10, 0.15,
          0.20, 0.30, 0.50)
# Refine until the step around the answer is this narrow. Linear crossing within a
# step is only a guess when the chance jumps, so the step is reported as resolution.
RESOLUTION = 0.0005


@dataclass
class BufferResult:
    buffer: float          # nan when even the largest buffer tried is not enough
    sim_low: float         # 2.5% and 97.5% of the bootstrap, simulation error only
    sim_high: float
    grid: np.ndarray
    chance: np.ndarray     # estimated chance of a serious miss at each grid point
    stderr: np.ndarray
    paths: int
    target: float
    above_range: bool
    resolution: float = 0.0    # width of the last grid step around the answer
    boot_above: float = 0.0    # share of bootstrap resamples above the grid


def _late(scenario: Scenario, buffer: float, paths: int, threads: int, cfg_edit=None):
    s = replace(scenario, min_reserve_ratio=1.0 + buffer)
    cfg = s.to_core(paths=paths, threads=threads)
    if cfg_edit is not None:
        cfg_edit(cfg)
    a = core.run_paths_arrays(cfg)
    return a["peak_overdue"] / scenario.circulation


def tilt(scale: float, size_shift: float):
    """A proposal: every intensity times `scale`, log sizes shifted by `size_shift`."""
    def edit(cfg):
        a = cfg.arrivals
        cfg.arrivals = core.ArrivalParams(baseline_intensity=a.baseline_intensity * scale,
                                          excitation=a.excitation * scale, decay=a.decay)
        if size_shift:
            if cfg.size.empirical:
                raise ValueError("a size shift needs lognormal sizes")
            cfg.size = core.SizeDist(mu=cfg.size.mu + size_shift, sigma=cfg.size.sigma)
    return edit


def weights(scenario: Scenario, paths: int, edit) -> np.ndarray:
    target = scenario.to_core(paths=paths)
    proposal = scenario.to_core(paths=paths)
    edit(proposal)
    return np.exp(core.importance_log_weights(target, proposal))


def _estimate(late: np.ndarray, w: np.ndarray | None):
    hit = (late > SERIOUS).astype(float)
    if w is None:
        p = hit.mean(axis=0)
        se = np.sqrt(np.maximum(p * (1 - p), 0) / late.shape[0])
    else:
        x = hit * w[:, None]
        p = x.mean(axis=0)
        se = x.std(axis=0, ddof=1) / np.sqrt(late.shape[0])
    return p, se


def _crossing(grid, p, target) -> float:
    ok = np.nonzero(p <= target)[0]
    if len(ok) == 0:
        return float("nan")
    k = int(ok[0])
    if k == 0:
        return float(grid[0])
    # Linear between the last grid point above the target and the first at or below.
    g0, g1, p0, p1 = grid[k - 1], grid[k], p[k - 1], p[k]
    return float(g0 + (p0 - target) / (p0 - p1) * (g1 - g0)) if p0 != p1 else float(g1)


def find_buffer(scenario: Scenario, target: float = 0.01, paths: int = 20_000,
                threads: int = 4, bootstrap: int = 200, seed: int = 0,
                proposal=None) -> BufferResult:
    edit = proposal
    w = weights(scenario, paths, edit) if edit is not None else None
    grid = list(COARSE)
    cols = [_late(scenario, b, paths, threads, edit) for b in grid]
    late = np.column_stack(cols)
    p, _ = _estimate(late, w)
    above = bool(p[-1] > target)
    resolution = 0.0
    while not above and p[0] > target:
        order = np.argsort(grid)
        grid = [grid[i] for i in order]
        late = late[:, order]
        p, _ = _estimate(late, w)
        k = int(np.nonzero(p <= target)[0][0])
        resolution = grid[k] - grid[k - 1]
        if resolution <= RESOLUTION + 1e-12:
            break
        fine = np.linspace(grid[k - 1], grid[k], 9)[1:-1]
        late = np.column_stack([late] + [_late(scenario, b, paths, threads, edit) for b in fine])
        grid = grid + list(fine)
    order = np.argsort(grid)
    grid = np.array(grid)[order]
    late = late[:, order]
    p, se = _estimate(late, w)
    best = _crossing(grid, p, target)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(bootstrap):
        idx = rng.integers(0, paths, paths)
        pb, _ = _estimate(late[idx], None if w is None else w[idx])
        boots.append(_crossing(grid, pb, target))
    # A resample whose curve never reaches the target lies above the grid. It
    # counts as infinite, so the upper end is open rather than silently dropped.
    boots = np.where(np.isfinite(boots), boots, np.inf)
    boots.sort()
    def q(prob):
        pos = prob * (len(boots) - 1)
        a, b = int(np.floor(pos)), int(np.ceil(pos))
        if np.isinf(boots[b]):
            return float("inf")
        return float(boots[a] + (boots[b] - boots[a]) * (pos - a))
    lo, hi = (q(0.025), q(0.975)) if len(boots) else (float("nan"), float("nan"))
    return BufferResult(buffer=best, sim_low=lo, sim_high=hi, grid=grid, chance=p,
                        stderr=se, paths=paths, target=target, above_range=above,
                        resolution=float(resolution),
                        boot_above=float(np.mean(np.isinf(boots))) if len(boots) else 0.0)
