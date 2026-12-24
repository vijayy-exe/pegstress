"""Replays of real runs, scored by the rules fixed in docs/predictions.md.

    python bench/replay.py      # writes docs/replays.md and docs/replays.json

The inputs, method and failure rule are those of docs/predictions.md, committed before
this script existed. Anything this script had to decide that the predictions did not
fix is listed under "Choices the predictions left open" in the output.
"""

from __future__ import annotations

import csv
import json
import os
import time
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import yaml

from pegstress import _core as core
from pegstress import frontier as F
from pegstress.config import parse_scenario

ROOT = Path(__file__).resolve().parents[1]
CAL = ROOT / "scenarios" / "calibrated.yaml"
THREADS = min(8, os.cpu_count() or 4)
PATHS = 20_000
SEED = 20261224
SERIOUS = 0.01

# Selling costs from scenarios/calibrated.yaml by asset type.
BILL = dict(haircut=0.0001, lag_days=1, impact_k=0.0016)


def supply_falls(first: date, last: date, shift: int = 0) -> list[float]:
    """Daily fall in all chain USDC supply, in dollars, negatives as zero. shift=1 reads
    each day's fall from the next row, which corrects the one day late stamping found in
    docs/data.md."""
    rows = {}
    with open(ROOT / "data" / "external" / "usdc_supply_daily.csv") as f:
        for r in csv.DictReader(f):
            rows[date.fromisoformat(r["date"])] = float(r["value"]) * 1e9
    out, d = [], first
    while d <= last:
        a, b = d + timedelta(days=shift - 1), d + timedelta(days=shift)
        out.append(max(0.0, rows[a] - rows[b]))
        d += timedelta(days=1)
    return out


def event(name, circulation, buckets, start, window, run):
    total = sum(b["amount"] for b in buckets)
    raw = yaml.safe_load(CAL.read_text())
    raw["meta"]["name"] = name
    raw["issuer"]["circulation"] = circulation
    raw["regulatory"] = {"min_reserve_ratio": total / circulation,
                         "redemption_window_days": window}
    raw["calendar"] = {"business_days": True, "start_weekday": start}
    raw["reserve"] = [dict({k: v for k, v in b.items() if k != "amount"},
                           weight=b["amount"] / total) for b in buckets]
    raw["simulation"]["horizon_days"] = len(run)
    raw["simulation"]["paths"] = PATHS
    sim = parse_scenario(raw, source=CAL)
    # Observed event shares of supply, applied to this issuer's float.
    sim = replace(sim, size_samples=tuple(x * circulation / 1e9 for x in sim.size_samples))
    sim = F.with_demand_fraction(sim, sum(run) / circulation)
    replay = replace(sim, arrival_model="schedule", baseline_intensity=0.0, excitation=0.0,
                     schedule_amounts=tuple(run), paths=1)
    # Matched on expected demand over this horizon, not on the long run rate, which
    # for a short Hawkes run differs.
    flat = F.with_demand_fraction(replace(sim, excitation=0.0), sum(run) / circulation)
    return dict(name=name, circulation=circulation, buckets=buckets, start=start,
                window=window, run=list(run), replay=replay, sim=sim, flat=flat)


def late(s, paths):
    a = core.run_paths_arrays(s.to_core(paths=paths, threads=THREADS))
    return a["peak_overdue"] / s.circulation


def score(e):
    r = float(late(e["replay"], 1)[0])
    p = float((late(e["sim"], PATHS) > SERIOUS).mean())
    p0 = float((late(e["flat"], PATHS) > SERIOUS).mean())
    # (b) Cash plus every asset that settles inside the window, after its haircut,
    # over the observed run.
    liquid = sum(b["amount"] * (1 - b["haircut"]) for b in e["buckets"]
                 if b["lag_days"] <= e["window"])
    cover = liquid / sum(e["run"])
    return dict(replay_late=r, replay_miss=r > SERIOUS, sim_chance=p, flat_chance=p0,
                cover=cover, demand=float(F.expected_demand_fraction(e["sim"])),
                observed=sum(e["run"]) / e["circulation"])


def verdict(miss_happened: bool, predicts_miss: bool) -> str:
    return "right" if predicts_miss == miss_happened else "wrong"


