"""Run every experiment and write docs/findings.md, docs/results.json and
the table in docs/research.md.

    python bench/study.py

Each claim in the prose sits next to an assertion on the numbers behind it. If a
change to the model makes a sentence false, this script stops instead of printing
it. Earlier versions of these documents had prose that outlived its numbers.
"""

from __future__ import annotations

import csv
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from pegstress import _core as core
from pegstress import frontier as F
from pegstress.config import load_scenario

ROOT = Path(__file__).resolve().parents[1]
PATHS, THREADS, MATERIAL = 40_000, 4, 0.01
SCENARIOS = ROOT / "scenarios"


def measure(scenario, paths=PATHS) -> dict:
    a = core.run_paths_arrays(scenario.to_core(paths=paths, threads=THREADS))
    late = a["peak_overdue"] / scenario.circulation
    demand = a["total_demand"] / scenario.circulation
    p = float((late > MATERIAL).mean())
    return {
        "any_miss": float(a["breached"].mean()),
        "material_miss": p,
        "stderr": float(np.sqrt(p * (1 - p) / paths)),
        "miss_size": float(late[a["breached"]].mean()) if a["breached"].any() else 0.0,
        "emptied": float((demand > 0.999).mean()),
        "demand": float(demand.mean()),
        "cost": float(a["liquidation_cost"].mean() / scenario.circulation),
    }


def table(first, rows, columns):
    names = {
        "any_miss": "any miss", "material_miss": "miss over 1% of float",
        "miss_size": "size of a miss, share of float", "emptied": "whole float asked for",
        "stderr": "standard error",
    }
    out = [f"| {first} | " + " | ".join(names[c] for c in columns) + " |",
           "| --- " * (len(columns) + 1) + "|"]
    for label, r in rows:
        out.append(f"| {label} | " + " | ".join(
            f"{100 * r[c]:.2f}%" for c in columns) + " |")
    return "\n".join(out)


def with_clustering(scenario, ratio, demand):
    model = "hawkes" if ratio else "poisson"
    return F.with_demand_fraction(
        replace(scenario, arrival_model=model, excitation=ratio * scenario.decay), demand)


def ranks(x):
    """Ranks with ties sharing their average. Many draws never miss, and breaking
    those ties by sort order gave a different answer on a different processor."""
    _, where, count = np.unique(x, return_inverse=True, return_counts=True)
    return (np.cumsum(count) - (count - 1) / 2.0)[where]


def sensitivity(base, draws=600, paths=3000):
    """Vary every assumption at once and see which ones the answer follows."""
    rng = np.random.default_rng(2026)
    ranges = {
        "size of the run": (0.3, 0.9), "clustering": (0.0, 0.9),
        "spread of request sizes": (0.5, 2.0), "price impact": (0.0, 2.0),
        "cash share": (0.0, 0.5), "reserve above par": (0.0, 0.05),
        "settlement days": (0, 5),
    }
    x = {k: rng.uniform(lo, hi, draws) for k, (lo, hi) in ranges.items()}
    x["settlement days"] = rng.integers(0, 5, draws).astype(float)  # 0 to 4
    y = []
    for i in range(draws):
        g = {k: float(v[i]) for k, v in x.items()}
        # The mean request stays fixed, so the spread is only spread.
        sigma = g["spread of request sizes"]
        s = replace(base, size_sigma=sigma,
                    size_mu=base.size_mu + (base.size_sigma**2 - sigma**2) / 2,
                    min_reserve_ratio=1.0 + g["reserve above par"],
                    buckets=tuple(replace(b, impact_k=b.impact_k * g["price impact"])
                                  for b in base.buckets))
        s = F.set_cash_share(F._with_lag(s, int(g["settlement days"])), g["cash share"])
        s = with_clustering(s, g["clustering"], g["size of the run"])
        y.append(measure(s, paths)["material_miss"])
    ry = ranks(np.array(y))
    return sorted(((k, float(np.corrcoef(ranks(v), ry)[0, 1])) for k, v in x.items()),
                  key=lambda kv: -abs(kv[1]))


