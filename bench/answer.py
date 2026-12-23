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


def pct(x):
    return A.fmt(x)


def main_table(out):
    rows = []
    for name in RESERVES:
        r = A.load_reserve(EX / f"{name}.yaml")
        for k in SCALES:
            a = A.answer(r, scale=k, draws=40, paths=4000, central_paths=20_000,
                         threads=THREADS, seed=SEED)
            lo, mid, hi = a.range()
            rows.append(dict(reserve=name, title=r.name, scale=k, buffer=a.central.buffer,
                             above=a.central.above_range, sim_low=a.central.sim_low,
                             sim_high=a.central.sim_high, p5=lo, p50=mid, p95=hi,
                             moves_most=a.moves_most(),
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
            rows.append(dict(scale=scale, estimate=float(p_is), stderr=float(se_is),
                             z=float((p_is - p_ref) / np.hypot(se_ref, se_is)),
                             mean_weight=float(w.mean()), weight_z=w_z, ess=ess,
                             usable=bool(usable), gain=float(gain),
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
         "| reserve | run | buffer, central inputs | simulation error | 5th to 95th over inputs "
         "| moves it most, one at a time |", "| --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        b = float("inf") if r["above"] else r["buffer"]
        L.append(f"| {r['title']} | {RUN[r['scale']]} | {pct(b)} | {pct(r['sim_low'])} to "
                 f"{pct(r['sim_high'])} | {pct(r['p5'])} to {pct(r['p95'])} | "
                 f"{r['moves_most'] or 'nothing'} |")
    by = {(r["reserve"], r["scale"]): r for r in rows}
    liquid = [by[("bills_and_deposits", k)] for k in SCALES] + [by[("busd_dec2022", k)] for k in SCALES]
    assert all(r["p95"] < 0.005 for r in liquid)
    frozen1, frozen3 = by[("usdc_jan2023", 1)], by[("usdc_jan2023", 3)]
    assert frozen1["buffer"] < 0.005 and frozen3["buffer"] > 0.05
    notes = [by[("with_two_year_notes", k)] for k in SCALES]
    assert max(r["p95"] for r in notes) < 0.05
    # The frozen share caps the buffer: once the reachable reserve covers 99% of coins
    # no run can leave more than 1% unpaid, so the buffer stops just above this.
    frozen = 0.077948
    cap = 0.99 / (1 - frozen) - 1
    assert cap - 1e-9 <= frozen3["buffer"] <= cap + 0.01
    assert frozen3["p95"] <= cap + 0.01
    L += ["", "## What it says", "",
          f"- **Reserves of cash, overnight repo and short bills need no buffer.** For both such "
          f"mixes, at every run size, the 95th percentile over the uncertain inputs is below "
          f"0.5% of coins. Selling bills costs basis points and they settle inside the window, "
          f"so a serious miss would need a loss of over 1% of the float that never comes.",
          f"- **A frozen deposit needs a buffer once the run is big.** With 7.8% of the "
          f"reserve stuck at a failed bank, no buffer is needed at the March 2023 pace "
          f"(central {pct(frozen1['buffer'])}, but up to {pct(frozen1['p95'])} at the 95th "
          f"percentile), and {pct(frozen3['buffer'])} at three times the pace. The buffer "
          f"cannot go much past {pct(cap)}: there the reserve that can be reached covers 99% "
          f"of coins, so no run, however large, leaves more than 1% unpaid. The chance of a "
          f"serious miss falls to zero at that point rather than tapering, so the answer "
          f"for this reserve is close to a sum, not a statistic.",
          f"- **Assets that may sell below face need a buffer only when the possible loss "
          f"passes 1% of coins.** With 40% in two year notes at an assumed 2% loss, the "
          f"central buffer is {pct(max(r['buffer'] for r in notes))} at every run size and "
          f"at most {pct(max(r['p95'] for r in notes))} at the 95th percentile, when price "
          f"impact is near the top of its range.",
          "- **So the buffer is not about clustering or selling cost for liquid reserves. It "
          "is about how much of the reserve can be lost or locked past the deadline, and how "
          "much of the float runs.**", ""]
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
          f"{wk['same_day']:.1%}. {wk['monday_share']:.0%} of first serious misses fall on a "
          f"Monday. A buffer here is held in proportion to the reserve, so it never adds "
          f"enough cash for the weekend. Under a one day rule the question becomes how much "
          f"cash to hold over a weekend, which this study does not answer, and next day "
          f"settlement of bills is an assumption that same day trades would remove."]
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
    L += ["With 48 base rows the totals separate the inputs but the first order indices "
          "mostly do not: " + ("every first order interval includes zero or is small. "
          if first_open else "some first order intervals exclude zero. ")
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
    best = max(good, key=lambda r: r["gain"]) if good else None
    if best is not None and best["gain"] > 1.2:
        L += [f"Every usable factor agrees with plain simulation. The best gives a gain of "
              f"{best['gain']:.1f}. The tables above still use plain simulation, whose answers "
              f"need no weights to trust.", ""]
    else:
        L += ["No usable factor gives a real gain"
              + (f" (best {best['gain']:.2f})" if best is not None else "")
              + ". A thirty day path has around a hundred requests, so tilting every one of "
              "them spreads the weights fast, and at a 1% target the event is not rare enough "
              "for that to pay. Plain simulation is kept.", ""]
    L += ["## What is left of version 1", "",
          "Version 1's study, rerun with calibrated arrivals, sizes and bill costs at its "
          "expected demand of 75% of the float. Its reserve and bond costs are kept, since "
          "nothing calibrates them. Chances are of a serious miss, read from version 1's "
          "`docs/results.json`; sizes are the mean share of coins unpaid in a run that "
          "missed. The verdict rule is in `verdicts()` in the script.", "",
          "| finding | version 1 | now | verdict |", "| --- | --- | --- | --- |"]
    note = {"clustering": "Survives as a property of the model at a branching ratio of 0.8. "
            "The burn data do not support 0.8 at the scale of hours: the fit is 0.15, "
            "interval 0 to 0.95 (`docs/clustering.md`). So the mechanism stands and its "
            "size in real runs is unknown."}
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
    readme(rows, by, frozen1, frozen3, cap)
    (ROOT / "docs" / "answer.json").write_text(json.dumps(out, indent=1, default=float) + "\n")


def readme(rows, by, frozen1, frozen3, cap):
    """The answer block at the top of the README, between its markers."""
    liquid = [by[(n, k)] for n in ("bills_and_deposits", "busd_dec2022") for k in SCALES]
    worst_liquid = max(r["p95"] for r in liquid)
    assert worst_liquid < 0.005
    assert frozen3["buffer"] > 0.05 and frozen1["p95"] > 0.05
    cell = lambda r: (pct(float("inf") if r["above"] else r["buffer"]) +
                      f" ({pct(r['p5'])} to {pct(r['p95'])})")
    one = F.expected_demand_fraction(A.draw(A.scenario_for(
        A.load_reserve(EX / "bills_and_deposits.yaml"), 1, 5), -np.ones(8), 1))
    assert 0.3 < one < 0.5 and 3 * one > 1
    cash_cap = 0.99 - (1 - 0.077948)
    B = [f"Five business days to pay, as in the MAS framework of 15 Aug 2023. \"No buffer\" "
         f"means the chance of a serious miss is already below 1 in 100 at par. Up to 1% of "
         f"coins can still be paid late in any run, and more than that in fewer than 1 run "
         f"in 100. A run \"as in March 2023\" "
         f"asks for about {one:.0%} of coins in 30 days, so three times that asks for every "
         f"coin.", "",
         f"- **Cash, overnight repo and short bills: no buffer**, at every run size. The "
         f"worst 95th percentile over the uncertain inputs is {pct(worst_liquid)}.",
         f"- **7.8% of the reserve frozen at a failed bank: about 0 or about 7.5%, little in "
         f"between.** At the March 2023 pace the central answer is "
         f"{pct(frozen1['buffer'])} but the 95th percentile is {pct(frozen1['p95'])}; at three "
         f"times it is {pct(frozen3['buffer'])}. Once the reserve that can be reached covers "
         f"99% of coins, about {pct(cap)} plus selling costs, no run can miss seriously. The "
         f"buffer here is held in the same mix as the reserve; held as cash it would need "
         f"about {pct(cash_cap)} by the same arithmetic, before selling costs (not "
         f"simulated).",
         "- **One business day to pay, as in Hong Kong: no buffer in the same mix is enough** "
         "unless enough is held as cash over the weekend. A request made at the weekend falls "
         "due on Monday, and bills are assumed to settle the next business day.", "",
         "The buffer is set by how much of the reserve can be lost or locked past the "
         "deadline, not by how requests cluster. Assumed throughout: assets are sold "
         "cheapest first, bills settle the next business day, and there is no borrowing.", "",
         "| reserve | run as in March 2023 | twice | three times |", "| --- | --- | --- | --- |"]
    for name in RESERVES:
        rr = [by[(name, k)] for k in SCALES]
        B.append(f"| {rr[0]['title']} | " + " | ".join(cell(r) for r in rr) + " |")
    B += ["", "Buffer above par, central inputs, with the 5th to 95th percentile over the "
          "inputs that could not be pinned down. The USDC row treats the Silicon Valley Bank "
          "deposit as frozen for the whole run, which is harsher than what happened (it was "
          "released on 13 Mar 2023); it is not an assessment of Circle. From "
          "[docs/answer.md](docs/answer.md), written by `bench/answer.py`."]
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
                    ("rare", rare_events), ("sobol", sensitivity)):
        if key not in out:
            fn(out)
            if cache:
                Path(cache).write_text(json.dumps(out, default=float))
    out.setdefault("seconds", time.time() - started)  # the run that computed the results
    chart(out["main"])
    write(out, out["seconds"])


if __name__ == "__main__":
    main()
