# Project spec: stablecoin reserve and redemption run simulator

Working name: `pegstress` (check the name is free on PyPI before using it)

Status: spec dated 18 Dec 2026. Weeks 1 to 5 built as of 21 Dec 2026. Gate 1
failed; see docs/prebuild.md and the decision of 20 Dec 2026 in
docs/decisions.md. The claim below is reduced accordingly.

## Revision of 22 Dec 2026 (wins over any conflicting text below)

Weeks 1 to 6 are built and the tests pass. An outside review on 19 Dec 2026 and
the gate 1 failure on 20 Dec 2026 change what this project is for. Vijay
approved continuing on 22 Dec 2026; see `docs/decisions.md`.

The headline output is no longer a breach probability. Every arrival and size
parameter here is an assumption, so a breach probability is mostly a
transformation of those assumptions. The headline is a reverse stress frontier:
for a given reserve mix, the minimum cash share that avoids breach within the
window, as a function of how much of the circulation redeems, how clustered the
redemptions are, and how long settlement takes. Breach probabilities appear only
inside labelled scenarios, with Monte Carlo error.

The frictions to model are the ones that bind a fully reserved issuer holding
cash, MAS bills and Singapore government securities. Those are settlement
timing, business day calendars and cut offs, who may redeem directly, and
depletion of the redeemable base. Price impact matters less than the first
build implied.

Work in this order. Phase A, make the record true. Phase B, the model changes
listed under Outputs below. Phase C, engineering evidence. Phase D, labelled
historical scenarios. Phase E, the write up. `NEXT_PHASE.md` has the detail.

Realistic cost: more than the six weeks already spent. Cut the stretch items
before cutting validation.

## What this is

A simulator that answers one question: given a reserve portfolio, a set of
regulatory parameters and a redemption shock, does a single currency pegged
stablecoin issuer meet redemptions at par within the required window, and if
not, by how much does it fall short.

It is a quantitative modelling tool, not a compliance product.

## Why this project

The builder's portfolio is entirely Indian market facing (NCDEX rainfall
contracts, Indian SIP returns, Indian equities). Nothing in it reads as
relevant to a Singapore employer. This project is Singapore facing, is a real
quant modelling problem rather than a dashboard, and has a hot loop that
genuinely needs C++, which the current portfolio does not evidence anywhere a
reviewer can check.

## The regulatory frame

MAS consulted on stablecoin rules under the Payment Services Act from
1 Sep to 16 Oct 2026. The proposals included:

- reserves of at least 100 percent of par, held in segregated trust
- redemption at par within a window MAS will specify
- quarterly stress tests
- annual recovery and wind down plan reviews

This is a consultation draft, not law. No enactment date was found as of
17 Dec 2026. Every one of these must be a config parameter with the draft
value as default, never hardcoded. The README must state plainly that the
tool models a draft.

## Scope

In scope:

- A single currency pegged issuer with one reserve portfolio
- Redemption arrivals as a stochastic process, with clustering
- Asset liquidation with haircuts, settlement lag and price impact
- A payout waterfall honouring the redemption window
- Monte Carlo over paths, with distributional outputs
- Parameter sweeps across the regulatory levers
- A dated report printing every assumption used

Out of scope. Do not build these, and do not let scope drift toward them:

- Any on chain component, smart contract or bridge
- Algorithmic or undercollateralised designs
- Multi issuer contagion
- A web frontend. The deliverable is a library plus a CLI plus a report
- Anything claiming to assess a real named issuer's compliance

## Model

### Redemption arrivals

Two interchangeable models behind one interface:

1. Baseline: homogeneous Poisson arrivals with a configurable intensity.
2. Primary: a self exciting Hawkes process, so that redemptions beget
   redemptions. This is the modelling choice that makes the project
   interesting, because runs cluster and a Poisson model cannot produce that.

Use an exponential kernel. Parameters: baseline intensity, excitation
magnitude, decay rate. Keep the implementation generic enough that the kernel
can be swapped later, but do not build other kernels now.

Each arrival carries a redemption size drawn from a configurable size
distribution (start with lognormal, allow an empirical distribution from a
file).

