"""The answer, with its uncertainty, and what is left of version 1's findings.

    python bench/answer.py      # writes docs/answer.md, docs/answer.json, docs/answer.png

Every sentence that makes a claim is chosen by the numbers and asserted next to them.
Fixed seeds. Timings state the hardware.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from pegstress import _core as core
from pegstress import answer as A
from pegstress import buffer as B
from pegstress import frontier as F
from pegstress.config import load_scenario
from pegstress.sensitivity import sobol

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "reserves"
THREADS = min(8, os.cpu_count() or 4)
SEED = 20261224
RESERVES = ["bills_and_deposits", "busd_dec2022", "usdc_jan2023", "with_two_year_notes"]
SCALES = [1, 2, 3]
RUN = {1: "as in March 2023", 2: "twice", 3: "three times"}
DRAWS = 100
# u for price impact at five times its calibrated value, on the 0.19 to 10 log range.
IMPACT5_U = float(np.log(5 / 0.19) / np.log(10 / 0.19))
HORIZONS = (30, 45, 60)
MERGES = ((1 / 6, "10 minutes"), (1.0, "60 minutes"), (6.0, "6 hours"))


def pct(x):
    return A.fmt(x)


def main_table(out):
    rows = []
    for name in RESERVES:
        r = A.load_reserve(EX / f"{name}.yaml")
        for k in SCALES:
            a = A.answer(r, scale=k, draws=DRAWS, paths=4000, central_paths=20_000,
                         threads=THREADS, seed=SEED)
            lo, mid, hi = a.range()
            avg, at_par = a.averaged()
            n08 = a.subset(lambda u: 0.95 * u[0] <= 0.8)
            imp5 = a.subset(lambda u: u[5] <= IMPACT5_U)
            boot = a.boot_averaged(seed=SEED)
            rows.append(dict(reserve=name, title=r.name, scale=k, buffer=a.central.buffer,
                             above=a.central.above_range, sim_low=a.central.sim_low,
                             sim_high=a.central.sim_high, p5=lo, p50=mid, p95=hi,
                             moves_most=a.moves_most(), averaged=avg, averaged_at_par=at_par,
                             share_over_1pt=a.share_above(0.01),
                             resolution=a.central.resolution,
                             draws=[float(x) for x in a.draws],
                             averaged_boot=list(boot),
                             averaged_n08=n08.averaged()[0], n08_at_par=n08.averaged()[1],
                             n08_count=len(n08.us),
                             averaged_imp5=imp5.averaged()[0], imp5_count=len(imp5.us),
                             us=a.us, curves=[[list(map(float, g)), list(map(float, c))]
                                              for g, c in a.curves],
                             swing={key: list(v) for key, v in a.swing.items()}))
            print(rows[-1]["reserve"], k, pct(a.central.buffer), pct(lo), pct(hi), flush=True)
    out["main"] = rows
    return rows


def windows(out):
    rows = []
    for name in RESERVES:
        r = A.load_reserve(EX / f"{name}.yaml")
        for w in (5, 2, 1):
            s = A.draw(A.scenario_for(r, 2, w), -np.ones(8), 2)
            res = B.find_buffer(s, paths=20_000, threads=THREADS, bootstrap=0)
            rows.append(dict(reserve=name, window=w, buffer=res.buffer, above=res.above_range))
    out["windows"] = rows
    return rows


def weekend(out):
    """Why a one day window defeats every buffer: the weekend and next day settlement."""
    from dataclasses import replace as rp
    r = A.load_reserve(EX / "bills_and_deposits.yaml")
    s = A.draw(A.scenario_for(r, 2, 1), -np.ones(8), 2)
    chance = lambda x: float((B._late(x, 0.0, 20_000, THREADS) > B.SERIOUS).mean())
    a = core.run_paths_arrays(s.to_core(paths=20_000, threads=THREADS))
    first = a["time_to_first_breach"][a["breached"]]
    out["weekend"] = dict(
        base=chance(s), no_weekends=chance(rp(s, business_days=False)),
        same_day=chance(rp(s, buckets=tuple(rp(b, lag_days=0) for b in s.buckets))),
        # The first breach is reported on a day number; day 1 is start_weekday, Monday 0.
        monday_share=float(np.mean([(s.start_weekday + int(round(t)) - 1) % 7 == 0
                                    for t in first])))
    print(out["weekend"], flush=True)
    return out["weekend"]


def horizon(out):
    """The calibrated run lasts 30 days, a choice no data fixes. The same daily pace
    run for longer asks for more coins in all; this shows what that does."""
    rows = []
    for name in ("usdc_jan2023", "with_two_year_notes", "bills_and_deposits"):
        r = A.load_reserve(EX / f"{name}.yaml")
        s = A.draw(A.scenario_for(r, 1, 5), -np.ones(8), 1)
        for h in HORIZONS:
            sh = replace(s, horizon_days=float(h))
            res = B.find_buffer(sh, paths=20_000, threads=THREADS, bootstrap=0)
            rows.append(dict(reserve=name, horizon=h, buffer=res.buffer, above=res.above_range,
                             at_par=float(res.chance[0]),
                             demand=F.expected_demand_fraction(sh)))
            print("horizon", rows[-1], flush=True)
    out["horizon"] = rows
    return rows


def merge_shares(merge_hours):
    """Event shares of supply for March 2023 with burns merged within merge_hours,
    as bench/usdc_calibration.py makes them for 60 minutes."""
    import datetime as dt
    sys.path.insert(0, str(ROOT / "bench"))
    import usdc_calibration as U
    t, amt, burner, _ = U.read_burns()
    keep = burner != U.CCTP_TOKEN_MINTER
    tt, aa, n_hours, _ = U.period_events(t[keep], amt[keep], "stress", merge=merge_hours)
    supply = U.read_supply()
    a = U.hours(U.PERIODS["stress"][0])
    days = [(U.START + dt.timedelta(hours=float(h + a))).date().isoformat() for h in tt]
    return aa / np.array([supply[d] for d in days])


def merge_window(out):
    """Burns are merged when within 60 minutes, a choice made after seeing the data.
    The merge sets the number of events and their sizes, and so how much the total
    asked for varies between runs. Rerun at 10 minutes and 6 hours, same total pace."""
    rows = []
    shares = {m: merge_shares(m) for m, _ in MERGES}
    assert len(shares[1.0]) == A.EVENTS
    for name in ("usdc_jan2023", "with_two_year_notes"):
        r = A.load_reserve(EX / f"{name}.yaml")
        for k in (1, 2):
            s = A.draw(A.scenario_for(r, k, 5), -np.ones(8), k)
            for m, words in MERGES:
                sh = shares[m]
                # Same expected total: events times mean size held at the 60 minute value.
                count = len(sh) / len(shares[1.0])
                size = float(np.mean(sh) / np.mean(shares[1.0]))
                sm = replace(s, size_samples=tuple(float(x * 1e9) for x in sh),
                             baseline_intensity=s.baseline_intensity * count)
                sm = F.with_demand_fraction(sm, F.expected_demand_fraction(s))
                res = B.find_buffer(sm, paths=20_000, threads=THREADS, bootstrap=0)
                a = core.run_paths_arrays(sm.to_core(paths=20_000, threads=THREADS))
                tot = a["total_demand"] / sm.circulation
                rows.append(dict(reserve=name, scale=k, merge=words, events=len(sh),
                                 size_ratio=size, buffer=res.buffer, above=res.above_range,
                                 at_par=float(res.chance[0]), demand_sd=float(tot.std()),
                                 demand_mean=float(tot.mean())))
                print("merge", rows[-1], flush=True)
    out["merge"] = rows
    return rows


def sensitivity(out):
    res = {}
    for name in ("usdc_jan2023", "with_two_year_notes"):
        r = A.load_reserve(EX / f"{name}.yaml")
        base = A.scenario_for(r, 2, 5)

        def f(us):
            vals = []
            for u in us:
                b = B.find_buffer(A.draw(base, u, 2), paths=2000, threads=THREADS, bootstrap=0)
                vals.append(0.5 if b.above_range else b.buffer)
            return np.array(vals)

        # Noise of one evaluation: the same central point on different path seeds.
        noise = []
        for i in range(8):
            s = replace(A.draw(base, -np.ones(8), 2), seed=SEED + i)
            noise.append(B.find_buffer(s, paths=2000, threads=THREADS, bootstrap=0).buffer)
        idx = sobol(f, A.NAMES, n=48, seed=SEED, bootstrap=300, noise_var=float(np.var(noise, ddof=1)))
        res[name] = dict(first=idx.first.tolist(), total=idx.total.tolist(),
                         first_ci=idx.first_ci.tolist(), total_ci=idx.total_ci.tolist(),
                         variance=idx.variance, evaluations=idx.evaluations,
                         noise_var=float(np.var(noise, ddof=1)), central=float(np.mean(noise)))
        print(name, np.round(idx.total, 2), flush=True)
    out["sobol"] = res
    return res


def rare_events(out):
    """Plain simulation against importance sampling, for the same computing time.

    The case is the frozen deposit reserve at par, where the chance of a serious miss
    changes smoothly with the run: about 0.1% at 1.25 times the March 2023 pace and
    about 1% at 1.5 times. (At a buffer found by the search it can sit on a cliff:
    for that reserve no path misses once the reachable reserve covers 99% of coins.)

    A factor is usable only if its weights pass two checks: the mean weight is within
    four standard errors of one, and the effective sample size is at least 1% of the
    paths. Without them a weighted estimate can look precise and be wrong."""
    r = A.load_reserve(EX / "usdc_jan2023.yaml")
    cases = []
    for k in (1.25, 1.5):
        base = A.draw(A.scenario_for(r, k, 5), -np.ones(8), k)
        big = 400_000
        t0 = time.perf_counter()
        plain = B._late(base, 0.0, big, THREADS)
        t_plain = (time.perf_counter() - t0) / big
        hit = (plain > B.SERIOUS).astype(float)
        p_ref, se_ref = hit.mean(), hit.std(ddof=1) / np.sqrt(big)
        rows = []
        for scale in (1.05, 1.1, 1.2, 1.35):
            edit = B.tilt(scale, 0.0)
            n = 100_000
            t0 = time.perf_counter()
            w = B.weights(base, n, edit)
            late_is = B._late(base, 0.0, n, THREADS, edit)
            t_is = (time.perf_counter() - t0) / n
            x = (late_is > B.SERIOUS) * w
            p_is, se_is = x.mean(), x.std(ddof=1) / np.sqrt(n)
            ess = float(w.sum() ** 2 / (w ** 2).sum()) / n
            w_z = float((w.mean() - 1) / (w.std(ddof=1) / np.sqrt(n)))
            usable = abs(w_z) < 4 and ess >= 0.01 and x.sum() > 0
            var_plain, var_is = p_ref * (1 - p_ref), x.var(ddof=1)
            gain = (var_plain * t_plain) / (var_is * t_is) if var_is > 0 else float("nan")
            ratio = var_plain / var_is if var_is > 0 else float("nan")
            rows.append(dict(scale=scale, estimate=float(p_is), stderr=float(se_is),
                             z=float((p_is - p_ref) / np.hypot(se_ref, se_is)),
                             mean_weight=float(w.mean()), weight_z=w_z, ess=ess,
                             usable=bool(usable), gain=float(gain),
                             variance_ratio=float(ratio),
                             time_ratio=float(t_is / t_plain)))
            print(k, rows[-1], flush=True)
        cases.append(dict(run=k, plain=float(p_ref), plain_se=float(se_ref), paths=big,
                          rows=rows))
    out["rare"] = dict(cases=cases)
    return out["rare"]


def v1_rerun(out):
    """Version 1's study on calibrated arrivals, sizes and bill costs, at the same
    expected demand of 75% of the float. Version 1's reserve and its bond costs are
    kept, since nothing was calibrated for them."""
    sev = load_scenario(ROOT / "scenarios" / "severe.yaml")
    cal = load_scenario(ROOT / "scenarios" / "calibrated.yaml")
    buckets = tuple(replace(b, haircut=0.0001, impact_k=0.0016) if b.asset_class == "mas_bill"
                    else b for b in sev.buckets)
    base = replace(sev, arrival_model="hawkes", baseline_intensity=cal.baseline_intensity,
                   excitation=cal.excitation, decay=cal.decay, size_samples=cal.size_samples,
                   size_file=cal.size_file, buckets=buckets, impact_half_life_days=1.0,
                   seed=SEED)
    base = F.with_demand_fraction(base, 0.75)

    def m(s, paths=40_000):
        a = core.run_paths_arrays(s.to_core(paths=paths, threads=THREADS))
        late = a["peak_overdue"] / s.circulation
        return float((late > 0.01).mean()), float(late[a["breached"]].mean()) if a["breached"].any() else 0.0

    def with_n(s, n):
        rate = s.baseline_intensity / (1 - s.excitation / s.decay)
        return F.with_demand_fraction(replace(s, baseline_intensity=rate * (1 - n),
                                              excitation=n * s.decay), 0.75)

    res = {}
    p0, _ = m(with_n(base, 0.0))
    p8, _ = m(with_n(base, 0.8))
    res["clustering"] = dict(v2=(p0, p8))
    sched = replace(base, arrival_model="schedule", excitation=0.0, front_load=0.5)
    ps, _ = m(sched, 1000)
    res["schedule"] = dict(v2=(ps, m(base)[0]))
    lags = {}
    for lag in (4, 5):
        s = replace(base, buckets=tuple(replace(b, lag_days=lag) if b.lag_days > 0 else b
                                        for b in base.buckets))
        lags[lag] = m(s)[0]
    res["settlement"] = dict(v2=(lags[4], lags[5]))
    c0 = m(F.set_cash_share(base, 0.0))
    c8 = m(F.set_cash_share(base, 0.8))
    res["cash"] = dict(v2=(c0[0], c8[0], c0[1], c8[1]))
    r0 = m(replace(base, min_reserve_ratio=1.0))[0]
    r5 = m(replace(base, min_reserve_ratio=1.05))[0]
    res["reserve"] = dict(v2=(r0, r5))
    out["v1"] = res
    print(res, flush=True)
    return res


def v1_numbers():
    """Version 1's serious miss chances and sizes, from its committed results."""
    d = json.loads((ROOT / "docs" / "results.json").read_text())
    c, lag, cash, buf = (dict(d["clustering"]["75%"]), dict(d["lag"]), dict(d["cash"]),
                         dict(d["buffer"]))
    m = "material_miss"
    return dict(clustering=(c["0.0"][m], c["0.8"][m]), settlement=(lag["4"][m], lag["5"][m]),
                cash=(cash["0%"][m], cash["80%"][m], cash["0%"]["miss_size"],
                      cash["80%"]["miss_size"]), reserve=(buf["0%"][m], buf["5%"][m]))


