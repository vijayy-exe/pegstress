"""The short note: the question, the answer, and the evidence, from committed results.

    python bench/note.py        # writes docs/note.md and docs/note_merge.png

Reads only the JSON written by the other generators, so it runs in seconds and every
number in the note traces to them. Each claim is asserted where it is made.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "docs"


def load(name):
    return json.loads((D / name).read_text())


def p(x, d=1):
    return f"{100 * x:.{d}f}%"


def figure(cal):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    order = ["same block", "1 minute", "10 minutes", "60 minutes"]
    fig, ax = plt.subplots(figsize=(6.5, 3.4), dpi=150)
    for period, (mk, ls) in zip(["calm A", "stress"], [("o", "-"), ("s", "--")]):
        m = cal["clustering"][period]["merges"]
        ax.plot(range(4), [m[k][1] for k in order], marker=mk, linestyle=ls, color="black",
                label={"calm A": "calm, Jan to Apr 2022", "stress": "March 2023"}[period])
    ax.set_xticks(range(4))
    ax.set_xticklabels([f"merged within\n{k}" if k != "same block" else "same block\nmerged"
                        for k in order], fontsize=8)
    ax.set_ylabel("branching ratio\n(share of requests set off by others)", fontsize=8)
    ax.set_ylim(0, 1)
    ax.grid(True, color="0.85")
    ax.legend(frameon=False, fontsize=8)
    ax.set_title("Clustering in USDC burns fades once one payout's transfers are merged",
                 fontsize=9)
    fig.tight_layout()
    fig.savefig(D / "note_merge.png")


def main():
    cal, est, ans, rep = (load("calibration_v2.json"), load("estimator_check.json"),
                          load("answer.json"), load("replays.json"))
    est = [e for e in est if "case" in e]   # the last entry is the run time
    data, clus, hourly = cal["data"], cal["clustering"], cal["hourly"]
    by = {(r["reserve"], r["scale"]): r for r in ans["main"]}
    est_by = {e["case"]: e for e in est}
    ev = {e["name"].split(",")[0]: e for e in rep["events"]}
    figure(cal)

    # Claims, each checked against the numbers it quotes.
    liquid = [by[(n, k)] for n in ("bills_and_deposits", "busd_dec2022") for k in (1, 2, 3)]
    assert max(max(r["p95"], r["averaged"]) for r in liquid) < 0.005
    f1, f2, f3 = (by[("usdc_jan2023", k)] for k in (1, 2, 3))
    cap = ans["frozen_cap"]
    top_draw = max(d for k in (1, 2, 3) for d in by[("usdc_jan2023", k)]["draws"] if d < 1)
    n2 = by[("with_two_year_notes", 2)]
    calib = load("calibration_v2.json")["hourly"]["whole"]
    assert f1["averaged_n08"] < 0.005 and n2["averaged_imp5"] < n2["averaged"]
    assert f1["buffer"] < 0.005 < f3["buffer"] <= cap + 0.01
    assert f1["averaged"] > 0.05 and f1["share_over_1pt"] > 0.1
    notes = [by[("with_two_year_notes", k)] for k in (1, 2, 3)]
    assert max(r["buffer"] for r in notes) < 0.005 < max(r["averaged"] for r in notes)
    draws = len(f1["draws"])
    full1 = sum(d >= cap - 0.005 for d in f1["draws"]) / draws
    hz = {(r["reserve"], r["horizon"]): r for r in ans["horizon"]}
    h_long = max(r["horizon"] for r in ans["horizon"])
    fl = hz[("usdc_jan2023", h_long)]
    assert fl["buffer"] > 0.05
    raw = [v["n"] for v in clus.values()]
    assert len(raw) == 6 and min(raw) > 0.75
    hs, hw = hourly["stress"], hourly["whole"]
    assert hs["lo"] < 0.05 and hs["hi"] >= 0.95 - 1e-9
    # Both models fail the time rescaling test: the 5% critical value of the
    # Kolmogorov distance is about 1.36 / sqrt(events).
    crit = 1.36 / hw["events"] ** 0.5
    assert hw["ks_hawkes"] > 2 * crit and hw["ks_poisson"] > 2 * crit
    real5 = est_by["Hawkes n 0.5, real size"]
    real0 = est_by["Poisson, real size"]
    known = est_by["Hawkes n 0.5, real size, true background known"]
    assert real5["mean_n"] < 0.35 and real5["coverage"] < 0.8
    flat = next(e for e in est if "flat" in e["case"].lower())
    bh = est_by["Hawkes n 0.5, drifting, batched hourly"]
    b6 = est_by["Hawkes n 0.5, drifting, batched 6 hourly"]
    assert bh["mean_n"] < 0.35 and b6["mean_n"] < 0.1
    worst = max(abs(est_by[k]["bias"]) for k in ("Hawkes n 0.3, constant", "Hawkes n 0.6, constant"))
    assert worst < 0.05
    assert flat["mean_n"] > 0.5
    wk = ans["weekend"]
    assert wk["base"] > 0.9 and wk["no_weekends"] < 0.01
    contest = {k: sum(e[k] == "right" for e in rep["events"]) for k in ("model", "a", "b", "c")}
    assert contest["b"] >= contest["model"]
    rare = [r for c in ans["rare"]["cases"] for r in c["rows"] if r["usable"]]
    best_ratio = max(r["variance_ratio"] for r in rare)
    times = [r["time_ratio"] for c in ans["rare"]["cases"] for r in c["rows"]]
    # Importance sampling pays only where the variance saved beats the extra time a path.
    assert all(r["variance_ratio"] < r["time_ratio"] for c in ans["rare"]["cases"]
               for r in c["rows"] if r["usable"])
    ver = ans["verdicts"]
    tot = ans["sobol"]["usdc_jan2023"]["total"]
    names = ["clustering", "pace", "decay", "sizes", "haircut", "impact", "impact memory",
             "start day"]
    top = names[max(range(len(tot)), key=lambda i: tot[i])]
    tot_n = ans["sobol"]["with_two_year_notes"]["total"]
    top_n = names[max(range(len(tot_n)), key=lambda i: tot_n[i])]

    L = f"""# How much buffer keeps a stablecoin paying on time?