def usdc():
    s = load_scenario(SCENARIOS / "usdc_mar2023.yaml")
    share = next(b.weight for b in s.buckets if b.at_risk) * s.min_reserve_ratio
    by_day: dict[str, list[float]] = {}
    with open(ROOT / "data/external/usdc_price_hourly_mar2023.csv") as f:
        for row in csv.DictReader(f):
            by_day.setdefault(row["date"][:10], []).append(float(row["value"]))
    doubted = replace(s, market_writedown=1.0, market_doubt_until_day=2.0)
    trace = core.run_path_traced(doubted.to_core(), 0)
    days = []
    for i, day in enumerate(("2023-03-11", "2023-03-12", "2023-03-13", "2023-03-14")):
        p = by_day[day]
        days.append({"day": day, "low": min(p), "mean": sum(p) / len(p),
                     "model": trace.steps[i].market_price,
                     "implied_loss": (1 - sum(p) / len(p)) / share})
    low = min(min(v) for v in by_day.values())
    scale = []
    for m in np.arange(1.0, 6.01, 0.1):
        big = replace(s, schedule_amounts=tuple(a * m for a in s.schedule_amounts))
        if core.run_path(big.to_core(), 0).breached:
            break
        scale.append(m)
    lost = core.run_path(replace(s, buckets=tuple(
        replace(b, weight=0.0) if b.at_risk else b for b in s.buckets)).to_core(), 0)
    return {"share": share, "floor": 1 - share, "low": low, "days": days,
            "survives_multiple": float(scale[-1]), "survives_total_loss": not lost.breached,
            "run_share": sum(s.schedule_amounts) / s.circulation}


