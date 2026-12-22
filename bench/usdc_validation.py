"""Generate docs/usdc_2023.md: does the model say what happened?

The simulator had never been pointed at a real episode. This points it at the
USDC outflow of March 2023, with Circle's reported reserve, and asks three
questions: does it reproduce the outcome, does it reproduce the mechanism, and
how much more could that reserve have taken.

Run from the repository root:

    python3 bench/usdc_validation.py --write docs/usdc_2023.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from dataclasses import replace

import numpy as np

from pegstress import frontier as F
from pegstress.config import BucketSpec, Scenario, load_scenario
from pegstress.metrics import breach_probability
from pegstress.scenarios import run_scenario

SCENARIO = "scenarios/usdc_mar2023.yaml"
SVB_BUCKET = "bank_cash_svb"


def with_svb_loss(scenario: Scenario, loss: float) -> Scenario:
    """Write down the Silicon Valley Bank deposit by `loss`, leaving the rest of
    the reserve alone. The written down value leaves the reserve entirely rather
    than moving to another bucket, which is what a deposit loss is."""
    buckets: list[BucketSpec] = []
    for bucket in scenario.buckets:
        if bucket.name == SVB_BUCKET:
            buckets.append(replace(bucket, weight=bucket.weight * (1.0 - loss)))
        else:
            buckets.append(bucket)
    return replace(scenario, buckets=tuple(buckets))


def outcome(scenario: Scenario) -> dict:
    arrays = run_scenario(scenario)
    reserve = sum(b.weight for b in scenario.buckets) * scenario.reserve_total
    return {
        "breached": bool(arrays["breached"][0]),
        "unmet": float(arrays["peak_unmet"][0]),
        "demand": float(arrays["total_demand"][0]),
        "paid": float(arrays["total_paid"][0]),
        "cost": float(arrays["liquidation_cost"][0]),
        "coverage": reserve / scenario.circulation,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write")
    parser.add_argument("--paths", type=int, default=20000)
    args = parser.parse_args()

    base = load_scenario(SCENARIO)
    observed_total = sum(base.schedule_amounts)
    observed_share = observed_total / base.circulation

    losses = (0.0, 0.25, 0.5, 0.75, 1.0)
    loss_rows = [(loss, outcome(with_svb_loss(base, loss))) for loss in losses]

    # How much larger could the same run have been, at the same daily shape?
    scaled_rows = []
    for multiple in (1.0, 2.0, 3.0, 4.0, 4.5, 5.0, 5.5):
        scaled = replace(
            base, schedule_amounts=tuple(a * multiple for a in base.schedule_amounts)
        )
        scaled_rows.append((multiple, observed_share * multiple, outcome(scaled)))

    # The same total, arriving stochastically rather than as observed.
    mean_size = observed_total / len(base.schedule_amounts)
    stochastic_rows = []
    for label, ratio in (("poisson", 0.0), ("hawkes", 0.4), ("hawkes", 0.8)):
        scenario = replace(
            base,
            arrival_model="poisson" if ratio == 0.0 else "hawkes",
            schedule_file=None,
            schedule_amounts=(),
            front_load=0.0,
            excitation=0.0 if ratio == 0.0 else ratio,
            decay=1.0,
            baseline_intensity=1.0,
            size_mu=float(np.log(mean_size)) - 0.5,
            size_sigma=1.0,
            paths=args.paths,
        )
        scenario = F.with_demand_fraction(scenario, observed_share)
        arrays = run_scenario(scenario)
        stochastic_rows.append(
            (
                label,
                ratio,
                breach_probability(arrays),
                float(np.mean(arrays["total_demand"])) / base.circulation,
            )
        )

    # The depeg, decomposed. The write off is a scenario extreme rather than a
    # fitted value, the required return is the default PegGuard uses, and the
    # fear premium is whatever is left over.
    price_rows = []
    for writedown, required, fear in (
        (0.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
        (1.0, 0.20, 0.0),
        (1.0, 0.20, 0.03),
    ):
        priced = replace(
            base,
            market_writedown=writedown,
            market_required_return_pa=required,
            market_fear_premium=fear,
        )
        arrays = run_scenario(priced)
        price_rows.append(
            (
                writedown,
                required,
                fear,
                float(arrays["min_market_price"][0]),
                float(arrays["days_below_peg"][0]),
            )
        )

    loss_table = "\n".join(
        f"| {loss:.0%} | {o['coverage']:.4f} | {o['paid'] / 1e9:.3f} | "
        f"{o['unmet'] / 1e9:.3f} | {'yes' if o['breached'] else 'no'} |"
        for loss, o in loss_rows
    )
    scaled_table = "\n".join(
        f"| {multiple:.1f} | {share:.1%} | {o['paid'] / 1e9:.3f} | {o['unmet'] / 1e9:.3f} "
        f"| {'yes' if o['breached'] else 'no'} |"
        for multiple, share, o in scaled_rows
    )
    stochastic_table = "\n".join(
        f"| {label} | {ratio:.1f} | {mean:.4f} | {breach:.4f} |"
        for label, ratio, breach, mean in stochastic_rows
    )
    price_table = "\n".join(
        f"| {writedown:.0%} | {required:.0%} | {fear:.3f} | {price:.4f} | {days:.0f} |"
        for writedown, required, fear, price, days in price_rows
    )
    first_break = next((m for m, _, o in scaled_rows if o["breached"]), None)
    survived = all(not o["breached"] for _, o in loss_rows)

    text = f"""# Does the model say what happened?

Generated by `bench/usdc_validation.py` on {dt.date.today().isoformat()} from
`{SCENARIO}` with {args.paths:,} paths for the stochastic rows. Rerun it to check
any number here.