A note on pegstress 0.2.0. Generated by `bench/note.py` from the committed results;
every figure here is asserted against them. A model output under stated assumptions,
not an assessment of any issuer, and not endorsed by MAS or anyone else.

## The question and the short answer

For a given reserve, how much buffer above par keeps a serious missed deadline below
1% likely? A serious miss is more than 1% of all coins unpaid when the deadline
passes. The deadline is five business days, from the MAS framework of 15 Aug 2023.

Each answer comes two ways: at the calibrated inputs, and averaged over the inputs that
could not be pinned down. The averaged one keeps the chance, averaged over assumed
ranges and shapes for those inputs, at or below 1%.

For reserves of cash, overnight repo and short Treasury bills the answer is no
buffer both ways, at up to three times the pace of USDC redemptions in March 2023. For
the USDC reserve of 31 Jan 2023 with its 7.8% deposit at Silicon Valley Bank treated as
frozen, the calibrated answer at that pace is {p(f1['buffer'], 2)}, but averaged it is
{p(f1['averaged'], 2)}: {p(f1['share_over_1pt'], 0)} of input draws need more than 1 point
and {p(full1, 0)} the full amount. At twice and three times the pace the calibrated answer
is {p(f2['buffer'], 2)} and {p(f3['buffer'], 2)}, and the averaged one {p(f2['averaged'], 2)}
and {p(f3['averaged'], 2)}.
The floor of the high answers is {p(cap, 2)}: there the reserve that can be reached
covers 99% of coins, so once selling costs are met no run leaves more than 1% unpaid.
Selling costs take draws up to {p(top_draw, 2)}. With 40% in two year notes at an assumed
2% loss on sale, the calibrated answer is no buffer, but averaged it is
{', '.join(p(r['averaged'], 2) for r in notes)} at one, two and three times the pace.

