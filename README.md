# pegstress

[![ci](https://github.com/vijayy-exe/pegstress/actions/workflows/ci.yml/badge.svg)](https://github.com/vijayy-exe/pegstress/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

**The question.** For a given reserve, how much extra reserve above one dollar per
coin keeps the chance below 1 in 100 that more than 1% of coins are still unpaid when
the time to pay runs out? That event is called a serious miss below.

<!-- answer -->
Five business days to pay, as in the MAS framework of 15 Aug 2023. "No buffer" means the chance of a serious miss is already below 1 in 100 at par. Up to 1% of coins can still be paid late in any run, and more than that in fewer than 1 run in 100. A run "as in March 2023" asks for about 40% of coins in 30 days, so three times that asks for every coin.

- **Cash, overnight repo and short bills: no buffer**, at every run size. The worst 95th percentile over the uncertain inputs is 0.00%.
- **7.8% of the reserve frozen at a failed bank: about 0 or about 7.5%, little in between.** At the March 2023 pace the central answer is 0.00% but the 95th percentile is 7.74%; at three times it is 7.50%. Once the reserve that can be reached covers 99% of coins, about 7.37% plus selling costs, no run can miss seriously. The buffer here is held in the same mix as the reserve; held as cash it would need about 6.79% by the same arithmetic, before selling costs (not simulated).
- **One business day to pay, as in Hong Kong: no buffer in the same mix is enough** unless enough is held as cash over the weekend. A request made at the weekend falls due on Monday, and bills are assumed to settle the next business day.

The buffer is set by how much of the reserve can be lost or locked past the deadline, not by how requests cluster. Assumed throughout: assets are sold cheapest first, bills settle the next business day, and there is no borrowing.

| reserve | run as in March 2023 | twice | three times |
| --- | --- | --- | --- |
| Illustrative: 20% deposits, 80% Treasury bills | 0.00% (0.00% to 0.00%) | 0.00% (0.00% to 0.00%) | 0.00% (0.00% to 0.00%) |
| BUSD reserve, 30 Dec 2022 | 0.00% (0.00% to 0.00%) | 0.00% (0.00% to 0.00%) | 0.00% (0.00% to 0.00%) |
| USDC reserve, 31 Jan 2023, with the Silicon Valley Bank deposit frozen | 0.00% (0.00% to 7.74%) | 7.48% (0.00% to 8.20%) | 7.50% (7.48% to 8.24%) |
| Illustrative: 20% deposits, 40% bills, 40% two year notes | 0.00% (0.00% to 0.63%) | 0.00% (0.00% to 1.26%) | 0.00% (0.00% to 1.42%) |

Buffer above par, central inputs, with the 5th to 95th percentile over the inputs that could not be pinned down. The USDC row treats the Silicon Valley Bank deposit as frozen for the whole run, which is harsher than what happened (it was released on 13 Mar 2023); it is not an assessment of Circle. From [docs/answer.md](docs/answer.md), written by `bench/answer.py`.
<!-- /answer -->

![Buffer by reserve and run size](docs/answer.png)

**[Try it in your browser](https://vijayy-exe.github.io/pegstress/)** with your own
reserve mix, run size and deadline. Nothing to install, nothing tracked.

A model output under stated assumptions. It assesses no real issuer, is not advice,
and is not endorsed by MAS or anyone else.

## Why trust it, and how far

The short version, with figures, is [docs/note.md](docs/note.md).

- **Real arrivals.** The run is fitted to 101,656 USDC burns on Ethereum from
  January 2022 to June 2023, read from public nodes and reconciled with published
  supply ([docs/data.md](docs/data.md)).
- **A negative result kept.** Burns cluster strongly within minutes, because one
  redemption is paid out as many transfers. Merged into hourly events, clustering is
  weak or not identified ([docs/clustering.md](docs/clustering.md)), though merging
  can hide some, so the answer is shown across a wide range of it. Version 1's
  headline was that clustering drives misses; that now holds only as a property of
  the model.
- **Predictions fixed first.** [docs/predictions.md](docs/predictions.md) set the
  inputs and the failure rule for each replay before any replay ran. PegGuard
  replayed the same events earlier; see prior work. The model calls
  USDC and BUSD paid and Silicon Valley Bank a serious miss. **A simpler answer did as
  well**: cash plus assets that settle in time, over the run, gets all three right
  with one division ([docs/replays.md](docs/replays.md)). Three events prove little.
- **Uncertainty kept apart.** Inputs that could not be pinned down are drawn from
  stated ranges and give the range above. Simulation error is reported separately,
  and a variance based sensitivity ranks the inputs ([docs/answer.md](docs/answer.md)).
- **Estimators tested on made up data first**, including drift and batching, which
  is what fooled version 1 ([docs/estimator_check.md](docs/estimator_check.md)).
- **Three engines, compared path by path.** The C++ core, a numpy reference and the
  browser engine run the same random draws. Hand worked cases catch what agreement
  cannot. Property tests and both sanitizers run in CI.
- **Mistakes on record.** [docs/decisions.md](docs/decisions.md) lists what was
  wrong and how it was fixed.

## Run it

Needs a C++17 compiler, CMake 3.20 or later and Python 3.11 or later.

```
git clone https://github.com/vijayy-exe/pegstress && cd pegstress
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pegstress buffer examples/reserves/usdc_jan2023.yaml --scale 2
python -m pytest                        # the explorer tests also need Node
```

`pegstress buffer` prints the buffer, its simulation error, its range over the
uncertain inputs, the input that moves it most and the main caveat. A reserve file
lists assets with a weight, a haircut, days to settle and a price impact; see
[examples/reserves](examples/reserves). `--target`, `--window` and `--scale` change
the chance aimed for, the business days allowed and the size of the run.

Every results document is written by a script that asserts its claims; the list is in
[CONTRIBUTING.md](CONTRIBUTING.md).

## Limits

- **The run is one month of one coin.** March 2023 USDC, about 40% of coins asked for
  in 30 days, scaled up to three times. No request larger than the largest seen, 7.5%
  of supply in one merged event, can be drawn.
- **Selling in a hurry costs what is assumed.** Bill haircuts come from published
  spreads; price impact and how long it lasts have no public source
  ([docs/selling_costs.md](docs/selling_costs.md)).
- **Clustering over days is not measured.** The data identify it within the hour
  only.
- **Assets are sold cheapest first**, which ignores deadlines. A frozen deposit has to
  be marked as costly to stay unsold ([docs/model.md](docs/model.md)).
- **One issuer**, no contagion, no new coins issued during a run, no borrowing.
- **Deadlines differ.** Five business days follows the MAS framework of 15 Aug 2023.
  The OCC final rule of 23 Oct 2026 sets two for the issuers it supervises, and the
  HKMA guideline of August 2025 one
  ([docs/regulation.md](docs/regulation.md)).

## Prior work

The mechanisms are known. These came before, and are worth reading:

- [mlassst/stablecoin-depeg-risk](https://github.com/mlassst/stablecoin-depeg-risk),
  MIT. Hawkes redemptions, tranched reserves and USDC in 2023. The closest to this,
  and the source of the reflexive haircut and the USDC supply and price files.
- [PegGuard](https://github.com/madhupolluru/IS4228-TeamBulge-PegGuard), a student
  project for the course IS4228. Panic feedback, MAS and other rules, and a survival
  frontier, with a wider view of holder behaviour than this has. It already replays
  USDT May 2022, USDC March 2023, Silicon Valley Bank and BUSD February 2023 from the
  last public report before each. It has no licence, so nothing here is copied from it.
- Hammerl, arXiv 2508.09429: redemptions as exciting processes, inside a control
  problem.
- Ma, Zeng and Zhang, NBER 33882: few holders can redeem directly.
- BIS Working Paper 1355 and the IMF paper From Par to Pressure: runs with feedback.

## Version 1 findings, on made up inputs

Version 1 used no data. Its table is kept as it was written; each finding is retested
on calibrated inputs, as survived, weakened or failed, in
[docs/answer.md](docs/answer.md).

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

## Not a compliance tool

Unofficial. It assesses no real issuer and is not advice. MAS has not approved,
endorsed or certified it. MAS consulted on stablecoin law from 1 September to
16 October 2026 (consultation paper P015-2026, read in full except Annex C); it
refers to timeframes MAS will prescribe and sets no number of days. Data from MAS and
other public sources is attributed where it is used.

## Licence

[MIT](LICENSE). Data from other projects is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). To change the code, see
[CONTRIBUTING.md](CONTRIBUTING.md).