### Reserve portfolio

A list of asset buckets, each with:

- notional
- asset class (cash, bank deposit, MAS bill, SGS, other)
- yield, taken from real published data where available
- haircut on forced sale
- settlement lag in days
- price impact parameters

Liquidation uses a square root impact function on the fraction of the bucket
sold, with a linear option for comparison. Cash liquidates instantly with no
haircut. Each other bucket has its own lag, so the waterfall must track
in flight proceeds that are committed but not yet settled.

### Payout waterfall

On each simulation step:

1. Accumulate redemption demand for the step.
2. Pay from available cash first.
3. Liquidate from the cheapest available bucket by effective cost, respecting
   lags, until demand is met or assets are exhausted.
4. Record any demand that is unmet past the redemption window as a breach.

Invariants that must hold on every path, and must be property tested:

- Total assets never go negative
- Cash paid out never exceeds assets liquidated plus starting cash
- Par coverage is monotonically non increasing in the absence of inflows
- With zero excitation, the Hawkes path statistics match the Poisson baseline

### Outputs

Headline, the reverse stress frontier. For each reserve mix, the minimum cash
share of reserves at which par redemption is still met within the window,
solved by bisection on a monotone breach indicator at fixed random draws, as a
function of the cumulative redemption fraction, the clustering strength and the
settlement delay.

Per path, kept for the labelled scenarios: time to first breach, peak unmet
demand, terminal par coverage, total liquidation cost.

Across paths: distribution of shortfall, probability of breach within the
window, expected shortfall conditional on breach, and confidence intervals on
every tail metric with a convergence check.

Across sweep points: paired differences under common random numbers, so a
difference between two points is the parameter and not sampling noise.

### Model changes required by the 22 Dec revision

1. Reverse stress frontier as above.
2. Two tier holders. A direct redeemer share of circulation may redeem with the
   issuer. Everyone else reaches redemption only through those holders.
   Redemption size depends on holder type.
3. Holder depletion. Intensity falls as the remaining redeemable base shrinks.
4. Endogenous intensity. Intensity responds to observed par coverage, so a
   visibly thin reserve draws more redemptions. Zero feedback must reproduce
   the current results exactly, and that is a test, not a hope.
5. Business day calendar with weekends, Singapore public holidays and a cut off
   time. A request after the cut off starts its window the next business day.
6. Liquidation policy as a parameter: cheapest first, pro rata, or a fixed
   mandated order. At least two compared.
7. A Poisson baseline matched on expected cumulative redemptions before any
   tail comparison.
8. Common random numbers across sweep points.
9. Monte Carlo error on every tail metric.

## Architecture

```
pegstress/
  core/                 C++17, the simulation hot loop
    include/
    src/
      hawkes.cpp        arrival process
      waterfall.cpp     liquidation and payout
      engine.cpp        path loop
    tests/              C++ unit tests (Catch2 or doctest)
    CMakeLists.txt
  bindings/             pybind11 wrapper over core
  pegstress/            Python package
    config.py           YAML scenario loading and validation
    scenarios.py        sweep orchestration
    metrics.py          distributional metrics
    reference.py        pure numpy implementation of the same model
    report.py           report generation
    cli.py
  scenarios/
    base.yaml
    severe.yaml
    sweep_window.yaml
  bench/
    benchmark.py        C++ against reference, paths per second
  docs/
  tests/                Python tests
  README.md
  CLAUDE.md
```

`reference.py` is not optional. It is a deliberately simple numpy
implementation of exactly the same model, used for two things: cross checking
the C++ results agree within Monte Carlo error, and giving the benchmark a
baseline to quote. It is the evidence that the C++ work was worth doing.

## Stack

- C++17, CMake, pybind11, Catch2 or doctest
- Python 3.11 or later, numpy, pyyaml, pytest, hypothesis for property tests
- matplotlib for report charts
- No other dependency without asking first

## Milestones

Four to six weeks of part time work. Each milestone ends with tests passing
and a commit.