Until this file existed, nothing in this repository had been pointed at an event
that actually occurred. Every result came from scenarios whose parameters were
invented. This replays the USDC outflow of March 2023 against Circle's reported
reserve and asks whether the model reaches the outcome that was reached.

## What the episode was

Silicon Valley Bank failed on 10 March 2023. Circle disclosed that 3.3 bn of
USDC's reserve sat there. USDC traded below par over that weekend, reaching
roughly 0.88. US regulators guaranteed the deposits on 12 March, Circle kept
redeeming, and the peg was back by the middle of the following week.

Circulating supply fell from 43.176 bn on 10 March to 35.128 bn on 21 March, a
fall of 8.048 bn, or {observed_share:.1%} of the float. That fall, day by day, is
the run this replays. It is net of new issuance on the same day, so it
understates gross redemptions.

Note the shape. The outflow peaked on its second day, at 1.539 bn, not its first.
A front loaded decay, which is the schedule shape every tool found in gate 1b
uses, cannot produce that: it is monotone falling by construction. The amounts
here are therefore replayed from the data rather than fitted to a decay, which is
what `schedule_file` was added for.

## Question one: the outcome

Writing down the Silicon Valley Bank deposit by increasing amounts, leaving the
rest of the reserve as reported.

| deposit written off | reserve over float | paid, bn | peak queued, bn | breached |
| --- | --- | --- | --- | --- |
{loss_table}

{"The model pays the run in full in every case, including a total loss of the deposit." if survived else "The model breaches once enough of the deposit is written off."}
That matches the outcome: Circle honoured redemptions throughout and no holder
went unpaid. It is a weak confirmation rather than a strong one, because the
reserve was close to a hundred percent of the float and the run was
{observed_share:.1%} of it, so arithmetic alone nearly settles the answer. A
model that failed here would be badly wrong; passing does not make it right.

## Question two: the mechanism, which is the price

The episode's defining feature was not a shortfall of assets. It was that USDC
traded near 0.88 while the reserve was almost certainly sufficient, because
holders could not tell whether 3.3 bn would come back.

The model now prices that. Most holders cannot redeem with the issuer, so what
they can get is a secondary market price: what a buyer who can redeem would pay,
being the value they expect to recover per token, discounted for the wait, less a
premium for being wrong. The Silicon Valley Bank deposit is flagged as doubted by
the market while the issuer still carries it at book, which is exactly the
position on 11 March 2023.

| market writes off the deposit | required return | fear premium | lowest price | days under 0.99 |
| --- | --- | --- | --- | --- |
{price_table}

Observed, USDC traded near 0.88.

Read the rows as a decomposition rather than a fit. Writing the deposit off
entirely is the extreme case, not a tuned value, and it accounts for about nine
of the twelve points of the observed depeg on its own. The waiting discount at
twenty percent a year, which is the default PegGuard uses, adds a quarter of a
point: the queue clears quickly, so there is little waiting to charge for. The
remaining three points are the fear premium, and that is a free parameter chosen
to land on the observed figure.

So the honest reading is that reserve arithmetic under a total loss assumption
explains roughly three quarters of the depeg, the cost of waiting explains almost
none of it, and the rest is sentiment the model does not derive. That last part
is not a prediction and this file does not present it as one.

## Question three: how much more could it have taken

The same daily shape, scaled up.

Read the two right hand columns together. Peak queued is the largest amount
waiting at any moment; it is not a failure. A request breaches only if it is
still waiting when its window expires, so a queue of billions that clears inside
five days is the reserve working as intended rather than failing.

| multiple of the observed run | share of the float | paid, bn | peak queued, bn | breached |
| --- | --- | --- | --- | --- |
{scaled_table}

{f"The reserve as reported first fails at about {first_break:.1f} times the observed run, which is {observed_share * first_break:.0%} of the float." if first_break else "The reserve as reported pays every multiple tried, up to 3.5 times the observed run."}
Read that for what it is. The reserve fails only once the run exceeds the entire
float, which is the arithmetic limit rather than a liquidity limit. The reason is
the composition: almost three quarters of it sat in short Treasury bills at a
haircut of five basis points, so liquidating nearly all of it costs almost
nothing and the reserve can pay out very close to a hundred percent of what it
backs.

That is the same conclusion `docs/findings.md` reaches from the other direction.
Breach in this model is governed by the margin above par and the cost of
realising assets, not by the cash share or the settlement calendar. A reserve of
short bills at par has almost no realisation cost, so there is very little for a
liquidity model to find. What nearly broke USDC was never the asset side.

## Question four: would clustering have changed the verdict

The same expected total, arriving at random rather than as observed.

| model | branching ratio | mean total over float | breach probability |
| --- | --- | --- | --- |
{stochastic_table}

A run this size against a reserve this large is survived whatever the arrival
pattern. Clustering changes outcomes when a run is near the edge, and this one
was not: the reserve was roughly a hundred percent of the float and the run took
less than a fifth of it. What moved in March 2023 was the price, not the
solvency, which is why the price section above is the one that matters here.

## What this file does not establish

The haircuts, the price impact and the settlement lags are assumptions. No public
source says what Circle paid to liquidate, so the liquidation cost column is a
modelled figure and not a measured one. The outflow is net rather than gross. The
redemption window is the five days MAS proposes, applied to an issuer MAS never
governed, because the purpose is to test the model and not to assess Circle.

The fear premium is a free parameter and the write off is an assumption about
what the market believed, which nobody recorded. The decomposition above is an
accounting of the depeg, not a derivation of it.

The honest summary: the model gets the outcome right on the one real episode it
can be checked against, accounts for about three quarters of the observed depeg
from reserve arithmetic alone, and needs a free parameter for the rest.
"""

    if args.write:
        with open(args.write, "w") as handle:
            handle.write(text)
        print(f"wrote {args.write}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