def events():
    usdc_buckets = [
        dict(name="reserve_fund", **{"class": "mas_bill"}, amount=33_662_183_796, **BILL),
        dict(name="bank_cash", **{"class": "bank_deposit"}, amount=8_673_550_278 - 3_300_000_000,
             haircut=0.0, lag_days=0, impact_k=0.0),
        # Frozen throughout: it cannot be paid out inside any window here.
        dict(name="svb_deposit", **{"class": "bank_deposit"}, amount=3_300_000_000,
             haircut=0.99, lag_days=60, impact_k=0.0),
    ]
    first, last = date(2023, 3, 11), date(2023, 3, 24)
    usdc = event("USDC, March 2023 (the month the model was fitted to)", 42_288_053_870, usdc_buckets, "saturday", 5,
                 supply_falls(first, last))
    usdc_fix = event("USDC, March 2023, dates corrected", 42_288_053_870, usdc_buckets,
                     "saturday", 5, supply_falls(first, last, shift=1))
    busd_run = [2.8e9 / 6] * 6 + [(5_343_933_013 - 2.8e9) / 9] * 9
    busd = event("BUSD, February 2023 (not used in fitting)", 16_715_680_443.70, [
        dict(name="bills", **{"class": "mas_bill"}, amount=3_888_435_500, **BILL),
        dict(name="reverse_repo", **{"class": "cash"}, amount=12_576_600_064, haircut=0.0,
             lag_days=1, impact_k=0.0),
        dict(name="cash", **{"class": "cash"}, amount=582_836_893, haircut=0.0, lag_days=0,
             impact_k=0.0),
    ], "monday", 5, busd_run)
    htm_cut = 1 - 76_169 / 91_327
    svb = event("Silicon Valley Bank, March 2023 (not used in fitting; a bank, the failure case)", 173_109e6, [
        dict(name="cash", **{"class": "cash"}, amount=13_803e6, haircut=0.0, lag_days=0,
             impact_k=0.0),
        dict(name="available_for_sale", **{"class": "mas_bill"}, amount=26_069e6, **BILL),
        dict(name="held_to_maturity", **{"class": "sgs"}, amount=91_327e6, haircut=htm_cut,
             lag_days=1, impact_k=BILL["impact_k"]),
    ], "thursday", 1, [40e9, 100e9])
    return [(usdc, False), (busd, False), (svb, True)], usdc_fix


def money(x):
    return f"{x / 1e9:,.2f} billion"