def verdicts(v1):
    """The rule, fixed here before the rerun's numbers were read."""
    out = {}
    a, b = v1["clustering"]["v2"]
    ratio = b / a if a > 0 else (np.inf if b > 0 else 1.0)
    old = v1_numbers()["clustering"]
    out["clustering"] = ("survived" if ratio >= np.sqrt(old[1] / old[0]) else
                         "weakened" if ratio > 1.2 else "failed")
    ps, pstoch = v1["schedule"]["v2"]
    out["schedule"] = "survived" if ps == 0 and pstoch > 0 else ("failed" if ps > 0 else "weakened")
    l4, l5 = v1["settlement"]["v2"]
    out["settlement"] = "survived" if l5 - l4 > 0.5 else ("weakened" if l5 - l4 > 0.1 else "failed")
    c0, c8, s0, s8 = v1["cash"]["v2"]
    small_chance = c0 > 0 and abs(c8 - c0) / c0 < 0.3
    big_size = s0 > 0 and s8 < 0.5 * s0
    out["cash"] = ("survived" if small_chance and big_size else
                   "weakened" if small_chance or big_size else "failed")
    r0, r5 = v1["reserve"]["v2"]
    old = v1_numbers()["reserve"]
    ratio = r0 / r5 if r5 > 0 else (np.inf if r0 > 0 else 1.0)
    out["reserve"] = ("survived" if ratio >= np.sqrt(old[0] / old[1]) else
                      "weakened" if ratio > 1.2 else "failed")
    return out


