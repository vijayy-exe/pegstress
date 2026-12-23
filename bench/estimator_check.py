"""Does the clustering estimator recover what it should? Writes docs/estimator_check.md.

    python bench/estimator_check.py

Simulated data only, labelled as such. Each case has known parameters. The same code
that is fitted to USDC burns is fitted here, 20 times a case, and the profile
likelihood interval for the branching ratio is checked for coverage. Claims in the
output sit next to assertions.
"""

from __future__ import annotations

import json
import platform
import sys
import time
from pathlib import Path

import numpy as np

from pegstress import eventfit as E

ROOT = Path(__file__).resolve().parents[1]
REPS, HOURS, SEED = 20, 2016, 20261224
GRID = np.linspace(0.0, 0.95, 39)


def flat(rate):
    return E.Background(rate=np.full(HOURS, rate), week=np.ones(12), hour=np.ones(24),
                        dow=np.ones(7), start_dow=0)


def drifting():
    w, h, d = E._factors(HOURS, 0)
    W = np.geomspace(0.4, 2.5, 12)  # a sixfold rise over twelve weeks
    H = 1 + 0.6 * np.sin(2 * np.pi * (np.arange(24) - 8) / 24)
    D = np.array([1.2, 1.2, 1.2, 1.2, 1.2, 0.5, 0.5])
    D = D / D.mean()
    return E.with_week_levels(
        E.Background(rate=np.zeros(HOURS), week=W, hour=H, dow=D, start_dow=0), W)


CASES = [
    # name, true background, true n, beta an hour, batching hours, fit with flat background
    ("Poisson, constant rate", flat(2.0), 0.0, 1.0, 0.0, False),
    ("Hawkes n 0.3, constant", flat(2.0), 0.3, 1.0, 0.0, False),
    ("Hawkes n 0.6, constant", flat(2.0), 0.6, 1.0, 0.0, False),
    ("Poisson, drifting rate", drifting(), 0.0, 1.0, 0.0, False),
    ("Hawkes n 0.5, drifting", drifting(), 0.5, 1.0, 0.0, False),
    ("Hawkes n 0.5, drifting, batched hourly", drifting(), 0.5, 1.0, 1.0, False),
    ("Hawkes n 0.5, drifting, batched 6 hourly", drifting(), 0.5, 1.0, 6.0, False),
    ("Poisson, drifting, fitted as if flat", drifting(), 0.0, 1.0, 0.0, True),
]


def run_case(bg_true, n, beta, batch, as_flat, rng):
    mean_rate = bg_true.rate.mean()
    t = E.simulate(bg_true, (1 - n) * 2.0 / mean_rate, n, beta, rng, batch_hours=batch)
    if as_flat:
        bg = flat(len(t) / HOURS)
        fit = E.fit_hawkes(t, bg)
    else:
        bg, fit = E.fit_declustered(t, HOURS, 0)
    lo, hi = E.profile_interval(t, bg, fit, grid=GRID)
    return fit.n, lo, hi, fit.beta, len(t)


