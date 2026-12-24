"""Does the clustering estimator recover what it should? Writes docs/estimator_check.md.

    python bench/estimator_check.py
    python bench/estimator_check.py --write-only   # rebuild the text from the saved json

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


def march_shape():
    """The hourly background fitted to USDC burns in March 2023, merged within 60
    minutes, as a shape with mean one. Only its shape is used; events are simulated."""
    sys.path.insert(0, str(ROOT / "bench"))
    import usdc_calibration as U
    t, amt, burner, _ = U.read_burns()
    keep = burner != U.CCTP_TOKEN_MINTER
    tt, _, nh, dow = U.period_events(t[keep], amt[keep], "stress", merge=1.0)
    bg, fit = E.fit_declustered(tt, nh, dow)
    return bg.rate / bg.rate.mean(), nh, dow, len(tt), fit.n, fit.beta


# The regime of the real fit: about 104 events in a month, decay near 0.1 an hour.
REAL = [
    # name, true n, beta an hour, raw events, merge hours, fit with the true background
    ("Poisson, real size", 0.0, 0.1, 104, None, False),
    ("Hawkes n 0.5, real size", 0.5, 0.1, 104, None, False),
    ("Hawkes n 0.5, real size, true background known", 0.5, 0.1, 104, None, True),
    ("Hawkes n 0.5, real size, merged within 60 minutes", 0.5, 0.1, 300, 1.0, False),
]


def run_real(shape, nh, dow, n, beta, raw, merge, known, rng):
    bg_true = E.Background(rate=shape.copy(), week=np.ones(int(np.ceil(nh / 168))),
                           hour=np.ones(24), dow=np.ones(7), start_dow=dow)
    t = E.simulate(bg_true, (1 - n) * raw / nh, n, beta, rng)
    if merge:
        t, _ = E.merge_close(t, np.ones(len(t)), merge)
    if known:
        bg = E.Background(rate=shape * (1 - n) * raw / nh,
                          week=bg_true.week, hour=bg_true.hour, dow=bg_true.dow, start_dow=dow)
        fit = E.fit_hawkes(t, bg)
    else:
        bg, fit = E.fit_declustered(t, nh, dow)
    lo, hi = E.profile_interval(t, bg, fit, grid=GRID)
    return fit.n, lo, hi, fit.beta, len(t)


def main() -> None:
    rng = np.random.default_rng(SEED)
    started = time.time()
    rows = []
    saved = ROOT / "docs" / "estimator_check.json"
    if "--write-only" in sys.argv:
        rows = json.loads(saved.read_text())
        seconds = rows.pop()["seconds"] if "seconds" in rows[-1] else float("nan")
        shape, nh, dow, n_events, n_fit, beta_fit = march_shape()
        write(rows, n_events, n_fit, seconds)
        return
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
    shape, nh, dow, n_events, n_fit, beta_fit = march_shape()
    for name, n, beta, raw, merge, known in REAL:
        res = np.array([run_real(shape, nh, dow, n, beta, raw, merge, known, rng)
                        for _ in range(REPS)])
        rows.append(dict(case=name, true_n=n, mean_n=float(res[:, 0].mean()),
                         sd_n=float(res[:, 0].std(ddof=1)), bias=float(res[:, 0].mean() - n),
                         coverage=float(np.mean((res[:, 1] <= n + 1e-9) & (res[:, 2] >= n - 1e-9))),
                         excludes_zero=float(np.mean(res[:, 1] > 1e-6)),
                         at_grid_top=float(np.mean(res[:, 2] >= GRID[-1] - 1e-9)),
                         median_beta=float(np.median(res[:, 3])),
                         events=float(res[:, 4].mean())))
        print(rows[-1], flush=True)
    write(rows, n_events, n_fit, time.time() - started)


def write(rows, n_events, n_fit, seconds):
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
    claims.append(f"With about 4,000 events, real clustering and no batching the bias was "
                  f"under 0.1 in every case; the lowest "
                  f"coverage of the 95% interval was {worst['coverage']:.0%}, in "
                  f"'{worst['case']}'.")
    r1, r6 = by["Hawkes n 0.5, drifting, batched hourly"], by["Hawkes n 0.5, drifting, batched 6 hourly"]
    claims.append(f"Batching hurts. Recording events only at the end of each hour gave a mean "
                  f"of {r1['mean_n']:.2f} against a truth of 0.5, and every six hours "
                  f"{r6['mean_n']:.2f}. A batch is many requests at one instant, and events at "
                  f"one instant do not excite each other in this likelihood, so batching hides "
                  f"clustering shorter than the batch.")
    assert r6["mean_n"] < 0.5
    r0, r5 = by["Poisson, real size"], by["Hawkes n 0.5, real size"]
    rk, rm = (by["Hawkes n 0.5, real size, true background known"],
              by["Hawkes n 0.5, real size, merged within 60 minutes"])
    assert abs(n_fit - 0.15) < 0.01 and n_events == 104
    weak = r5["mean_n"] < 0.35
    claims.append(
        f"At the size of the real fit it {'fails' if weak else 'holds'}. With about "
        f"{r5['events']:.0f} events in a month, the background shape fitted to March 2023 and "
        f"a decay of 0.1 an hour, a true branching ratio of 0.5 was read as {r5['mean_n']:.2f} "
        f"on average (sd {r5['sd_n']:.2f}); the interval held the truth in "
        f"{r5['coverage']:.0%} of runs and excluded zero in {r5['excludes_zero']:.0%}. "
        f"Given the true background the same data gave {rk['mean_n']:.2f}, so the flexible "
        f"background "
        + ("absorbs much of the clustering. " if rk["mean_n"] - r5["mean_n"] > 0.1 else
           "is not the main cause. ")
        + f"With no clustering the mean was {r0['mean_n']:.3f}, and the upper end of the "
        f"interval sat at the top of the grid, {GRID[-1]:.2f}, in {r0['at_grid_top']:.0%} of "
        f"runs.")
    assert abs(n_fit - r5["mean_n"]) < r5["sd_n"] and n_fit > r0["mean_n"]
    claims.append(
        f"So the real March 2023 fit, n = {n_fit:.2f}, lies well inside what this estimator "
        f"reports when the truth is 0.5 (mean {r5['mean_n']:.2f}, sd {r5['sd_n']:.2f}), and its "
        f"interval also includes zero. It does not show that clustering is weak; at this "
        f"sample size clustering is not identified. In the merged case, 300 raw events merged "
        f"within 60 minutes left about {rm['events']:.0f}, more than the real 104, and gave a mean of {rm['mean_n']:.2f} with sd "
        f"{rm['sd_n']:.2f}, which says the same.")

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
    lines += ["", "The last four rows use the hourly background shape fitted to USDC burns in "
              "March 2023 (744 hours), events simulated on it, and the real fit's decay "
              "of about 0.1 an hour. The upper end of every interval is cut at "
              f"{GRID[-1]:.2f}, the top of the grid, so an interval ending there means "
              f"{GRID[-1]:.2f} or more."]
    lines += ["", "## What this shows", ""] + [f"- {c}" for c in claims]
    lines += ["", "## Where it fails", "",
              "- Drift fitted as clustering, if the background is not modelled. That is the "
              "error version 1 made on daily supply data.",
              "- Batching. Clustering shorter than the batching interval cannot be seen, so "
              "the real data is also refitted after merging close burns.",
              "- Small samples. At the size of the real fit, about a hundred events a month, "
              "the flexible background soaks up clustering and the estimate is pulled "
              "towards zero.",
              "- The profile interval holds the background fixed at its declustered fit, "
              "so it is conditional on that background and narrower than it should be.",
              "- Twenty runs a case gives coverage to about ten points either way, which "
              "is coarse.",
              "",
              f"Ran in {seconds:.0f} seconds on {platform.machine()}, "
              f"{platform.system()}, Python {sys.version.split()[0]}."]
    (ROOT / "docs" / "estimator_check.md").write_text("\n".join(lines) + "\n")
    (ROOT / "docs" / "estimator_check.json").write_text(
        json.dumps(rows + [dict(seconds=seconds)], indent=1) + "\n")


if __name__ == "__main__":
    main()
