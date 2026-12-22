# pegstress

**Start with [NOTE.md](NOTE.md).** It is three minutes and it carries the
findings, the limitations and what this is not. This README is the detail.


Unofficial simulator of stablecoin reserve adequacy under clustered redemption
runs. A C++17 Monte Carlo core with a numpy reference implementation for cross
checking, parameterised on the Monetary Authority of Singapore's September 2026
consultation draft.

Status: the engine, the scenario loader, the sweeps, the report and the
benchmarks are built and tested. Calibration is not done. Every reserve figure
in the shipped scenarios is a placeholder.

## What this is not

It models a consultation draft that is not law. MAS consulted on stablecoin
rules under the Payment Services Act from 1 Sep to 16 Oct 2026; as of
20 Dec 2026 no enactment date had been found. MAS has not approved, endorsed or
certified this tool, and nothing here should be read as suggesting otherwise.

It is not a compliance product and it does not assess any real issuer. Its
output is a distribution under assumptions that are printed next to it.

## Install and run

Needs a C++17 compiler, CMake 3.20 or later and Python 3.11 or later.

```
python -m venv .venv && . .venv/bin/activate
pip install -e .
pegstress run scenarios/base.yaml
```

That writes a dated report to `reports/` listing every parameter the run used.

Other commands:

```
pegstress summary scenarios/severe.yaml
pegstress sweep scenarios/sweep_window.yaml
pegstress sweep scenarios/base.yaml --field redemption_window_days --values 1,3,5,10
pegstress fetch-data
```

Tests:

```
pip install -e ".[dev]" && python -m pytest
cmake -S . -B build -DPEGSTRESS_BUILD_TESTS=ON && cmake --build build && ./build/core_tests
```

Install it editable for development, as above. A non editable install puts the
compiled module in site packages, where the `pegstress/` directory in the source
tree shadows it, and the tests then fail to import `pegstress._core`. Run them
from a clean checkout or an editable install.

Verified from a clean clone on 21 Dec 2026: `pip install -e ".[dev]"`, 104
Python tests passing, 23 C++ test cases passing, and
`pegstress run scenarios/base.yaml` writing a report.

## The model in one paragraph

Redemptions arrive as a self exciting Hawkes process with an exponential
kernel, so that redemptions beget redemptions and runs cluster; a Poisson
baseline is available for comparison and the Hawkes process reduces to it when
excitation is zero. Each arrival carries a lognormal size, or a size resampled
from a file of observed redemptions if the scenario names one. The reserve is a set
of buckets with haircuts, settlement lags and square root or linear price
impact. Cash pays first and assets are then sold cheapest first, with proceeds
arriving after each bucket's lag. A request unpaid past the redemption window is
a breach. `docs/model.md` gives the detail and the limits.

## Benchmarks

Two machines, because the worker scaling was added later and measured elsewhere.
Both tables, with the method, are in `docs/benchmarks.md`, which reports the
hardware it ran on.

Single threaded, on an Apple M1, eight cores, macOS 26.7, CMake Release, on
`scenarios/severe.yaml`, measured 21 Dec 2026:

| implementation | paths a second |
| --- | --- |
| C++ core | 17,673 |
| numpy reference | 1,174 |

Worker scaling, on a four core aarch64 Linux machine, same build and scenario,
measured 22 Dec 2026 over forty thousand paths:

| threads | paths a second | speedup | results identical |
| --- | --- | --- | --- |
| 1 | 16,454 | 1.00 | yes |
| 2 | 32,191 | 1.96 | yes |
| 4 | 61,638 | 3.75 | yes |

The last column is the part that matters. Every path seeds its own generator
from the path index and carries no state between paths, so the worker count
changes the wall clock and nothing else. `tests/test_invariants.py` asserts that
across one, two, three, four and seven workers.

The fifteen times figure against the reference is not evidence of much. The
reference is written to be read and its inner loop is Python, so that figure
measures compiled code against a readable loop, which was never in doubt.