def main():
    started = time.time()
    scored, fix = events()
    out, L = [], []
    for e, miss in scored:
        s = score(e)
        s.update(name=e["name"], miss_happened=miss,
                 model=verdict(miss, s["replay_miss"] or s["sim_chance"] >= 0.5)
                 if not miss else verdict(miss, s["replay_miss"] and s["sim_chance"] >= 0.5),
                 a=verdict(miss, False), b=verdict(miss, s["cover"] < 1),
                 c=verdict(miss, s["flat_chance"] >= 0.5))
        out.append(s)
        print(s, flush=True)
    sf = score(fix)
    sf["name"] = fix["name"]
    print(sf, flush=True)

    by = {s["name"].split(",")[0]: s for s in out}
    # Claims, asserted where they are made.
    model_right = sum(s["model"] == "right" for s in out)
    simple = {k: sum(s[k] == "right" for s in out) for k in "abc"}
    as_good = [k for k in "abc" if simple[k] >= model_right]
    names = {"a": "(a) everyone is paid", "b": "(b) liquid cover", "c": "(c) no clustering"}
    same_fix = (sf["replay_late"] > SERIOUS) == by["USDC"]["replay_miss"]

    L = ["# Replays of real runs", "",
         f"Generated by `bench/replay.py` on {time.strftime('%Y-%m-%d')}. The inputs, method "
         "and failure rule were fixed in `docs/predictions.md` before this script existed. "
         f"{PATHS:,} paths, seed {SEED}.", "",
         "**Three events prove little.** Every outcome was public before the predictions "
         "were written. A bank is not a stablecoin: it lends, it can borrow from a central "
         "bank, and its deposits have no five day window. None of this assesses any issuer.",
         "",
         "**Prior work replays the same events.** PegGuard "
         "(<https://github.com/madhupolluru/IS4228-TeamBulge-PegGuard>, `pegguard/backtest.py`) "
         "replays USDT May 2022, USDC March 2023, Silicon Valley Bank and BUSD February 2023 "
         "from public disclosures (for BUSD a June 2022 breakdown, for USDC a "
         "reconstruction around the SVB figure), using the same SVB sources, and scores "
         "agreement with what happened. Nothing here is copied from it; it has no licence. "
         "What this file adds is a failure rule and inputs fixed in advance, and the contest "
         "with simpler answers.",
         "", "## Results", "",
         "| event | run, share of float | replay: unpaid past deadline | simulated chance of a "
         "serious miss | liquid cover | outcome | model |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for s in out:
        L.append(f"| {s['name']} | {s['observed']:.1%} | {s['replay_late']:.2%} | "
                 f"{s['sim_chance']:.2%} | {s['cover']:.2f} | "
                 f"{'serious miss' if s['miss_happened'] else 'everyone paid'} | {s['model']} |")
    L += ["", f"The model is right on {model_right} of {len(out)} events by the rule fixed in "
          "advance.", "",
          "## The contest", "",
          "| event | model | (a) everyone is paid | (b) liquid cover below one | (c) no clustering |",
          "| --- | --- | --- | --- | --- |"]
    for s in out:
        L.append(f"| {s['name']} | {s['model']} | {s['a']} | {s['b']} | {s['c']} "
                 f"({s['flat_chance']:.2%}) |")
    L += ["", f"Right out of {len(out)}: model {model_right}, (a) {simple['a']}, (b) "
          f"{simple['b']}, (c) {simple['c']}.", "",
          ("**A simpler answer did as well.** " + ", ".join(names[k] for k in as_good)
           + f" scored at least as many as the model. Liquid cover is one division. On these "
           f"events the simulation adds nothing to the yes or no. What it adds is the size of "
           f"a shortfall, a chance for runs not yet seen, and the cost of selling, none of "
           f"which these events test." if as_good else
           "No simpler answer scored as many as the model."), ""]
    L += ["## Dates corrected", "",
          "`docs/data.md` found the supply series stamped one day late. The predictions "
          "fixed the series as it was. The same replay with each day's fall moved one day "
          "earlier:", "",
          f"Unpaid past deadline {sf['replay_late']:.2%}; simulated chance {sf['sim_chance']:.2%}; "
          f"liquid cover {sf['cover']:.2f}. " + ("The replay verdict does not change." if same_fix
          else "The replay verdict changes."), ""]
    L += ["## Choices the predictions left open", "",
          "- The replay horizon is the length of the run. Arrivals stop there and each path "
          "runs on for one window, so late requests are still judged.",
          "- The simulated run keeps the fitted branching ratio of 0.15 and decay, and scales "
          "the baseline so expected demand over the run equals the observed total. Request "
          "sizes are the observed March 2023 shares of supply, applied to each issuer's float.",
          "- Held to maturity securities use the bill price impact; the predictions name only "
          "their haircut.",
          ""]
    L += ["## Inputs", ""]
    for e, _ in scored:
        L.append(f"**{e['name']}**. Float {money(e['circulation'])}; window {e['window']} "
                 f"business day{'s' if e['window'] > 1 else ''}; day one a {e['start']}.")
        L.append("")
        for b in e["buckets"]:
            L.append(f"- {b['name']}: {money(b['amount'])}, haircut {b['haircut']:.4f}, "
                     f"settles in {b['lag_days']} days")
        L.append(f"- Run: {', '.join(f'{x / 1e9:.2f}' for x in e['run'])} billion a day, "
                 f"{money(sum(e['run']))} in all.")
        L.append("")
    L.append("One correction to a source line in `docs/predictions.md`, which is not "
             "edited: the BUSD December 2022 report is at "
             "<http://web.archive.org/web/20230209233119id_/https://paxos.com/wp-content/"
             "uploads/2023/01/BUSD-December-Report-Fully-Executed.pdf>, captured on 9 Feb "
             "2023. The 13 Feb 2023 address given there redirects to it. The figures are "
             "unchanged.")
    L.append("")
    L.append(f"Sources for every input are in `docs/predictions.md`. Ran in "
             f"{time.time() - started:.1f} seconds.")
    (ROOT / "docs" / "replays.md").write_text("\n".join(L) + "\n")
    (ROOT / "docs" / "replays.json").write_text(
        json.dumps(dict(events=out, dates_corrected=sf), indent=1, default=float) + "\n")


if __name__ == "__main__":
    main()
