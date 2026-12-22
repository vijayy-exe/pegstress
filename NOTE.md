# pegstress: what it is and what it found

Read this first. It is short on purpose. Everything in it is traceable to a file
that regenerates its own numbers.

## What it is

A simulator of whether a fiat backed stablecoin issuer can redeem at par, within
the window the regulator sets, when holders run. A reserve of assets with
haircuts, price impact and settlement lags is drained by redemption requests
arriving over time, and the question is whether any request goes unpaid past its
deadline.

Parameters are drawn from MAS consultation paper P015-2026, published 1 September
2026 and closed 16 October 2026. That paper is a draft and is not law, so every
rule value is configuration rather than a constant.

A C++17 core runs the paths. A numpy implementation of the same model runs beside
it and the two are checked against each other, because a single implementation of
a model is a model nobody has checked.

## What it is not

Not new. Not calibrated. Not a compliance tool, and not endorsed by anyone.

An NUS course project, `madhupolluru/IS4228-TeamBulge-PegGuard`, already has
coverage driven panic feedback in the same functional form used here, a choice of
signal between coverage and market price, the MAS redemption window, and a
frontier solving for the largest run that still pays. Its source was read.
Feedback, reverse stress output and the Singapore framing are none of them
distinct to this project. `docs/prebuild.md` is the full record of establishing
that, including the two earlier attempts that got it wrong.

What is distinct is a stochastic clustered arrival process, which no alternative
found has, and the engineering around it.

## The four findings

**One. Breach is governed by the margin above par, not the cash share.**
`docs/findings.md`. On the severe scenario, breach probability runs 0.0941 with
no cash and 0.0710 at ninety nine percent cash, then falls to 0.0007 at an all
cash reserve. Settlement lag and the redemption window barely matter. The reason
is arithmetic: demand saturates at the float, the reserve opens at par, so a
saturating path must sell nearly everything and any liquidation cost leaves it
short. Price impact is the binding cost, not the haircut. The smallest reserve
holding breach at or below one percent is 1.049 times par.

**Two. Assuming a run arrives smoothly hides most of the risk, but not for the
reason expected.** `docs/clustering.md`. Matched on the same expected total, a
deterministic schedule, which is the shape every alternative uses, puts breach at
zero at every shape tried including one landing ninety five percent of the run on
day one. Random arrivals put it at 0.0326 and clustering at a branching ratio of
0.8 puts it at 0.0932. The split is the finding: clustering works mostly by
making the run more likely to exhaust the redeemable base, 1.6 to 7.5 percent of
paths, not by arriving badly within a survivable total, which moves breach only
from 1.6 to 2.6 percent.

**Three. The clustering parameter cannot be fitted from public data, and the
first attempt here was wrong.** `docs/calibration.md`. Fitting all three Hawkes
parameters to USDC's daily supply gives a branching ratio of 0.802 and a
likelihood 37.94 above a flat Poisson, which an earlier version of that file
reported as evidence of clustering. The fitted decay has a 22 day half life, so
it was describing drift. Held at a decay that means bursts, maximum likelihood
puts the excitation at exactly zero, and a Poisson process with a single step in
its rate gains 36.51 with one parameter instead of two. USDC's supply grew for
two years and then shrank; that is the whole signal.

**Four. The compiled core is not the fast choice.** `docs/benchmarks.md`.
Profiling puts 64 percent of a path in arrival generation. A numpy
implementation of that component, vectorised across paths, runs 3.62 times faster
than the core. What the core earns is that paths run independently, so it
parallelises to 3.75 times on four cores with bit identical results, and that it
is traceable, property tested, sanitizer clean and checked against a second
implementation.

## Tested against something real

`docs/usdc_2023.md` replays the USDC outflow of March 2023, 8.048 billion over
eleven days, against Circle's reported reserve. The model pays it in full even
with the Silicon Valley Bank deposit written off entirely, which matches the
outcome. That is weak confirmation, and the file says so: the reserve was near
par and the run took under a fifth of the float.

It also prices the depeg, which is what the episode actually turned on. Holders
could not tell whether 3.3 billion would come back, and USDC traded near 0.88
while the reserve was probably sufficient. Writing that deposit off entirely
gives 0.9077, the cost of waiting takes it to 0.9052, and a three point fear
premium takes it to 0.8752. Reserve arithmetic explains about three quarters of
the depeg, waiting explains almost none of it, and the remainder is a free
parameter. That is an accounting of the depeg, not a derivation of it.

## The limitations, in one place

- Nothing is calibrated. The branching ratios, the redemption sizes and the price
  impact coefficients are assumptions, and price impact is the term finding one
  turns on, so the result is sensitive to the least defensible input.
- The clustering parameter is unsupported by the only public data available, for
  a measurement resolution reason rather than a modelling one.
- One issuer and no contagion. The secondary market price is a single number
  derived from the reserve, not a market with participants or depth.
- The fear premium is a free parameter, and on the one episode available it
  carries a quarter of the observed depeg.
- Coverage feedback grips weakly by construction: paying at par removes the same
  amount from assets and liabilities, so coverage falls only through liquidation
  cost.
- The MAS rules are a consultation draft with no enactment date found.
- Gate searches rest on web search plus the repositories actually read. GitHub
  code search returned nothing relevant, which is weak evidence of absence
  because multi term code search is an AND.

## What would change it most

Intraday redemption timestamps. Stablecoin redemptions are on chain burns timed
to the second, so the data exists and is public; access is what is missing here.
With it the decay and the excitation separate and the branching ratio becomes a
measurement. Nothing else in the queue comes close.

## Reproducing any of it

```
pip install -e . --no-build-isolation
python3 -m pytest tests -q                              # 217 tests
python3 bench/first_findings.py --write docs/findings.md
python3 bench/clustering_experiment.py --write docs/clustering.md
python3 bench/calibration_report.py --write docs/calibration.md
python3 bench/usdc_validation.py --write docs/usdc_2023.md
python3 bench/benchmark.py --write docs/benchmarks.md
```

Every document above is generated by the script beside it. If a number in a
document is not in this repository's output, it is a mistake.