The baseline a reviewer should ask for now exists, and it goes against the core.
Profiling puts 64 percent of a path in arrival generation and 36 percent in the
waterfall and queue, with the bisection in the liquidation search costing under a
percent. `bench/vectorised_arrivals.py` implements that dominant component in
numpy, vectorised across paths instead of within one, and it runs at 94,970 paths
a second against the core's 26,216. Three and a half times faster.

So the C++ is not the fast choice here and this README will not pretend it is. A
thinning loop takes one candidate step per path at a time, which is the shape
numpy is built for. What the core earns is narrower: paths run independently so
it parallelises to 3.75 times on four cores with bit identical results, it
supports per path tracing and property tested invariants and sanitizer runs, and
it is checked against a second implementation, which is what makes any number
here believable. A vectorised numpy version of the whole model would probably
beat it single threaded. Nobody has written one.

The two implementations agree within four Monte Carlo standard errors across
five parameter settings and the shipped base scenario, which is what
`tests/test_reference_agreement.py` checks, and they agree under coverage
feedback, depletion and a reduced direct redeemer share, which is what
`tests/test_feedback.py` checks.

The C++ tests also pass under the address sanitizer and the undefined behaviour
sanitizer, built separately with `-DPEGSTRESS_ASAN=ON` and
`-DPEGSTRESS_UBSAN=ON`.

## Prior art

Searched on GitHub, PyPI and npm on 20 Dec 2026; the queries and results are in
`docs/prebuild.md`. This work is not new and nothing here is claimed as first or
only. Overlapping public work, all read from its README and file tree rather
than run:

- `mlassst/stablecoin-depeg-risk`, MIT, pushed 16 Dec 2026. A ruin model with
  Hawkes redemptions, lognormal sizes, tranched reserves with haircuts, linear
  price impact and settlement delays, applied to USDC in March 2023 and to MiCA
  reserve rules. The nearest work to this, and the reason the original gate 1
  failed. Its source was read in full on 22 Dec 2026: its Hawkes process is self
  excitation alone, with no path by which coverage or price could reach the
  intensity, and it has no reverse stress solver. It does carry a reflexive
  haircut, widening the haircut on every tranche as stress rises, which is a
  channel this repository lacks and should have.
- `devsoniclk/stablecoin-stress`, MIT, pushed 7 Dec 2026. Hourly redemption run
  stress tests where cash pays first and other assets settle later under a fire
  sale haircut. The same waterfall, with deterministic scenarios rather than
  Monte Carlo.
- `thanatchon36/stablerun`, MIT, pushed 6 Nov 2026, with a working paper and a
  Zenodo DOI. An agent based run model with a redemption queue, a liquidation
  waterfall and square root and linear price impact, aimed at spillover to the
  Treasury bill market. Broader in scope and better documented than this.
- `VeroniCup/dai-abm-simulation` and `Ahmed-Badi3/stablecoin-risk-lab` cover
  adjacent ground on collateralised and peg risk.

### Research literature

The modelling ideas here are not new, including the ones added after 22 Dec
2026. Read these before reading any claim in this repository:

- Hammerl, Optimal Control of Reserve Asset Portfolios for Stablecoins,
  arXiv 2508.09429, revised 28 Feb 2026. Mint and redemption flows as mutually
  exciting processes, with peg deviation arising when cash coverage is
  insufficient against outstanding supply. This is the Hawkes and settlement
  idea, inside an optimal control problem that this repository does not solve.
- Ma, Zeng and Zhang, Stablecoin Runs and the Centralization of Arbitrage,
  NBER Working Paper 33882, May 2025. Only a small set of arbitrageurs redeem
  directly with the issuer while everyone else trades in secondary markets, and
  more efficient arbitrage raises run risk. This is where the two tier holder
  structure comes from.
- Bank for International Settlements, Working Paper 1355. An issuer optimising
  capital, cash and bond holdings under persistent flows, with flows
  endogenised and thresholds acting through asymmetric channels.