Two of these averages depend on where a range ends. At the March 2023 pace the frozen
reserve's {p(f1['averaged'], 2)} is near the edge: keeping only draws with a branching
ratio at or below 0.8, a cut chosen after looking, gives {p(f1['averaged_n08'], 2)}, with
a chance at par of {p(f1['n08_at_par'], 2)}. The whole period hourly fit put the ratio
at {calib['n']:.2f}, but the March events alone cannot tell. For two year notes at twice
the pace the {p(n2['averaged'], 2)} grows with the top of the price impact range; capped
at five times its calibrated value it is {p(n2['averaged_imp5'], 2)}. Resampling the 100 draws, the
frozen reserve's averaged answer at that pace could be anywhere from
{p(f1['averaged_boot'][0], 2)} to {p(f1['averaged_boot'][1], 2)}.

So for these reserves the buffer is set by what can be lost or locked past the
deadline and by how much of the float runs. Whether clustering matters could not be
settled from the data.

![Buffer by reserve and run size](answer.png)

## The data

The run is fitted to USDC burns on Ethereum from 1 Jan 2022 to 30 Jun 2023, read from
public nodes: {data['burns']:,} burns with time, amount and burner. Burns by the cross
chain transfer contract ({data['cctp_burns']} burns) are kept apart, because they move
coins between chains rather than redeem them. Daily net issuance on Ethereum
correlates {data['corr']:.2f} with the published all chain supply series once that series
is moved one day earlier, and {data['corr_same_date']:.2f} date for date; the published
series is stamped a day late, which version 1 did not know. A burn is not a holder's
request: it is the issuer's settlement of one, and one payout can be many burns.

## Clustering: not identified

Each request can set off others in a Hawkes process; the branching ratio is the share
of requests set off by earlier ones. The fit uses a weekly, hour of day and day of week
background, so that drift is not read as clustering, and stochastic declustering. On
simulated data with known answers it recovers ratios of 0.3 and 0.6 with a mean error of
at most {worst:.3f}, and finds none in a drifting Poisson series (mean {est_by['Poisson, drifting rate']['mean_n']:.3f}).
Fitting a flat background to that drifting series gives {flat['mean_n']:.2f}: the version
1 mistake of reading drift as clustering, reproduced on purpose.

On raw burns the ratio is between {min(raw):.2f} and {max(raw):.2f} in all six periods
fitted. Most of that reflects how payouts are executed rather than how holders behave:
the ratio falls as burns close in time are merged, in calm and stressed months alike.

![Clustering against merging](note_merge.png)

Merged into events within 60 minutes, March 2023 has {hs['events']} events and a ratio of
{hs['n']:.2f}, with a 95% interval of {hs['lo']:.2f} to {hs['hi']:.2f} or more; the
interval is cut at the top of the grid. That fit cannot be read as weak clustering. On
simulated data of the same size, with the background shape fitted to March 2023 and a
true ratio of 0.5, the same estimator reads {real5['mean_n']:.2f} on average, and its
interval holds the truth in {p(real5['coverage'], 0)} of runs; with no clustering it reads
{real0['mean_n']:.3f}. Given the true background it reads {known['mean_n']:.2f}, so the
flexible background soaks up much of the clustering in so few events. Batching makes it
worse: on larger simulated samples with a true ratio of 0.5, hourly batching reads
{bh['mean_n']:.2f} and six hourly {b6['mean_n']:.2f}, and merging burns is a kind of
batching. The time rescaling test does not help choose: over the whole period both
Poisson and Hawkes fail it badly (distances {hw['ks_poisson']:.3f} and
{hw['ks_hawkes']:.3f} on {hw['events']:,} events, against a 5% critical value near
{crit:.3f}). Merging leaves no gap under an hour, which neither model can produce.

So the scenario keeps the fitted {hs['n']:.2f} only as a central value and the answer is
averaged over 0 to 0.95. Clustering over days, which a five day deadline would care
about, was not measured.

## The model

Requests arrive by the fitted process, with sizes resampled from the {hs['events']}
observed March 2023 events. The largest is {p(hs['share_max'], 2)} of supply, and nothing
larger can be drawn. Cash pays the oldest request first. Other assets are sold cheapest
first, at a haircut and a price impact growing with the square root of the share sold,
and settle a set number of business days later. Price pressure from a sale can linger
with a half life; zero, the version 1 behaviour, remains the default. Bill haircuts come
from published spreads with a stress multiple; impact and its memory are assumptions
(`docs/selling_costs.md`). The buffer is found by running a grid of reserve levels on
the same paths and reading off where the chance of a serious miss crosses 1%.