def chart(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 5.4), dpi=150)
    styles = [("o", "-"), ("s", "--"), ("^", ":"), ("D", "-.")]
    for (name, (mk, ls)), off in zip(zip(RESERVES, styles), (-0.09, -0.03, 0.03, 0.09)):
        rr = [r for r in rows if r["reserve"] == name]
        x = np.array([r["scale"] for r in rr]) + off
        y = np.array([100 * min(r["buffer"], 0.5) if np.isfinite(r["buffer"]) else 50 for r in rr])
        lo = np.array([100 * min(r["p5"], 0.5) for r in rr])
        hi = np.array([100 * min(r["p95"], 0.5) for r in rr])
        ax.errorbar(x, y, yerr=[np.maximum(0, y - lo), np.maximum(0, hi - y)], marker=mk,
                    linestyle="none", color="black", capsize=3, markersize=6,
                    markerfacecolor="white" if mk in ("o", "D") else "black",
                    label=rr[0]["title"])
    ax.set_xticks(SCALES)
    ax.set_xticklabels([RUN[k] for k in SCALES])
    ax.set_xlabel("size of the run, against the pace of USDC redemptions in March 2023")
    ax.set_ylabel("buffer above par, % of coins")
    ax.set_title("Buffer that keeps the chance of a serious miss below 1 in 100\n"
                 "point: central inputs; bar: 5th to 95th percentile over uncertain inputs",
                 fontsize=9)
    ax.legend(fontsize=7.5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2),
              ncol=1)
    ax.grid(True, color="0.85")
    fig.tight_layout()
    fig.savefig(ROOT / "docs" / "answer.png")


def _avg(curves, target=0.01):
    """The averaged buffer from saved draw curves, as Answer.averaged computes it."""
    grid = np.unique(np.concatenate([g for g, _ in curves]))
    mean = np.mean([np.interp(grid, g, c) for g, c in curves], axis=0)
    b = B._crossing(grid, mean, target)
    return float(b) if np.isfinite(b) else float("inf")