- International Monetary Fund, From Par to Pressure, Working Paper 2026.
  Endogenous redemption, fire sales and feedback loops, and reserve
  concentration at a few custodians as its own run channel.

So the endogenous intensity in this repository is an implementation of a known
mechanism, not a discovery. Hammerl's paper carries a feedback term in the
redemption intensity driven by the square of the peg deviation; the driver here
is par coverage instead, which is a different choice and not a new idea. Gate 1b
on 22 Dec 2026 also found a reverse stress frontier with endogenous feedback in
open source for crypto lending, in `RichaShiny/Crypto-Lending-Risk-Simulator`,
and a MiCA Article 36 reserve stress simulator published by AINumbers. See
`docs/prebuild.md` for the full gate 1b record, including what could not be
checked.

### What is different here

Less than this repository assumed until gate 1b was run properly, with GitHub
access, on 22 Dec 2026.

`madhupolluru/IS4228-TeamBulge-PegGuard` is an NUS course project with a live
Streamlit deployment. Its source was read on 22 Dec 2026. It carries coverage
driven panic feedback in the same functional form used here, computed as
one plus a sensitivity times the shortfall below par, citing Diamond and Dybvig
(1983). It lets the holder's signal be either true coverage or the market price,
which is both of the drivers here as a single parameter, plus a reaction lag
this repository lacks. It applies the MAS redemption window and per asset MAS
eligibility. And its `survival_frontier` solves for the largest run that still
pays on time across a rate shock grid, which is reverse stress output.

So feedback is not distinct here, reverse stress is not distinct here, and the
Singapore framing is not distinct here.

What is, having read the competing code:

- **A stochastic, clustered arrival process.** PegGuard's intra horizon schedule
  is a deterministic front loaded decay and its Monte Carlo redraws assumptions
  rather than arrival times. There is no Poisson or Hawkes process in it, so the
  effect of clustering on the tail is absent.
- **Depletion of the redeemable base and a direct redeemer share.**
- **The engineering.** A parallel C++17 core cross checked against a Python
  implementation of the same model, property tested invariants, sanitizer clean
  tests and reproducible benchmarks.

PegGuard is broader on behaviour and regulation, with a secondary market price,
a fear premium, spillover and interest accrual that this has no equivalent of.
This is deeper on the arrival process and on engineering. Both halves of that
sentence are meant literally.

Every mechanism in the model is someone else's, and after gate 1b that includes
the open source implementations, not only the literature. Coverage driven
feedback, reverse stress output and the Singapore framing are all public in
PegGuard. Nothing in this repository is new. What it has that the alternatives
do not is a stochastic clustered arrival process, holder depletion, a two tier
holder structure, and a compiled core with a second implementation to check it
against.

## The experiment this exists to run

Every stablecoin stress tool found in gate 1b delivers the run on a schedule: a
fixed share of the total each day. `docs/clustering.md` asks what that costs, by
holding the expected total fixed and changing only how the arrivals are spread.

Matched on the same expected total, 0.75 of the float, a deterministic schedule
puts the probability of failing to redeem at par within the window at zero, at
every shape tried including one that lands 95 percent of the run on day one.
Arrivals drawn at random put it at 0.0326, and clustered arrivals at a branching
ratio of 0.8 put it at 0.0932.

The split matters more than that headline, and it is not what was expected.
Clustering works mostly by making the run more likely to exhaust the redeemable
base at all, from 1.6 to 7.5 percent of paths. The pure timing effect, breach
among paths that never exhausted it, is real but smaller: 1.6 to 2.6 percent.

What this does not say is that an assumed spread is the wrong size. PegGuard
redraws run size from a lognormal with a sigma of 0.25, which on a run of three
quarters of the float is a standard deviation near 0.19, and the spread
clustering produces here is about 0.20. Same order of magnitude. What it says is
narrower: a spread that comes out of a clustering parameter is connected to
something estimable from observed redemption timestamps, and a spread that is
assumed is not. The timing channel is invisible to any tool without an arrival
process however its run size is drawn.