def main() -> None:
    rng = np.random.default_rng(SEED)
    started = time.time()
    rows = []
    for name, bg, n, beta, batch, as_flat in CASES:
        res = np.array([run_case(bg, n, beta, batch, as_flat, rng) for _ in range(REPS)])
        cover = float(np.mean((res[:, 1] <= n + 1e-9) & (res[:, 2] >= n - 1e-9)))
        excl0 = float(np.mean(res[:, 1] > 1e-6))
        rows.append(dict(case=name, true_n=n, mean_n=float(res[:, 0].mean()),
                         sd_n=float(res[:, 0].std(ddof=1)), bias=float(res[:, 0].mean() - n),
                         coverage=cover, excludes_zero=excl0,
                         median_beta=float(np.median(res[:, 3])),
                         events=float(res[:, 4].mean())))
        print(rows[-1], flush=True)
    by = {r["case"]: r for r in rows}

    # Claims, each asserted on the numbers it describes.
    claims = []
    r = by["Poisson, constant rate"]
    assert r["excludes_zero"] <= 0.15
    claims.append(f"With no clustering and a constant rate, the interval wrongly excluded zero "
                  f"in {r['excludes_zero']:.0%} of runs.")
    r = by["Poisson, drifting rate"]
    assert r["excludes_zero"] <= 0.2 and abs(r["bias"]) < 0.05
    claims.append(f"With no clustering and a rate that drifts sixfold, a daily cycle and quiet "
                  f"weekends, modelling the background first kept the fitted branching ratio "
                  f"near zero (mean {r['mean_n']:.3f}); zero was excluded in "
                  f"{r['excludes_zero']:.0%} of runs.")
    r = by["Poisson, drifting, fitted as if flat"]
    assert r["mean_n"] > 0.2 and r["excludes_zero"] >= 0.8
    claims.append(f"Fitting the same drifting data with a flat background, the version 1 "
                  f"mistake, gave a mean branching ratio of {r['mean_n']:.2f} where the truth "
                  f"is zero, and excluded zero in {r['excludes_zero']:.0%} of runs.")
    for k in ("Hawkes n 0.3, constant", "Hawkes n 0.6, constant", "Hawkes n 0.5, drifting"):
        r = by[k]
        assert abs(r["bias"]) < 0.1, k
    worst = min((by[k] for k in ("Hawkes n 0.3, constant", "Hawkes n 0.6, constant",
                                 "Hawkes n 0.5, drifting")), key=lambda r: r["coverage"])
    claims.append(f"With real clustering the bias was under 0.1 in every case; the lowest "
                  f"coverage of the 95% interval was {worst['coverage']:.0%}, in "
                  f"'{worst['case']}'.")
    r1, r6 = by["Hawkes n 0.5, drifting, batched hourly"], by["Hawkes n 0.5, drifting, batched 6 hourly"]
    claims.append(f"Batching hurts. Recording events only at the end of each hour gave a mean "
                  f"of {r1['mean_n']:.2f} against a truth of 0.5, and every six hours "
                  f"{r6['mean_n']:.2f}. A batch is many requests at one instant, and events at "
                  f"one instant do not excite each other in this likelihood, so batching hides "
                  f"clustering shorter than the batch.")
    assert r6["mean_n"] < 0.5

    lines = [
        "# Does the clustering estimator work?",
        "",
        f"Generated by `bench/estimator_check.py` on {time.strftime('%Y-%m-%d')}. "
        "Simulated data only, with known parameters. "
        f"{REPS} simulations a case, {HOURS} hours each (twelve weeks), about two events an "
        "hour, decay of one an hour where there is clustering. Seed "
        f"{SEED}. The interval is the 95% profile likelihood interval.",
        "",
        "| case | true n | mean fitted n | sd | coverage | excludes zero |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(f"| {r['case']} | {r['true_n']:.1f} | {r['mean_n']:.3f} | {r['sd_n']:.3f} "
                     f"| {r['coverage']:.0%} | {r['excludes_zero']:.0%} |")
    lines += ["", "## What this shows", ""] + [f"- {c}" for c in claims]
    lines += ["", "## Where it fails", "",
              "- Drift fitted as clustering, if the background is not modelled. That is the "
              "error version 1 made on daily supply data.",
              "- Batching. Clustering shorter than the batching interval cannot be seen, so "
              "the real data is also refitted after merging close burns.",
              "- Twenty runs a case gives coverage to about ten points either way, which "
              "is coarse.",
              "",
              f"Ran in {time.time() - started:.0f} seconds on {platform.machine()}, "
              f"{platform.system()}, Python {sys.version.split()[0]}."]
    (ROOT / "docs" / "estimator_check.md").write_text("\n".join(lines) + "\n")
    (ROOT / "docs" / "estimator_check.json").write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