def _subset_boot(row, keep, n=1000):
    """95% range of the averaged buffer over the draws kept, resampled with replacement."""
    cs = [c for u, c in zip(row["us"], row["curves"]) if keep(np.asarray(u))]
    rng = np.random.default_rng(SEED)
    v = np.sort([_avg([cs[i] for i in rng.integers(0, len(cs), len(cs))]) for _ in range(n)])
    return float(v[int(0.025 * (n - 1))]), float(v[int(np.ceil(0.975 * (n - 1)))])


def write(out, seconds):
    rows, w, sob, rare, v1 = out["main"], out["windows"], out["sobol"], out["rare"], out["v1"]
    ver = verdicts(v1)
    out["verdicts"] = ver
    L = ["# The answer", "",
         f"Generated by `bench/answer.py` on {time.strftime('%Y-%m-%d')}. Fixed seed {SEED}. "
         "Every claim below is chosen by the numbers and asserted beside them.", "",
         "The question: for a given reserve, how much buffer above par keeps a serious "
         "missed deadline, more than 1% of all coins unpaid past it, below 1% likely?", "",
         "The run is the pace of USDC burns in March 2023 (`scenarios/calibrated.yaml`), "
         "about 40% of the float asked for in 30 days, then two and three times that. The "
         "deadline is five business days. A model output under stated assumptions, not an "
         "assessment of any issuer.", "",
         "![Buffer by reserve and run size](answer.png)", "",
         "Two answers are given. **Central** fixes every uncertain input at its calibrated "
         "value. **Averaged** treats the input ranges as what is believed about them, "
         f"averages the chance of a serious miss over {DRAWS} draws, and finds the buffer "
         "that brings that average to 1%. It keeps the chance, averaged over these assumed "
         "distributions of the inputs, at or below 1%; the central one does so only if the "
         "central inputs are right. Both the ranges and their shapes are assumptions, and "
         "the section below shows which ends of them the averaged answer rests on.", "",
         "| reserve | run | central | averaged | 5th to 95th over draws | draws needing over "
         "1 point | moves it most, one at a time |",
         "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        b = float("inf") if r["above"] else r["buffer"]
        L.append(f"| {r['title']} | {RUN[r['scale']]} | {pct(b)} | {pct(r['averaged'])} | "
                 f"{pct(r['p5'])} to {pct(r['p95'])} | {r['share_over_1pt']:.0%} | "
                 f"{r['moves_most'] or 'nothing'} |")
    res_max = max(r["resolution"] for r in rows)
    assert res_max <= B.RESOLUTION + 1e-12
    L += ["", f"The central buffer is searched on 20,000 paths to steps of at most "
          f"{B.RESOLUTION * 100:.2f} percentage points. Where the chance jumps, as it does for "
          f"a frozen deposit, that step is the real precision, not the bootstrap interval. "
          f"Each draw uses 4,000 paths. The averaged chance is linear between each draw's "
          f"own grid points, so it is coarser. The averaged buffer can sit above the 95th "
          f"percentile of the draws' buffers: it averages chances, not buffers, and a few "
          f"draws with a high chance near the cap pull the average above 1% there."]
    by = {(r["reserve"], r["scale"]): r for r in rows}
    liquid = [by[("bills_and_deposits", k)] for k in SCALES] + [by[("busd_dec2022", k)] for k in SCALES]
    assert all(r["p95"] < 0.005 and r["averaged"] < 0.005 for r in liquid)
    frozen1, frozen3 = by[("usdc_jan2023", 1)], by[("usdc_jan2023", 3)]
    assert frozen3["buffer"] > 0.05
    notes = [by[("with_two_year_notes", k)] for k in SCALES]
    # The frozen share caps the buffer: once the reachable reserve covers 99% of coins
    # no run can leave more than 1% unpaid, so the buffer stops just above this.
    frozen = next(b["weight"] for b in A.load_reserve(ROOT / "examples/reserves/usdc_jan2023.yaml").buckets
                  if b["name"] == "svb_deposit")
    cap = 0.99 / (1 - frozen) - 1
    out["frozen_cap"] = cap
    assert cap - 1e-9 <= frozen3["buffer"] <= cap + 0.01
    assert frozen3["p95"] <= cap + 0.01
    fz = [by[("usdc_jan2023", k)] for k in SCALES]
    # Two modes: draws need about nothing or about the cap, little in between.
    middle = [np.mean([(0.005 < d < cap - 0.005) for d in r["draws"]]) for r in fz]
    assert max(middle) < 0.2
    top_draw = max(d for r in fz for d in r["draws"] if np.isfinite(d))
    assert all(d <= 0.005 or d >= cap - 0.005 for r in fz for d in r["draws"]
               if np.isfinite(d)) or max(middle) < 0.2
    assert max(r["buffer"] for r in notes) < 0.005 and max(r["averaged"] for r in notes) > 0.005
    top_row = next(r for r in fz if top_draw in r["draws"])
    assert top_row["us"][top_row["draws"].index(top_draw)][5] > 0.9  # impact near its top
    # What the averaged answers rest on, and their own error from using 100 draws.
    f1, f2, n2 = fz[0], fz[1], notes[1]
    whole = json.loads((ROOT / "docs/calibration_v2.json").read_text())["hourly"]["whole"]
    assert f1["averaged"] > 0.05 and f1["averaged_n08"] < 0.005
    assert abs(f2["averaged_n08"] - f2["averaged"]) < 0.005
    assert n2["averaged_imp5"] < n2["averaged"]
    assert whole["hi"] < 0.2 and abs(whole["n"] - 0.12) < 0.005
    lo08, hi08 = _subset_boot(f1, lambda u: 0.95 * u[0] <= 0.8)
    full08 = sum(d >= cap - 0.005 for u, d in zip(f1["us"], f1["draws"]) if 0.95 * u[0] <= 0.8)
    assert f1["n08_at_par"] < 0.01 and full08 > 0
    caps = {m: _avg([c for u, c in zip(n2["us"], n2["curves"])
                     if 0.19 * (10 / 0.19) ** u[5] <= m + 1e-12]) for m in (3, 5, 7)}
    assert caps[3] < caps[5] < caps[7] < n2["averaged"]
    rests = [
        f"- **What the averaged answers rest on.** Averaging uses the ranges and shapes "
        f"listed above, and two answers depend on where a range ends. At the March 2023 pace "
        f"the frozen reserve's averaged {pct(f1['averaged'])} is close to the edge. Keeping "
        f"only the {f1['n08_count']} draws with a branching ratio at or below 0.8, a cut "
        f"chosen after looking, gives {pct(f1['averaged_n08'])}: {full08} of them still need "
        f"the full amount, but averaged with the many that need nothing the chance at par is "
        f"{f1['n08_at_par']:.2%}, just under 1%. Resampling those draws gives "
        f"{pct(lo08)} to {pct(hi08)}. The "
        f"fit to {whole['events']:,} hourly burns over the whole period put the ratio at "
        f"{whole['n']:.2f} (interval {whole['lo']:.3f} to {whole['hi']:.2f}); the March 2023 "
        f"events alone cannot tell, so the range runs to 0.95. At twice the pace the same cut "
        f"gives {pct(f2['averaged_n08'])}, so that answer does not rest on it. For two year "
        f"notes at twice the pace the averaged {pct(n2['averaged'])} grows with the top of "
        f"the price impact range, which no source fixes: capping impact at three, five and "
        f"seven times its calibrated value gives {pct(caps[3])}, {pct(caps[5])} and "
        f"{pct(caps[7])}.",
        "- **The averaged answers carry their own error.** Resampling the 100 draws gives "
        "these 95% ranges: " + "; ".join(
            f"{name} {pct(r['averaged_boot'][0])} to {pct(r['averaged_boot'][1])}"
            for name, r in (("frozen reserve at 1x", f1), ("at 2x", f2),
                            ("two year notes at 1x", notes[0]), ("at 2x", n2)))
        + ". The draws share one path seed, so their simulation errors do not average out.",
    ]
    L += ["", "## What it says", "",
          f"- **Reserves of cash, overnight repo and short bills need no buffer.** For both such "
          f"mixes, at every run size, the central and averaged answers and the 95th "
          f"percentile over the draws are all below 0.5% of coins. Selling bills costs basis "
          f"points and they settle inside the window, so a serious miss would need a loss of "
          f"over 1% of the float that never comes. This is arithmetic more than simulation: "
          f"the run model plays almost no part.",
          f"- **A frozen deposit: about nothing or {pct(cap)} and up, little in between.** "
          f"With 7.8% of the reserve stuck at a failed bank, draws needed either almost no "
          f"buffer or {pct(cap)} plus the cost of selling the rest, up to {pct(top_draw)} "
          f"when price impact is near the top of its range; at most {max(middle):.0%} of "
          f"draws at any run size fell between. At the March 2023 pace the central answer is "
          f"{pct(frozen1['buffer'])}, but {frozen1['share_over_1pt']:.0%} of draws need more "
          f"than 1 point, and averaged over the inputs the answer is "
          f"{pct(frozen1['averaged'])} (chance at par {frozen1['averaged_at_par']:.2%}). At "
          f"twice and three times the pace the central answers are "
          f"{pct(fz[1]['buffer'])} and {pct(fz[2]['buffer'])}. The floor of the upper mode is "
          f"{pct(cap)}: there the reserve that can be reached covers 99% of coins at face, so "
          f"once selling costs are covered too, no run leaves more than 1% unpaid. For this reserve the answer is close to a sum, the "
          f"total asked for over the run against what can be reached, and not a question of "
          f"timing; see the run length section below.",
          f"- **Two year notes: no buffer at the central inputs, up to "
          f"{pct(max(r['averaged'] for r in notes))} when the inputs are uncertain.** With 40% "
          f"in notes at an assumed 2% loss, the central buffer is "
          f"{pct(max(r['buffer'] for r in notes))} at every run size. Averaged over the "
          f"inputs it is {', '.join(pct(r['averaged']) for r in notes)} at one, two and three "
          f"times the pace, and the chance at par is "
          f"{', '.join(format(r['averaged_at_par'], '.1%') for r in notes)}. "
          f"The misses come from draws with price impact near the top of its range, which "
          f"no public source rules out.",
          "- **So for these reserves the buffer is set by how much of the reserve can be "
          "lost or locked past the deadline, and by how much of the float runs.** Whether "
          "clustering matters could not be settled: see the clustering note below."]
    L += rests + [""]
    L += ["## Shorter deadlines", "",
          "Two times the pace, central inputs. Five business days is the MAS framework of 15 Aug "
          "2023; two is the OCC rule of 23 Oct 2026; one is the HKMA guideline of Aug 2025 "
          "(`docs/regulation.md`).", "",
          "| reserve | 5 days | 2 days | 1 day |", "| --- | --- | --- | --- |"]
    for name in RESERVES:
        cells = [next(r for r in w if r["reserve"] == name and r["window"] == d) for d in (5, 2, 1)]
        L.append(f"| {name} | " + " | ".join(pct(float('inf') if c['above'] else c['buffer'])
                                            for c in cells) + " |")
    wk = out["weekend"]
    one_day = [r for r in w if r["window"] == 1]
    assert all(r["above"] for r in one_day)
    assert wk["base"] > 0.9 and wk["no_weekends"] < 0.01 and wk["same_day"] < 0.01
    assert wk["monday_share"] > 0.9
    L += ["", f"**One day defeats every buffer here, and the reason is the weekend.** A "
          f"request made on a Saturday falls due on Monday, but a sale can start only on "
          f"Monday and bills are assumed to settle the next business day. On the cash and "
          f"bills reserve at par, {wk['base']:.1%} of runs miss seriously; with no weekends "
          f"it is {wk['no_weekends']:.1%}, and with bills settling the same day "
          f"{wk['same_day']:.1%}. {wk['monday_share']:.0%} of first shortfalls of any size fall on a "
          f"Monday. A buffer here is held in proportion to the reserve, so it never adds "
          f"enough cash for the weekend. Under a one day rule the question becomes how much "
          f"cash to hold over a weekend, which this study does not answer, and next day "
          f"settlement of bills is an assumption that same day trades would remove. It is "
          f"also a result of the selling rule: the model sells only to meet requests already "
          f"made, never ahead of a weekend. An issuer that sold bills on Friday to hold cash "
          f"over the weekend would do better; that policy is not modelled."]
    hz = {(r["reserve"], r["horizon"]): r for r in out["horizon"]}
    f30, f60 = hz[("usdc_jan2023", 30)], hz[("usdc_jan2023", HORIZONS[-1])]
    L += ["", "## How long the run lasts", "",
          "The run lasts 30 days in every result above. No data fixes that; it is a choice. "
          "The same daily pace run for longer asks for more coins in all. The March 2023 "
          "pace, central inputs:", "",
          "| reserve | run length | share of coins asked for, expected | chance at par | "
          "buffer |", "| --- | --- | --- | --- | --- |"]
    for r in out["horizon"]:
        L.append(f"| {r['reserve']} | {r['horizon']} days | {r['demand']:.0%} | "
                 f"{r['at_par']:.2%} | {pct(float('inf') if r['above'] else r['buffer'])} |")
    longer_matters = f60["buffer"] > f30["buffer"] + 0.01
    # "The deadline barely enters": two and five days give the same frozen buffer.
    fw = {r["window"]: r["buffer"] for r in w if r["reserve"] == "usdc_jan2023"}
    assert abs(fw[5] - fw[2]) < 0.001
    L += ["", ("**For the frozen deposit the run length decides the answer.** "
               f"At 30 days the central buffer is {pct(f30['buffer'])}; at "
               f"{HORIZONS[-1]} days it is {pct(f60['buffer'])}. The five day deadline barely "
               f"enters (two days gives {pct(fw[2])} too): the question is whether the total asked for exceeds what can be "
               "reached, less 1% of coins. So for a reserve with locked assets, read the "
               "answer as a function of how much of the float runs in total, not of the pace "
               "alone." if longer_matters else
               "Run length moves the frozen deposit's answer by less than a point here.")]
    mg = out["merge"]
    L += ["", "## How burns are merged into requests", "",
          "Burns within 60 minutes of the previous one are merged into one request, a choice "
          "made after seeing the data. Merging less gives more, smaller requests; merging "
          "more gives fewer, larger ones. The expected total asked for, before the cap at every coin, is matched. Clustering "
          "and its decay stay at the 60 minute fit for every merge window, though the 10 "
          "minute data fit much higher clustering, and the largest single request changes "
          "with the window. Realised demand differs a little because it is capped at every "
          "coin. Central inputs:", "",
          "| reserve | run | merged within | events in March 2023 | spread of the total asked, "
          "sd as share of coins | chance at par | buffer |",
          "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in mg:
        L.append(f"| {r['reserve']} | {RUN[r['scale']]} | {r['merge']} | {r['events']} | "
                 f"{r['demand_sd']:.1%} | {r['at_par']:.2%} | "
                 f"{pct(float('inf') if r['above'] else r['buffer'])} |")
    spread = {}
    for r in mg:
        spread.setdefault((r["reserve"], r["scale"]), []).append(
            0.5 if r["above"] else r["buffer"])
    widest = max(spread.items(), key=lambda kv: max(kv[1]) - min(kv[1]))
    near = max((r for r in mg if r["scale"] == 1), key=lambda r: r["at_par"])
    L += ["", f"The widest spread of the central buffer across merge windows is for "
          f"{widest[0][0]} at {RUN[widest[0][1]]}: {pct(min(widest[1]))} to "
          f"{pct(max(widest[1]))}. The merge window moves the central buffer "
          f"{'by more than a point' if max(widest[1]) - min(widest[1]) > 0.01 else 'by less than a point'}"
          f", but it moves the chance of a miss more: at the March 2023 pace, merging within "
          f"{near['merge']} puts {near['reserve']} at {near['at_par']:.2%} with no buffer, "
          + ("under" if near["at_par"] < 0.01 else "over") + f" the 1% target, {abs(near['at_par'] - 0.01) / np.sqrt(0.01 * 0.99 / 20_000):.1f} "
          f"standard errors of 20,000 paths away from it."]
    L += ["", "## Which assumption moves the buffer", "",
          "Sobol indices of the buffer, two times the pace, 48 base rows, "
          f"{sob['usdc_jan2023']['evaluations']} buffer searches a reserve at 2,000 paths each. "
          "First order is the share of the buffer's variance an input explains alone; total "
          "adds its interactions. 95% bootstrap intervals. Noise from the 2,000 path searches "
          "was estimated from repeated runs and subtracted.", ""]
    for name, res in sob.items():
        L += [f"**{name}**", "", "| input | first order | total |", "| --- | --- | --- |"]
        order = np.argsort(res["total"])[::-1]
        for i in order:
            L.append(f"| {A.NAMES[i]} | {res['first'][i]:.2f} ({res['first_ci'][i][0]:.2f} to "
                     f"{res['first_ci'][i][1]:.2f}) | {res['total'][i]:.2f} "
                     f"({res['total_ci'][i][0]:.2f} to {res['total_ci'][i][1]:.2f}) |")
        L.append("")
    resolved = {n: [A.NAMES[i] for i in range(len(A.NAMES)) if r["total_ci"][i][0] > 0.01]
                for n, r in sob.items()}
    first_open = all(r["first_ci"][i][0] < 0 < r["first_ci"][i][1] or abs(r["first"][i]) < 0.05
                     for r in sob.values() for i in range(len(A.NAMES)))
    zero_noise = [n for n, r in sob.items() if r["noise_var"] == 0]
    L += [("With 48 base rows every first order interval includes zero or is small, so "
           "only the totals separate the inputs. " if first_open else
           "With 48 base rows only some first order intervals exclude zero; the totals are "
           "the firmer guide. ")
          + "The buffer jumps between two values for these reserves, and 48 rows of such an "
          "output give fragile indices; read them as a ranking, not as shares. "
          + (f"For {', '.join(zero_noise)} the noise estimate is zero, because the central "
             "buffer was zero on every seed, so nothing was subtracted and totals above one "
             "can appear. " if zero_noise else "")
          + "Inputs whose total effect is clearly above zero: "
          + "; ".join(f"{n}, {', '.join(v)}" for n, v in resolved.items()) + ".", ""]
    top_u = A.NAMES[int(np.argmax(sob["usdc_jan2023"]["total"]))]
    top_n = A.NAMES[int(np.argmax(sob["with_two_year_notes"]["total"]))]
    L += [f"For the frozen deposit the input that matters most is {top_u}; for the notes it "
          f"is {top_n}. The two inputs this project could not pin down, clustering at the "
          f"scale of days and the cost of selling in a hurry, are among those with the widest "
          f"ranges, so the ranking says as much about how little is known as about the model.",
          ""]
    L += ["## Small chances, estimated efficiently", "",
          "The frozen deposit reserve at par, with the run at 1.25 and 1.5 times the March "
          "2023 pace. Importance sampling runs every intensity higher by a factor and "
          "reweights each path by its exact likelihood ratio. Gain is the variance of plain "
          "simulation times its time per path, over the same for importance sampling, so 2 "
          "means the same precision in half the time. A factor counts only if its mean "
          "weight is within four standard errors of one and its effective sample size is "
          "at least 1% of the paths.", ""]
    good = []
    for c in rare["cases"]:
        L += [f"**{c['run']} times the pace.** Plain simulation of {c['paths']:,} paths: "
              f"{c['plain']:.3%} (standard error {c['plain_se']:.3%}).", "",
              "| intensity factor | estimate | standard error | difference from plain, in "
              "standard errors | mean weight | effective sample size | gain | usable |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for r in c["rows"]:
            L.append(f"| {r['scale']} | {r['estimate']:.3%} | {r['stderr']:.3%} | "
                     f"{r['z']:+.2f} | {r['mean_weight']:.3f} | {r['ess']:.1%} | "
                     f"{r['gain']:.2f} | {'yes' if r['usable'] else 'no'} |")
            if r["usable"]:
                good.append(r)
        L.append("")
    assert all(abs(r["z"]) < 4 for r in good)
    best = max(good, key=lambda r: r["variance_ratio"]) if good else None
    ratios = [r["time_ratio"] for c in rare["cases"] for r in c["rows"]]
    L += ["The gain column depends on timing, which varies from run to run, so no claim "
          "rests on it. The firm figure is the variance per path: plain over importance "
          "sampling, "
          + (", ".join(f"{r['variance_ratio']:.2f}" for r in good) if good else "none usable")
          + " for the usable factors. "
          + (f"The best cuts the variance per path by {best['variance_ratio']:.1f} times. "
             if best is not None else "")
          + f"Each importance sampled path cost {min(ratios):.1f} to {max(ratios):.1f} times "
          "a plain one in this run, mostly because the weights come from a second pass that "
          "generates the arrivals again. Only the arrival rate was tilted; request sizes, "
          "which drive the misses, were not. So importance sampling as built here does not "
          "pay at a 1% target. A version that weighs paths in the same pass and tilts sizes "
          "might; it was not built. Every table uses plain simulation, whose answers need no "
          "weights to trust.", ""]
    L += ["## What is left of version 1", "",
          "Version 1's study, rerun with calibrated arrivals, sizes and bill costs at its "
          "expected demand of 75% of the float. Its reserve and bond costs are kept, since "
          "nothing calibrates them. Chances are of a serious miss, read from version 1's "
          "`docs/results.json`; sizes are the mean share of coins unpaid in a run that "
          "missed. The verdict rule is in `verdicts()` in the script.", "",
          "| finding | version 1 | now | verdict |", "| --- | --- | --- | --- |"]
    note = {"clustering": "Survives as a property of the model at a branching ratio of 0.8. "
            "Whether real runs cluster that much is not settled. The burn data give 0.15, "
            "interval 0 to 0.95 or more (`docs/clustering.md`), but at that sample size the "
            "estimator reads a true 0.5 as 0.25 on average with a spread of 0.29 "
            "(`docs/estimator_check.md`). No case at 0.8 was simulated. The fit over the "
            "whole period, with 1,703 hourly events, gives 0.12 (interval 0.055 to 0.19), "
            "which weighs against 0.8 outside a run. The mechanism stands and its size in "
            "real runs is unknown."}
    o = v1_numbers()
    q = lambda x: f"{x:.1%}"
    c = v1["clustering"]["v2"]
    L.append(f"| Clustering at matched demand raises the serious miss chance | {q(o['clustering'][0])} "
             f"to {q(o['clustering'][1])} at branching ratio 0 to 0.8 | {c[0]:.2%} to {c[1]:.2%} | "
             f"{ver['clustering']} |")
    s_ = v1["schedule"]["v2"]
    L.append(f"| A fixed daily schedule never misses | 0% | schedule {s_[0]:.2%}, random "
             f"{s_[1]:.2%} | {ver['schedule']} |")
    l = v1["settlement"]["v2"]
    L.append(f"| Settlement reaching the window is a cliff | {q(o['settlement'][0])} at 4 days, "
             f"{q(o['settlement'][1])} at 5 | {l[0]:.2%} to {l[1]:.2%} | {ver['settlement']} |")
    cc = v1["cash"]["v2"]
    L.append(f"| More cash barely moves the chance but shrinks the miss | chance {q(o['cash'][0])} "
             f"to {q(o['cash'][1])}, size {q(o['cash'][2])} to {q(o['cash'][3])} | chance "
             f"{cc[0]:.2%} to {cc[1]:.2%}, size {cc[2]:.2%} to {cc[3]:.2%} | {ver['cash']} |")
    rr = v1["reserve"]["v2"]
    L.append(f"| Reserve at 105% of par removes most misses | {q(o['reserve'][0])} to "
             f"{q(o['reserve'][1])} | {rr[0]:.2%} to {rr[1]:.2%} | {ver['reserve']} |")
    L.append("| USDC was pricing an 87% loss on the SVB deposit on 11 Mar 2023 | 87% | not "
             "rerun: no new price data, and it does not bear on the buffer | not tested |")
    L += ["", f"**On clustering.** {note['clustering']}"]
    L += ["", f"Ran in {seconds / 60:.0f} minutes on {platform.machine()}, {platform.system()}, "
          f"{os.cpu_count()} cores, {THREADS} threads, Python {sys.version.split()[0]}."]
    (ROOT / "docs" / "answer.md").write_text("\n".join(L) + "\n")
    readme(rows, by, frozen1, frozen3, cap, out)
    (ROOT / "docs" / "answer.json").write_text(json.dumps(out, indent=1, default=float) + "\n")


def readme(rows, by, frozen1, frozen3, cap, out):
    """The answer block at the top of the README, between its markers."""
    liquid = [by[(n, k)] for n in ("bills_and_deposits", "busd_dec2022") for k in SCALES]
    worst_liquid = max(max(r["p95"], r["averaged"]) for r in liquid)
    assert worst_liquid < 0.005
    assert frozen3["buffer"] > 0.05
    notes = [by[("with_two_year_notes", k)] for k in SCALES]
    cell = lambda r: (pct(float("inf") if r["above"] else r["buffer"]) + " / "
                      + pct(r["averaged"]))
    one = F.expected_demand_fraction(A.draw(A.scenario_for(
        A.load_reserve(EX / "bills_and_deposits.yaml"), 1, 5), -np.ones(8), 1))
    assert 0.3 < one < 0.5 and 3 * one > 1
    cash_cap = 0.99 - (1 - 0.077948)
    hz = {(r["reserve"], r["horizon"]): r for r in out["horizon"]}
    f60 = hz[("usdc_jan2023", HORIZONS[-1])]
    assert f60["buffer"] > 0.05 and by[("usdc_jan2023", 2)]["buffer"] > 0.05
    assert abs(frozen3["buffer"] - by[("usdc_jan2023", 2)]["buffer"]) < 0.005
    B = [f"Five business days to pay, as in the MAS framework of 15 Aug 2023. \"No buffer\" "
         f"means the chance of a serious miss is already below 1 in 100 at par. A run \"as "
         f"in March 2023\" asks for about {one:.0%} of coins over 30 days, so three times "
         f"that asks for every coin. Each answer is given twice: at the calibrated inputs, "
         f"and averaged over the inputs that could not be pinned down, which keeps the "
         f"chance at or below 1% if those ranges and their shapes are believed.", "",
         f"- **Cash, overnight repo and short bills: no buffer**, at every run size, both "
         f"ways. Selling them costs basis points and they settle inside the deadline.",
         f"- **7.8% of the reserve frozen at a failed bank: about 0, or {pct(cap)} and up, "
         f"little in between.** At the March 2023 pace the calibrated answer is "
         f"{pct(frozen1['buffer'])}, but averaged over the inputs it is "
         f"{pct(frozen1['averaged'])}: {frozen1['share_over_1pt']:.0%} of draws need more than "
         f"1 point and {np.mean([d >= cap - 0.005 for d in frozen1['draws']]):.0%} the full "
         f"amount. That average is near the edge: keeping only draws with a branching "
         f"ratio at or below 0.8 gives {pct(frozen1['averaged_n08'])}, with a chance at par of "
         f"{frozen1['n08_at_par']:.2%}. Twice the pace or more, or the same pace for {HORIZONS[-1]} days "
         f"instead of 30, needs about 7.5% at the calibrated inputs and up to "
         f"{pct(max(by[('usdc_jan2023', k)]['averaged'] for k in SCALES))} averaged. Once the "
         f"reachable reserve covers 99% of coins, {pct(cap)} plus selling costs, no run can "
         f"miss seriously. So this "
         f"is a sum, total demand against what can be reached, more than a matter of timing. "
         f"Held as cash the buffer would need about {pct(cash_cap)} by the same arithmetic, "
         f"before selling costs (not simulated).",
         f"- **40% in two year notes: none at the calibrated inputs, "
         f"{', '.join(pct(r['averaged']) for r in notes)} averaged** at one, two and three "
         f"times the pace. The difference comes from price impact, the least known input: "
         f"the higher the top of its range, the larger the averaged answer (capped at five "
         f"times its calibrated value, the twice pace answer is "
         f"{pct(notes[1]['averaged_imp5'])}).",
         "- **One business day to pay, as in Hong Kong: no buffer in the same mix is enough** "
         "under a rule that sells only to meet requests already made. A request made at the "
         "weekend falls due on Monday, and bills are assumed to settle the next business "
         "day. Holding cash over the weekend would change this and is not modelled.", "",
         "Assumed throughout: assets are sold cheapest first, bills settle the next business "
         "day, and there is no borrowing. Whether requests cluster could not be measured at "
         "the size of the data, so clustering is varied over a wide range.", "",
         "| reserve | run as in March 2023 | twice | three times |", "| --- | --- | --- | --- |"]
    for name in RESERVES:
        rr = [by[(name, k)] for k in SCALES]
        B.append(f"| {rr[0]['title']} | " + " | ".join(cell(r) for r in rr) + " |")
    B += ["", "Buffer above par: calibrated inputs / averaged over the uncertain inputs. The "
          "USDC row treats the Silicon Valley Bank deposit as frozen for the whole run, which "
          "is harsher than what happened (it was released on 13 Mar 2023). Neither the USDC "
          "nor the BUSD row is an assessment of Circle or Paxos. From [docs/answer.md](docs/answer.md), written by "
          "`bench/answer.py`."]
    path = ROOT / "README.md"
    text = path.read_text()
    start, end = "<!-- answer -->", "<!-- /answer -->"
    if start in text and end in text:
        head, rest = text.split(start)
        path.write_text(head + start + "\n" + "\n".join(B) + "\n" + end + rest.split(end)[1])


def main():
    """PEGSTRESS_CACHE=file reuses sections saved there while a script is being written.
    Published results come from a run without it."""
    started = time.time()
    cache = os.environ.get("PEGSTRESS_CACHE")
    out = json.loads(Path(cache).read_text()) if cache and Path(cache).exists() else {}
    for key, fn in (("main", main_table), ("windows", windows), ("weekend", weekend), ("v1", v1_rerun),
                    ("rare", rare_events), ("horizon", horizon), ("merge", merge_window),
                    ("sobol", sensitivity)):
        if key not in out:
            fn(out)
            if cache:
                Path(cache).write_text(json.dumps(out, default=float))
    out.setdefault("seconds", time.time() - started)  # the run that computed the results
    chart(out["main"])
    write(out, out["seconds"])


if __name__ == "__main__":
    main()