A deterministic schedule is available as `model: schedule` with a `front_load`,
so the comparison can be rerun rather than taken on trust.

### Is the branching ratio a real number

No, and `docs/calibration.md` is the record of finding that out. It corrects an
earlier version of itself, which is why it is worth reading.

Fitting all three Hawkes parameters to USDC's daily supply series, 2021 to 2023,
gives a branching ratio of 0.802 and a likelihood 37.94 above a homogeneous
Poisson process, which looks decisive. It is not. The fitted decay has a half
life of 22 days, so what the model found is a rate that drifts, not bursts.

Held at a decay of 1.0 a day, the value `severe.yaml` uses, maximum likelihood
puts the excitation at exactly zero. Every faster decay gives the same. And a
Poisson process with a single step in its rate, one extra parameter against the
Hawkes process's two, gains 36.51 against the same baseline, so one level shift
explains almost everything the Hawkes explained. USDC's supply grew for two years
and then shrank; that is the whole signal.

So the branching ratios in `docs/clustering.md` are assumptions, not estimates.
They are not refuted either, because daily aggregation cannot see the timescale
they describe. The run window shows why: 45 of 60 days saw an outflow, so almost
every day is an event and a daily grid has no room left to express a burst.

What would settle it is intraday redemption timestamps. Stablecoin redemptions
are on chain burns timed to the second, so the data exists and is public; access
is what is missing here. Nothing else would improve this project as much.

## A secondary market, because most holders have no other option

Only a direct redeemer share can redeem with the issuer. Everyone else sells,
and what they get is a price rather than par: the value a buyer who can redeem
expects to recover per token, discounted for how long they must wait, less a
premium for being wrong. Capped at par, since nobody pays above par for a claim
worth par.

Recovery is book value with the market's doubt applied, not forced sale value. An
asset can be flagged `at_risk`, meaning the market doubts it while the issuer
still carries it at book, which is the position of a deposit at a bank that
failed this morning. Valuing the whole book at what dumping all of it would
fetch was the first attempt and it was wrong: it put the price below par on an
untroubled issuer, when a holder redeeming a modest amount is simply paid par.
Realised liquidation cost reaches the price the only way it should, by reducing
cash and remaining face as sales actually happen.

The price can also drive the feedback loop, as `feedback.driver: market_price`.
That is the driver which matches what a holder can see, since the other two read
a balance sheet holders do not have.

On the USDC replay it reproduces the depeg. Writing the Silicon Valley Bank
deposit off entirely gives 0.9077, the waiting discount takes it to 0.9052, and a
three point fear premium takes it to 0.8752 against an observed figure near 0.88.
Read that as an accounting rather than a prediction: the write off is an extreme
case rather than a fitted value, and the fear premium is a free parameter. What
the decomposition says is that reserve arithmetic explains about three quarters
of the depeg and the cost of waiting explains almost none of it.

## Reflexivity, on both sides

Two channels, both off by default.

The arrival side is a multiplier on redemption intensity, driven either by par
coverage at book or by the squared gap between par and what the reserve could
realise. The second is the form Hammerl uses. `docs/findings.md` measures both
and reports that squaring the deviation costs most of the effect.

The asset side is a reflexive haircut, `haircut + reflexive * stress`, taken
from `mlassst/stablecoin-depeg-risk` with attribution. Stress is read from par
coverage at book rather than from liquidation value, because liquidation value
already depends on the haircut and driving stress from it would make the haircut
depend on itself.

Holders can also react late. `feedback.lag_days` makes them act on the state as
it was that many days earlier, because nobody reads a disclosure the instant it
is published. PegGuard carries the same parameter. On the feedback scenario at a
sensitivity of 0.7, breach falls from 0.0735 at no lag to 0.0648 at one day,
0.0548 at three and 0.0438 at seven, so how fast holders notice matters about as
much as how hard they react.

Together these close the loop: redemptions force sales, sales widen haircuts,
wider haircuts lower what the reserve can realise, and that draws more
redemptions. Measured, the asset side is much the weaker of the two and the
pair is close to additive rather than amplifying.

