# pegstress

[![ci](https://github.com/vijayy-exe/pegstress/actions/workflows/ci.yml/badge.svg)](https://github.com/vijayy-exe/pegstress/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Can a stablecoin issuer pay everyone back in time when holders run? pegstress
simulates it: redemptions arrive in bursts, the reserve is sold at a cost, sales
take days to settle, and the regulator's clock is ticking.

**[Try it in your browser](https://vijayy-exe.github.io/pegstress/)**. Nothing to
install.

[![The explorer: many simulated runs, with the ones that missed the deadline in red](docs/explorer.png)](https://vijayy-exe.github.io/pegstress/)

Underneath is a C++17 Monte Carlo core with a Python package around it.

## What it finds

<!-- study -->
| question, on an assumed severe run | answer |
| --- | --- |
| Same expected redemptions (75% of all coins), clustered instead of independent | a serious miss goes from 2.8% to 17.1% |
| The same run on a fixed daily schedule | never misses, so a schedule hides the risk |
| Assets settle in 4 business days, then in 5, with a 5 day window | a serious miss goes from 9% to 100% |
| Cash raised from 0% to 80% of the reserve | the chance of any miss barely moves, 9.4% to 7.8%, but its size falls from 4.2% to 1.5% of all coins |
| Reserve raised from 100% to 105% of par | a serious miss goes from 8.8% to 0.4% |
| USDC on 11 March 2023, average price 0.935 | the market was pricing a loss of about 87% on the Silicon Valley Bank deposit |
<!-- /study -->

A serious miss is more than 1% of all coins unpaid past the deadline. The numbers
are written by `bench/study.py`, which stops if a claim no longer holds. The full
account, with the tables, is in [docs/findings.md](docs/findings.md).

**Read the levels with care.** Nothing is calibrated. When every assumption is
varied at once, the answer follows price impact most, and that is the input nobody
publishes. The findings describe how the mechanism behaves, not any real issuer.

## Why believe the code

- **Three implementations.** The C++ core, a plain numpy reference, and the
  JavaScript in the explorer. The JavaScript is compared with the core path by path
  on the same random draws, including runs that fail.
- **Hand worked cases**, because implementations can share a misunderstanding. The
  first two once did: both sold the same assets twice.
- **Property tests.** Money is conserved, nothing goes negative, results do not
  depend on the number of threads.
- **Address and undefined behaviour sanitizers** pass on the C++ tests.
- **A record of what was wrong.** [docs/decisions.md](docs/decisions.md) opens with
  eight mistakes this project made and how each was fixed.

Speed, with hardware and method, is in [docs/benchmarks.md](docs/benchmarks.md).

## Run it

Needs a C++17 compiler, CMake 3.20 or later and Python 3.11 or later.

```
git clone https://github.com/vijayy-exe/pegstress && cd pegstress
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pegstress run scenarios/severe.yaml     # writes a report listing every parameter
pegstress sweep scenarios/sweep_window.yaml
python -m pytest                        # the explorer test also needs Node
python bench/study.py                   # every number above
```

C++ tests:

```
cmake -S . -B build -DPEGSTRESS_BUILD_TESTS=ON && cmake --build build && ./build/core_tests
```

## The model

Requests arrive as a Hawkes process, where each one can set off others, or as a
Poisson process, or on a replayed schedule. Sizes are lognormal. Cash pays the oldest
request first. The rest of the reserve is sold cheapest first, with haircuts, price
impact and a settlement lag for each asset. A request unpaid at the end of the window
is a miss. The window is five business days, from the
[MAS framework of 15 August 2023](https://www.mas.gov.sg/news/media-releases/2023/mas-finalises-stablecoin-regulatory-framework).

Optional parts let holders react to the issuer's state, widen haircuts under stress,
and price the coin on a secondary market. [docs/model.md](docs/model.md) has the
detail and the limits.

## Limits

- Price impact, request sizes and clustering are assumptions. Fitting clustering to
  USDC's daily supply found no evidence for it at the timescales used here, and daily
  data cannot show bursts within a day. See [docs/calibration.md](docs/calibration.md).
- One issuer, no contagion, no new coins issued during a run.
- Each sale is priced as if the market had recovered from the last one.
- The one real episode replayed, USDC in March 2023, was an easy one for the reserve.

## Related work

The mechanisms here are known. These came before, and are worth reading:

- [mlassst/stablecoin-depeg-risk](https://github.com/mlassst/stablecoin-depeg-risk),
  MIT. Hawkes redemptions, tranched reserves and USDC in 2023. The closest to this,
  and the source of the reflexive haircut and the USDC data files.
- [PegGuard](https://github.com/madhupolluru/IS4228-TeamBulge-PegGuard), a student
  project at NUS. Panic feedback, MAS rules and a survival frontier, with a wider view
  of holder behaviour than this has.
- Hammerl, arXiv 2508.09429: redemptions as exciting processes, inside a control
  problem.
- Ma, Zeng and Zhang, NBER 33882: few holders can redeem directly.
- BIS Working Paper 1355 and the IMF paper From Par to Pressure: runs with feedback.

The weight here is on comparing clustered and smooth runs at matched demand, on the
size of a miss as well as its chance, and on checking.

## Not a compliance tool

Unofficial. It assesses no real issuer and is not advice. MAS has not approved,
endorsed or certified it. MAS consulted on stablecoin law from 1 September to
16 October 2026 (P015-2026); no enactment date had been found as of 20 December 2026.
Only summaries of that paper were read, not the paper itself.

## Licence

[MIT](LICENSE). Data from other projects is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). To change the code, see
[CONTRIBUTING.md](CONTRIBUTING.md).