**Week 1.** C++ path engine with Poisson arrivals and a trivial single bucket
waterfall. pybind11 binding importable from Python. Unit tests both sides.
Fixed seed determinism verified.

**Week 2.** Hawkes arrivals with the exponential kernel. Multi bucket
waterfall with haircuts, lags and square root impact. Property tests for all
invariants listed above. Analytic check that zero excitation recovers Poisson.

**Week 3.** YAML scenario config with validation and clear errors on bad
input. Parameter sweeps. Metrics module. `reference.py` written and
agreement with core verified within Monte Carlo error.

**Week 4.** Real reserve yields pulled from MAS or data.gov.sg per gate 3,
cached locally with the retrieval date recorded. Report generation with every
assumption printed. Three shipped scenarios.

**Week 5.** Benchmarks published: paths per second, scaling with path count,
and the speedup against `reference.py` on identical parameters. Documentation.
A short write up explaining the model and its limits.

**Week 6.** Buffer. Use it for the write up if earlier weeks overran.

## Definition of done

- `pip install -e .` works from a clean clone with a documented toolchain
- `pegstress run scenarios/base.yaml` produces a report without arguments
- Every invariant has a property test
- Benchmark numbers are in the README with the hardware stated
- The README states the model's limits and what it must not be read as

## Claims

Gate 1b was run properly on 22 Dec 2026 with GitHub access and it failed on both
criteria. `madhupolluru/IS4228-TeamBulge-PegGuard`, an NUS course project with a
live deployment, already has coverage driven panic feedback in the same
functional form, a choice of signal between coverage and market price, the MAS
redemption window and MAS reserve eligibility, and a survival frontier solving
for the largest run that holds. Read `docs/prebuild.md` before writing any claim
anywhere.

So the allowed claim is narrow, and only this:

> An open, unofficial simulator of stablecoin reserve adequacy under a
> stochastic, clustered redemption process, with holder depletion and a two tier
> holder structure, parameterised on Singapore reserve assets under MAS
> consultation paper P015-2026, built on a parallel C++17 core cross checked
> against a Python implementation of the same model.

What is actually distinct, having read the competing code:

- A Hawkes arrival process. PegGuard's schedule is a deterministic front loaded
  decay and its Monte Carlo redraws assumptions rather than arrival times, so
  clustered arrivals and their effect on the tail are absent there.
- Depletion of the redeemable base and a direct redeemer share.
- The engineering: parallel compiled core, a second implementation to cross
  check it, property tested invariants, sanitizer clean tests, reproducible
  benchmarks.

Never claim:

- MAS approved, endorsed, compliant or certified
- First, only, novel or state of the art
- That coverage feedback, reverse stress output, a survival or breach frontier,
  or applying any of it to Singapore is new here. None of it is.
- That any output is a probability for a real issuer
- That the parameters reflect final Singapore law
- That anything is calibrated, unless it has been

## Appendix: project 2, the SAFR conformance harness

**Not proceeding.** Gate 4 was run on 21 Dec 2026 and failed: the schemas,
conformance scenarios, disposition engine and audit log described below already
exist publicly in `cdrc1103/agentic-runtime-governance` under Apache 2.0, and an
official reference implementation appears to exist behind a request to MAS. See
`docs/prebuild.md` and `docs/decisions.md`. The sketch is kept below as a record
of what was considered.

Original sketch:

An independent open test suite that exercises an agent governance gateway
against the four dispositions named in MAS's SAFR paper (Deny, Escalate,
Auto-Execute, Observe), with YAML scenarios, expected dispositions, audit log
completeness checks and signed reports. It ships a minimal reference engine
and JSON Schemas as its own test target, labelled a community interpretation.

SAFR v1.0 is dated 3 Jul 2026 and v1.1 Oct 2026. It defines four components,
Agent Identity, Controls Repository, Disposition Engine and Audit Log, and
publishes no schema, reference code, test scenarios or conformance criteria.

Reuse project 1's YAML scenario loader. Do not build a new mandate format:
AP2 and about ten npm packages already cover signed mandates. Do not build
evidence packs or a guidelines clause catalogue: `airmkit` covers that ground.