## Tested against a real episode

`docs/usdc_2023.md` replays the USDC outflow of March 2023 against Circle's
reported reserve. Until that file existed, nothing here had been checked against
anything that happened.

Circulating supply fell 8.048 bn, 18.4 percent of the float, between 10 and 21
March 2023. The daily amounts are replayed from the data rather than fitted to a
shape, because the run peaked on its second day and a front loaded decay is
monotone falling by construction. That is what `schedule_file` was added for.

The model pays the run in full even with the Silicon Valley Bank deposit written
off entirely, which matches the outcome. It is a weak confirmation: the reserve
was near a hundred percent of the float and the run took under a fifth of it, so
arithmetic nearly settles it. Scaling the same shape up, the reserve first fails
at about 5.5 times the observed run, which is 101 percent of the float, because
almost three quarters of it sat in short Treasury bills at a five basis point
haircut and realising nearly all of it costs almost nothing.

The honest part is what it misses. The episode's defining feature was USDC
trading at 0.88 while the reserve was probably sufficient, because holders could
not tell whether 3.3 bn would come back. This model has no secondary market and
no price, so an outcome is paid or unpaid and nothing else. It reproduces the
outcome and misses the mechanism, and that is the gap PegGuard fills with a
required return and a fear premium.

## Shipped scenarios

Three, and every number in all of them is a placeholder.

- `base.yaml`, a mild run with a branching ratio of 0.5.
- `severe.yaml`, demand near three quarters of the float with a branching ratio
  of 0.8, which is the scenario `docs/findings.md` reports on.
- `feedback.yaml`, the same severity with the branching ratio cut to 0.4 to make
  room for coverage feedback at a sensitivity of 0.7, plus depletion. Feedback
  multiplies the intensity and so multiplies the expected offspring per arrival,
  which means excitation times one plus the sensitivity has to stay below decay.
  Self excitation and coverage feedback compete for the same stability budget and
  the loader refuses a file where they do not fit.

## Limits

Arrivals respond to par coverage and to depletion of the redeemable base, but
that response grips weakly: with a reserve at par and redemptions paid at par,
coverage only falls through liquidation cost, so a run that does not force large
sales never starts a feedback loop. Peg deviation, which the published version of
this mechanism uses, would respond to a liquidity shortfall directly;
`docs/findings.md` sets out the measurement and says plainly that the driver
chosen here is the weaker of the two. There is one issuer and no contagion. There are no
inflows, so published yields are reported for context and do not reach any
result. Price impact is static and prices do not recover. Liquidation is
cheapest first, which no real treasury is. Sizes are lognormal unless a file
of observed sizes is supplied, and such a file is resampled without smoothing.
Nothing is calibrated to any issuer. Full list in `docs/model.md`.

## Data and attribution

Published Singapore interest rates are fetched from data.gov.sg, cached under
`data/cache/` with the retrieval date, and printed in every report. The MAS API
Gateway served a maintenance page on every attempt on 20 and 21 Dec 2026, so the
fallback is used.

The licence was read on 22 Dec 2026. It permits commercial use, requires the
notice below, and forbids any use that suggests official status or an agency's
endorsement.

Contains information from Current Banks Interest Rates (End Of Period), Monthly
from data.gov.sg, published by the Singapore Department of Statistics with the
Monetary Authority of Singapore named as its source, made available under the
terms of the Singapore Open Data Licence version 1.0
(https://data.gov.sg/open-data-licence). Neither body endorses this tool.

## Repository layout

```
core/        C++17 simulation core and its unit tests
bindings/    pybind11 wrapper
pegstress/   Python package: config, scenarios, metrics, reference, report, CLI
scenarios/   shipped scenario files
bench/       benchmarks
docs/        model note, decisions, gate results, benchmarks
tests/       Python tests, including the property and agreement tests
```

`docs/decisions.md` records every modelling choice that was not forced, with the
options and the reasoning. `docs/prebuild.md` records the checks run before any
code was written, including the one that failed.