def main():
    base = load_scenario(SCENARIOS / "severe.yaml")
    R: dict = {"paths": PATHS}

    R["cash"] = [(f"{c:.0%}", measure(F.set_cash_share(base, c)))
                 for c in (0.0, 0.2, 0.4, 0.6, 0.8, 0.95)]
    R["buffer"] = [(f"{100 * (r - 1):.0f}%", measure(replace(base, min_reserve_ratio=r)))
                   for r in (1.0, 1.01, 1.02, 1.03, 1.04, 1.05)]
    R["lag"] = [(str(n), measure(F._with_lag(base, n))) for n in range(0, 7)]
    R["clustering"] = {
        f"{d:.0%}": [(f"{n:.1f}", measure(with_clustering(base, n, d)))
                     for n in (0.0, 0.4, 0.6, 0.8, 0.9)]
        for d in (0.4, 0.6, 0.75)}
    schedule = F.with_demand_fraction(
        replace(base, arrival_model="schedule", excitation=0.0), 0.75)
    R["schedule"] = [(f"{f:.2f}", measure(replace(schedule, front_load=f), 1))
                     for f in (0.0, 0.35, 0.7, 0.95)]
    R["sensitivity"] = sensitivity(base)
    R["usdc"] = U = usdc()

    c, b, lag = dict(R["cash"]), dict(R["buffer"]), dict(R["lag"])
    k75, k60 = dict(R["clustering"]["75%"]), dict(R["clustering"]["60%"])
    ratio75 = k75["0.8"]["material_miss"] / k75["0.0"]["material_miss"]
    ratio60 = k60["0.8"]["material_miss"] / k60["0.0"]["material_miss"]
    rho = dict(R["sensitivity"])

    # One. Clustering.
    assert ratio75 > 4 and ratio60 > 10
    assert all(r["any_miss"] == 0 for _, r in R["schedule"])
    assert abs(k75["0.8"]["demand"] - k75["0.0"]["demand"]) < 0.03
    assert k75["0.8"]["emptied"] > 5 * k75["0.0"]["emptied"]
    # Two. Settlement is a cliff at the window.
    assert max(lag[str(n)]["material_miss"] for n in range(5)) < 1.1 * lag["0"]["material_miss"]
    assert lag["5"]["material_miss"] > 0.95
    # Three. Cash changes size, a buffer changes both.
    assert c["80%"]["any_miss"] > 0.75 * c["0%"]["any_miss"]
    assert c["80%"]["miss_size"] < 0.5 * c["0%"]["miss_size"]
    assert b["5%"]["material_miss"] < 0.1 * b["0%"]["material_miss"]
    # Four. The assumptions.
    assert [k for k, _ in R["sensitivity"][:3]] == [
        "price impact", "size of the run", "spread of request sizes"], R["sensitivity"]
    assert 0.1 < rho["clustering"] < rho["spread of request sizes"]
    assert abs(rho["settlement days"]) < 0.1 and rho["reserve above par"] < -0.15
    # Five. USDC.
    d1, d2, d3 = U["days"][:3]
    assert U["survives_total_loss"] and U["low"] < U["floor"]
    assert d1["implied_loss"] > d2["implied_loss"] > d3["implied_loss"]
    assert d1["mean"] > U["floor"]

    pct = lambda v, n=1: f"{100 * v:.{n}f}%"
    text = f"""# Findings

Written by `bench/study.py`, {PATHS:,} paths a row, on `scenarios/severe.yaml`
unless stated. Every sentence that makes a claim is checked by an assertion in
that script. The scenario's inputs are assumptions, so these are statements about
the model. Finding four says how much that matters.

A miss is a request still unpaid at its deadline, five business days after it was
made. A miss over 1% of the float is called material below, because a deadline
missed by a rounding error and a collapse should not be counted as one event.

## One. Bursts matter more than their size suggests

Same expected redemptions, only the clustering changes. The branching ratio is how
many further requests each request sets off on average.

With 75% of the float expected to redeem:

{table("branching ratio", R["clustering"]["75%"], ("material_miss", "stderr", "emptied"))}

With 60%:

{table("branching ratio", R["clustering"]["60%"], ("material_miss", "stderr", "emptied"))}

At a branching ratio of 0.8 a material miss is {ratio75:.1f} times as likely as with
independent arrivals in the first table and {ratio60:.0f} times in the second. The
milder the average run, the more clustering matters, because only a burst reaches
the edge at all. It works mainly by fattening the tail of how much is asked for.

A fixed daily schedule carrying the same 75% never misses, at any shape tried,
including one that puts 95% on the first day. It gives one answer, not a risk.

## Two. Settlement time is a cliff

Business days to settle every asset that is not cash, against a five business day
window:

{table("days to settle", R["lag"], ("any_miss", "material_miss"))}

Up to four days makes no material difference. At five, the window itself, almost
every path fails, because a request made during a day is only sold for at that
day's close. A rule about reserve assets that settle inside the window is doing nearly
all of the work here, and shaving a day off settlement well inside it does almost
none.

## Three. Cash limits the damage, a buffer prevents it

{table("cash share", R["cash"], ("any_miss", "material_miss", "miss_size"))}

{table("reserve above par", R["buffer"], ("any_miss", "material_miss", "miss_size"))}

Moving from no cash to 80% cash barely changes how often a deadline is missed, and
cuts the size of a miss from {pct(c["0%"]["miss_size"])} of the float to
{pct(c["80%"]["miss_size"])}. A reserve at exactly par has nothing to absorb the cost
of selling, so when everyone asks, something goes unpaid. Five percent above par
takes a material miss from {pct(b["0%"]["material_miss"])} to
{pct(b["5%"]["material_miss"], 2)}.

An earlier version of this file said the cash share hardly mattered. It was
counting misses and not measuring them.

## Four. Which assumptions carry the answer

Nothing here is calibrated, so all seven assumptions were varied together, 600
random combinations over wide ranges, and the chance of a material miss was ranked
against each. One is a perfect ordering, zero is none.

| assumption | rank correlation |
| --- | --- |
""" + "\n".join(f"| {k} | {v:+.2f} |" for k, v in R["sensitivity"]) + f"""

Price impact comes first, and it is the input with the weakest support: nobody
publishes what an issuer pays to sell in a hurry. Next is how much is asked for,
then how unequal the requests are, which is the few large holders question.

Clustering comes after those three, which tempers finding one. Its effect is large but
concentrated at high branching ratios, so across the whole range it orders outcomes
less than those three do. Settlement was varied from zero to four days, inside the
window, and does nothing there, as finding two says.

The order depends on the ranges, which were chosen by hand and are in `sensitivity`
in the script. The most useful data to have would be real liquidation costs and the
distribution of redemption sizes. The second is on chain and public.

## Five. USDC, March 2023

On 10 March 2023 USDC had 3.3 billion of its reserve at Silicon Valley Bank,
{pct(U["share"])} of the float. Losing every cent of it was worth a price of
{U["floor"]:.4f}. Dividing the real discount by that share gives the loss on the
deposit that the market was pricing, with nothing fitted:

| day | average price | lowest | model, deposit written off until the guarantee | loss on the deposit implied by the average |
| --- | --- | --- | --- | --- |
""" + "\n".join(
        f"| {d['day']} | {d['mean']:.4f} | {d['low']:.4f} | {d['model']:.4f} | {pct(d['implied_loss'], 0)} |"
        for d in U["days"]) + f"""

At its lowest, {U["low"]:.4f}, USDC traded below the value of a reserve that had lost
the whole deposit, so that hour was about something other than this asset. Averaged
over the day it did not. The guarantee came on the evening of 12 March and the
implied loss fell away.

Replaying the actual redemptions, {pct(U["run_share"])} of the float in eleven days
starting on a Saturday, the model pays everyone on time even with the deposit gone.
It would have done so up to {U["survives_multiple"]:.1f} times that run. This checks
that the model is not absurd. It is one episode and an easy one for the reserve.

An earlier version matched the 0.88 low by tuning a fear premium. The match was
hollow: the model reached its low on day twelve and the market on day one.
"""
    (ROOT / "docs/findings.md").write_text(text)
    block = f"""| question, on an assumed severe run | answer |
| --- | --- |
| Same expected redemptions (75% of all coins), clustered instead of independent | a serious miss goes from {pct(k75["0.0"]["material_miss"])} to {pct(k75["0.8"]["material_miss"])} |
| The same run on a fixed daily schedule | never misses, so a schedule hides the risk |
| Assets settle in 4 business days, then in 5, with a 5 day window | a serious miss goes from {pct(lag["4"]["material_miss"], 0)} to {pct(lag["5"]["material_miss"], 0)} |
| Cash raised from 0% to 80% of the reserve | the chance of any miss barely moves, {pct(c["0%"]["any_miss"])} to {pct(c["80%"]["any_miss"])}, but its size falls from {pct(c["0%"]["miss_size"])} to {pct(c["80%"]["miss_size"])} of all coins |
| Reserve raised from 100% to 105% of par | a serious miss goes from {pct(b["0%"]["material_miss"])} to {pct(b["5%"]["material_miss"])} |
| USDC on 11 March 2023, average price {d1["mean"]:.3f} | the market was pricing a loss of about {pct(d1["implied_loss"], 0)} on the Silicon Valley Bank deposit |"""
    readme = (ROOT / "docs/research.md").read_text()
    start, end = "<!-- study -->\n", "<!-- /study -->"
    head, rest = readme.split(start)
    (ROOT / "docs/research.md").write_text(head + start + block + "\n" + end + rest.split(end)[1])
    (ROOT / "docs/results.json").write_text(json.dumps(R, indent=1))
    print(text)


if __name__ == "__main__":
    main()