## How sure

Two kinds of uncertainty are kept apart. Simulation error is small, but for the frozen
deposit the chance jumps from about 10% to zero within a fraction of a point, so the
real precision is the search step, {100 * f2['resolution']:.3f} percentage points, not the bootstrap
interval. Inputs that could not be pinned down are drawn from stated ranges,
{draws} times; the averaged answers above come from those draws. For the frozen deposit
they split: draws need either almost nothing or about {p(cap, 1)}. A Sobol analysis of the
buffer ranks the inputs: for the frozen deposit {top} has the largest total effect, and
for the notes {top_n}. With 48 rows of a jumping output the indices are a ranking, not
shares.

**The run length decides the frozen answer.** Every result uses a 30 day run, a choice
no data fixes. At the March 2023 pace for {h_long} days instead of 30, the frozen deposit
needs {p(fl['buffer'], 2)}. For a reserve with locked assets the answer is a sum, total
demand against what can be reached, more than a matter of timing.

**One business day defeats any buffer held in the same mix**, under a rule that sells
only to meet requests already made. A request made at the weekend falls due on Monday,
but a sale starts Monday and bills settle Tuesday. On the cash and bills reserve
{p(wk['base'])} of runs then miss seriously, against {p(wk['no_weekends'])} with no
weekends. An issuer that sold on Friday to hold weekend cash would do better; that is
not modelled.

Importance sampling, which raises every intensity and reweights each path by its exact
likelihood ratio, showed no detectable bias wherever its weights passed checks. It cut the variance
per path by at most {best_ratio:.1f} times, while each path cost {min(times):.1f} to
{max(times):.1f} times as much, mostly from a second pass to compute the weights. Sizes,
which drive the misses, were not tilted. Plain simulation is kept.

## Replays, and a simpler answer that did as well

Before any replay, `docs/predictions.md` fixed the inputs, the method and what would
count as failing. USDC in March 2023 is fitted data, so agreement there is weak; BUSD in
February 2023 is held out; Silicon Valley Bank is the case the model should call a
failure. USDT in May 2022 was left out because its pre run line items could not be
sourced. The replay finds no serious miss for USDC or BUSD and {p(ev['Silicon Valley Bank']['replay_late'])}
of deposits unpaid past one business day for the bank; the model is right on
{contest['model']} of 3. Liquid cover, cash plus assets that settle in time after their
haircut, divided by the run, is right on {contest['b']} of 3 with one division. The model
without clustering is right on {contest['c']}. Three events prove little, and a bank is
not a stablecoin: it lends, can borrow from a central bank, and owes deposits on demand.

## What is left of version 1

Version 1 had no data. Rerun on calibrated arrivals, sizes and bill costs, its findings
fare as follows: clustering raising the miss chance at matched demand,
{ver['clustering']}, but only at a branching ratio of 0.8 that the data do not support;
a fixed schedule hiding the risk, {ver['schedule']}; the settlement cliff,
{ver['settlement']}; more cash shrinking the miss more than its chance, {ver['cash']};
a 5% buffer removing most misses, {ver['reserve']}. Version 1's headline, that clustering
drives misses, is withdrawn as a claim about real runs.

## Limits

One month of one coin's redemptions, scaled; a 30 day run and a 60 minute merge of
burns, both choices; selling costs under stress assumed; clustering not identified;
cheapest first sales that ignore deadlines and never sell ahead; one issuer, no
contagion, no new issuance and no borrowing. Prior work covers much of this ground:
mlassst/stablecoin-depeg-risk models Hawkes redemptions and USDC in 2023, and PegGuard
models panic feedback and checks reserves against MAS and other rules, and already
replays the same four events from public disclosures. This note adds the fit to individual burns, a test
showing that clustering is not identified at this sample size, the buffer with its
range, and replays scored by a rule fixed in advance against simpler answers.
"""
    (D / "note.md").write_text(L)


if __name__ == "__main__":
    main()
