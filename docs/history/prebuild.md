# Pre build check results

All checks run on 20 Dec 2026 from a machine in India over the public internet.
Tooling: GitHub REST API v3 via an authenticated `gh` client, `curl`, and web
search. Every query is reproduced verbatim below.

Summary:

- Gate 1: **fail as written.** Public prior art covers most of the model,
  including one repository that is a close match. Detail and decision below.
- Gate 2: **pass, unchanged.** The MAS rule set is still a consultation draft.
  No enactment date found as of 20 Dec 2026.
- Gate 3: **pass, after a retry on 21 Dec 2026.** The MAS API Gateway never
  responded. The data.gov.sg fallback does, and one dataset there carries SGS
  yields, the Treasury bill yield and SORA. Licence terms confirmed.
- Gate 4: **fail.** Run 21 Dec 2026, once project 1 was built. The premise of
  the second project is gone. Detail at the end of this file.

## Gate 1: does the simulator already exist

### GitHub

Queries issued against `GET /search/repositories`, sorted by stars, 20 Dec 2026:

| Query | Total count | Nearest result |
|---|---|---|
| `stablecoin reserve simulator` | 1 | `Jasonyou1995/stablecoin-reserve-audit-simulator`, 0 stars, no description |
| `stablecoin redemption run` | 1 | `devsoniclk/stablecoin-stress`, 0 stars, pushed 7 Dec 2026 |
| `stablecoin stress test monte carlo` | 1 | `Ahmed-Badi3/stablecoin-risk-lab`, 0 stars, pushed 29 Oct 2026 |
| `MAS stablecoin` | 9 | nothing relevant. The hits are mostly unrelated uses of the word master |
| `peg stability simulation` | 2 | `VeroniCup/dai-abm-simulation`, 0 stars, pushed 4 Aug 2026 |
| `stablecoin reserve adequacy` | 0 | none |
| `hawkes redemption stablecoin` | 1 | `mlassst/stablecoin-depeg-risk`, 0 stars, pushed 16 Dec 2026 |

The last two queries are additions, not part of the written gate. They were
added because the gate's own query list did not surface the closest work.
GitHub code search was not used; only repository search. That is a known gap in
this gate.

### The close match

`mlassst/stablecoin-depeg-risk`, MIT licensed, created and pushed 16 Dec 2026,
Jupyter notebook and a Python package. Read from its README and file tree on
20 Dec 2026. It implements:

- redemptions as a compound process with lognormal sizes, Poisson in a calm
  regime and a Hawkes process with an exponential kernel in a stress regime,
  simulated by Ogata thinning
- reserves split into tranches sold in liquidity order, each tranche with a
  haircut, a linear price impact term and a delay before it can be sold
- ruin defined as the first day on which redemptions cannot be paid in full,
  and a coverage ratio used as a price proxy
- 10,000 Monte Carlo paths per scenario with a fixed seed, all parameters in
  one module
- regulatory parameters taken from MiCA, Articles 49(4), 54(a) and 38(1)

Compared with PROJECT_SPEC.md, that is the arrival process, the liquidation
model, the breach definition and the regulatory parameterisation. The
differences that remain are the regulator modelled (MAS draft rather than
MiCA), a C++ core with a numpy reference for cross checking, YAML scenario
configuration with sweeps, and a CLI and report. Those are differences in
engineering and jurisdiction, not in the model.

### Other overlapping work

- `devsoniclk/stablecoin-stress`, MIT, pushed 7 Dec 2026. Hourly redemption
  run stress tests. Cash pays first, other assets sell and settle later, and
  early sales take a fire sale haircut that grows with stress. Deterministic
  scenarios in JSON rather than Monte Carlo. This is the payout waterfall of
  the spec, without the stochastic arrival process.
- `thanatchon36/stablerun`, MIT, pushed 6 Nov 2026, with a working paper and a
  Zenodo DOI. Agent based run model with a redemption queue, a liquidation
  waterfall, and square root and linear price impact, aimed at spillover to the
  Treasury bill market. Larger in scope than this spec and better documented.
- `shanyukollipara/reserve-stress-engine` appeared in web search as a
  balance sheet simulator for redemption, duration, liquidity and counterparty
  shocks. The GitHub API returned 404 for it on 20 Dec 2026, so it was not
  read. Unverified.
- `Miles-GU/stableproof-V2`, a reserve coverage dashboard. Surfaced by web
  search, not read.
- `ainumbers.co` publishes a page titled MiCA Stablecoin Reserve Stress
  Simulator. Not read, and its code availability is unverified.

### Package names

Checked 20 Dec 2026 by HTTP status. All five are free on both registries.

| Name | PyPI | npm |
|---|---|---|
| `pegstress` | 404 | 404 |
| `stablecoin-stress` | 404 | 404 |
| `pegwatch` | 404 | 404 |
| `stablesim` | 404 | 404 |
| `reserve-stress` | 404 | 404 |

`stablecoin-stress` is free on PyPI but is already a GitHub project name, so it
is not a usable name. `pegstress` is free on both and is the name in use.

### Verdict

The gate's pass condition was that nothing public models reserve adequacy under
a redemption run with configurable regulatory parameters.
`mlassst/stablecoin-depeg-risk` does exactly that. The gate fails as written.

The consequence is recorded in `docs/decisions.md` under 20 Dec 2026. In short:
the project continues with its claim reduced to the engineering, every
overlapping repository cited in the README, and no novelty claim of any kind.
This was decided without the builder, who had asked for work to continue
without waiting on answers. It should be reviewed before any public release.

## Gate 2: is the MAS rule set still a draft

Searched on 20 Dec 2026 for the outcome of the Payment Services Act stablecoin
consultation. Query: `MAS Payment Services Act stablecoin consultation October
2026 response outcome legislation`.

Findings, from law firm and trade press summaries of the consultation paper:

- MAS published the consultation paper on 1 Sep 2026 and the consultation
  closed on 16 Oct 2026.
- The paper proposes a stablecoin issuance licence, reserve assets at least
  equal to the par value of stablecoins in circulation, redemption in the
  pegged currency within timeframes MAS will prescribe, and safeguarding of
  customer funds.
- No response paper, no enactment date and no final parameter values were found
  as of 20 Dec 2026.

So the position in PROJECT_SPEC.md is unchanged. The defaults ship as draft
values and the README says so. The specific redemption window is still not a
number MAS has published, which is the reason it must stay a parameter.

### Retry on 22 Dec 2026, against mas.gov.sg

The MAS landing page for the consultation was retrieved. It is a primary
source and it confirms:

- Consultation number P015-2026.
- Published 1 Sep 2026, closing 16 Oct 2026.
- The page states the consultation is closed.
- It carries two PDFs, the consultation paper itself and Annex C, the draft
  amendments to the Payment Services Act. Neither PDF was opened, so paragraph
  level terms below are still secondary.

Still from secondary sources, and marked as such wherever used:

- Reserves worth at least 100 percent of par at all times, including across
  entities under a multi jurisdiction issuance model.
- The paper asks what minimum share of reserves should be held in cash and
  bank deposits, and cites other jurisdictions at 5 to 30 percent for non
  systemic issuers and 40 to 60 percent for systemic ones. This range is the
  reason `cash_floor` exists as a swept parameter rather than a fixed default.
- Paragraph 2.10 confines a licensed issuer to stablecoin issuance alone.
- Paragraph 3.5 asks whether the prohibition on using interest earned on
  customers' monies should remain.

No response paper and no enactment date were found as of 22 Dec 2026, so the
draft status in PROJECT_SPEC.md is unchanged. MAS has still published no
redemption window figure, which is why it stays a parameter with no default.

## Gate 3: confirm the data is reachable and licensed

### MAS API Gateway

`https://eservices.mas.gov.sg/api/action/datastore/search.json` with a
`resource_id` for the daily SGS benchmark yield dataset returned the MAS
maintenance failover page on three attempts on 20 Dec 2026, once with a
connection timeout. `https://eservices.mas.gov.sg/` itself returned 200, so the
host is up and the API path specifically is not serving. Whether the path is
retired or temporarily down is unverified.

Consequence: the exact endpoint set for SGS yields, MAS bill yields and SORA
remains unknown, which is what the gate already said. No endpoint has been
confirmed.

### data.gov.sg

`https://api-production.data.gov.sg/v2/public/api/datasets` returned 200 and a
JSON dataset list with no credentials. Its `query` parameter appeared to be
ignored, since results were unrelated to the search terms, and
`/v2/public/api/search` returned 404. So the API is reachable but dataset
discovery through it is not yet solved.

Resolved on 21 Dec 2026. Two things were wrong with the attempt above. The API
returns 403 to a request that sends no User Agent header, which is also the
likeliest explanation for the blanket 403s PREBUILD_CHECKS.md records against
the novelty research. And the `query` parameter really is ignored, with no
working search endpoint, so the dataset index was paged in full: 563 pages,
5,623 datasets.

One dataset carries everything the gate asked for:
`d_5fe5a4bb4a1ecc4d8a56a095832e2b24`, "Current Banks Interest Rates (End Of
Period), Monthly", published by the Singapore Department of Statistics, which
names MAS as its source and SingStat table M700071 as the table it was adapted
from. It holds SGS bond yields at 2, 5, 10, 15 and 20 years, the 1 year
Treasury bill yield, SORA, and 3 month compounded SORA, monthly from 1988 to
November 2026. The old CKAN style endpoint at
`https://data.gov.sg/api/action/datastore_search` serves it.

`pegstress fetch-data` caches it under `data/cache/` with the retrieval date and
the licence attribution, and every report prints both.

### Licence

Singapore Open Data Licence version 1.0, checked 20 Dec 2026. Confirmed:

- Use requires a conspicuous notice naming the dataset, the access date and the
  source, with a link to the licence.
- Datasets must not be used in a way that suggests any official status or that
  an agency endorses the user or the use.

The example notice given by the licence is of the form: contains information
from {dataset} accessed on {date} from {source}, made available under the terms
of the Singapore Open Data Licence version 1.0 {link}.

Commercial reuse confirmed on 22 Dec 2026 from the licence text itself. It
grants a worldwide, perpetual, royalty free, non exclusive licence to use the
datasets whether commercially or non commercially, requires a conspicuous
notice naming the dataset, the access date and the source with a link to the
licence, and forbids use that suggests any official status or that an agency
endorses the user or the use.

SGX market data is not used, per PREBUILD_CHECKS.md.

## Gate 4: for the second project only

Run 21 Dec 2026, after project 1 reached its definition of done. Queries against
`GET /search/repositories`, plus a web search and direct reads of the
repositories named in PREBUILD_CHECKS.md.

### The premise

PROJECT_SPEC.md's appendix says SAFR "publishes no schema, reference code, test
scenarios or conformance criteria", and the second project was to supply exactly
those as an independent conformance harness. Both halves of that premise fail.

### An official reference implementation exists, gated

Web search on 21 Dec 2026 returned a GitHub page titled `BuildFin-ai/SAFR`,
"Safeguards for Agentic Finance at Runtime", and reporting that a reference
implementation is available and that access to the reference code can be
requested from an MAS address. The GitHub API returns 404 for that repository,
so it is private, access gated, or no longer there. Either way the claim that no
reference code exists cannot be relied on.

Unverified: the repository was not read, and the MAS publication page itself was
not retrieved in this pass. The quoted access route comes from secondary
coverage, not from MAS.

### An unofficial reference implementation already exists, and is public

`cdrc1103/agentic-runtime-governance`, Apache 2.0, created 13 Oct 2026, pushed
28 Nov 2026. Read from its README and file tree on 21 Dec 2026. It describes
itself as an unofficial reference implementation of agentic governance at runtime
based on the SAFR white paper, and it ships:

- the four dispositions, as `src/arg/core/engine/disposition.py` and
  `src/arg/core/models/disposition.py`
- JSON Schemas for the envelope, controls, mandates and audit entries, under
  `schemas/`, with an architecture decision record for the envelope schema
- a conformance matrix, written scenarios and recorded scenario results, under
  `conformance/`, with `docs/conformance.md` and a generator script
- a tamper evident audit chain with an anchor, a verifier script and both SQLite
  and in memory stores
- a controls bundle in YAML with Rego policies, CI, strict typing and a live
  demo

That is the second project's entire deliverable list: schemas, scenarios,
expected dispositions, audit completeness and a minimal reference engine, with
its own disclaimer that it is unofficial and not endorsed by MAS or BuildFin.ai.

### The other named checks

- `MetaMynd/agentsafe-http-gateway` returns 404 from the GitHub API, so it was
  not read and the question of whether its "SAFR 17" label refers to the MAS
  paper is unresolved. Unverified.
- `airmkit` is `thanatchon36/airmkit`, also on PyPI at 0.1.1, a toolkit for the
  MAS Guidelines on AI Risk Management. It has no open or closed issues. Its
  roadmap lives in `docs/FUTURE_WORK.md` and `docs/PLAN.md`, which were listed
  but not read. Note that this is the same author as `stablerun` from gate 1.
- Searches for `agent governance gateway` return hundreds of repositories, with
  several at many hundreds of stars. This is a crowded field, not an empty one.

### Verdict

Fail. The gap the second project was to fill is filled, publicly, by a better
resourced implementation, and an official reference exists behind a request. The
second project should not be built as specced. See `docs/decisions.md`,
21 Dec 2026.

## What this means for the build

Nothing in gates 1 to 3 blocks writing the engine. Gate 1 changes what may be
claimed, and gate 3 changes nothing before week 4. The work proceeds under the
decision recorded on 20 Dec 2026.


## Gate 1b: run 22 Dec 2026, after the Phase B model work existed

Gate 1b replaced gate 1 under the approval recorded in `docs/decisions.md`. It
passes only if no public open source tool combines redemption intensity that
responds to par coverage, reverse stress output that solves for a critical
buffer, and a two tier holder structure with depletion, and none does so with
Singapore reserve assets under the MAS draft.

### Verdict: fails on the mechanisms, passes on the jurisdiction

Tooling limit first. The GitHub API returned HTTP 403, "No linked GitHub
account", on every query from both machines available here, so repository and
code search could not be run. Findings below come from web search and from
reading project pages. `mlassst/stablecoin-depeg-risk` could not be fetched on
two attempts because the fetch service was rate limited on that host, so whether
it has coverage feedback is still unverified. That is the same hole gate 1 had.

**Endogenous redemption intensity is published, in the paper already cited as
the nearest prior art.** Hammerl, arXiv 2508.09429, states that the redemption
intensity carries a feedback term driven by the square of the peg deviation,
reflecting how peg instability accelerates redemptions. The same paper
truncates each redemption at the remaining supply, which is the cap this
repository applies. So the mechanism is not new as an idea, and the difference
here is only the driver: par coverage rather than peg deviation squared.

**Reverse stress frontiers with endogenous feedback exist in open source, in an
adjacent domain.** `RichaShiny/Crypto-Lending-Risk-Simulator` describes
endogenous liquidation cascade simulation, cascade aware Monte Carlo, reverse
stress testing, and a reverse stress frontier across risk thresholds that solves
for critical shocks rather than requiring a shock to be chosen. That is crypto
lending rather than stablecoin reserves, so it is not the same artefact, but the
combination of feedback and a solved frontier is clearly not unheard of.

**Adjacent stablecoin tools found or confirmed on this pass.**
`Miles-GU/stableproof-V2` is a dashboard for reserve coverage and redemption
liquidity stress. AINumbers publishes a MiCA Article 36 reserve stress simulator
running a thousand paths over ninety days with a coverage fan chart and a breach
probability curve, though its redemption path is a linear increase rather than
anything endogenous. `devsoniclk/stablecoin-stress` was already known.

**What still holds.** Nothing found applies any of this to Singapore reserve
assets under MAS consultation paper P015-2026, and nothing found pairs it with a
parallel compiled core cross checked against a Python implementation.

### Consequence for the claim

Criterion (a) fails, so no claim of a new mechanism may be made anywhere. The
claim shrinks to jurisdiction and engineering, and the README and
`PROJECT_SPEC.md` were rewritten to match. Coverage feedback is to be described
as an implementation of a published mechanism with a different driver, never as
a contribution.


## Gate 1b revised, 22 Dec 2026, after reading the competitor's source

The gate 1b verdict above was written without having read
`mlassst/stablecoin-depeg-risk`, because two fetch attempts were rate limited.
It has now been cloned and read. The verdict changes.

### What that repository actually contains

428 lines of Python across `src/`, plus notebooks, tests and data. Read in full
at commit HEAD on 22 Dec 2026.

- `src/withdrawals.py` holds the arrival process. `simulate_hawkes_times` is
  Ogata thinning with `bound = mu + excitation` and nothing else. There is no
  multiplier, no state from the reserve, and no argument through which coverage
  or price could enter. Its clustering is self excitation alone.
- Searching the source for feedback, endogenous, depletion, direct share,
  reverse stress, critical and bisect returns nothing in `src/`. The only hits
  are two README lines describing the coverage ratio as a price proxy.
- The coverage ratio there is an output, used as an arbitrage bound on price. It
  does not feed back into redemption intensity.
- It is pure Python with no compiled core.

So the nearest open source competitor does not have coverage driven redemption
feedback, depletion, a two tier holder structure, or a reverse stress solver.

### One thing it has that this does not

`src/reserves.py` carries a reflexive haircut: `stressed_haircut` is
`haircut + reflexive * stress`, so stress widens the haircut on every tranche.
That is a reflexivity channel through the asset side rather than through
arrival intensity, and this repository has no equivalent. It is a better idea
than anything added here on 22 Dec and is on the work queue.

### Revised verdict

Criterion (a) holds for stablecoin redemption specifically, and the earlier
"fails on the mechanisms" was too harsh on one point and right on another.

- No public open source stablecoin tool found implements redemption intensity
  that responds to the issuer's own state. Verified by reading mlassst's source
  rather than its README, and from the project pages of
  `devsoniclk/stablecoin-stress`, `Miles-GU/stableproof-V2` and the AINumbers
  MiCA simulator, whose redemption path is a linear increase.
- The mechanism is still published research. Hammerl, arXiv 2508.09429, carries
  it, driven by the square of the peg deviation. That has not changed and no
  claim of a new mechanism may be made.
- `RichaShiny/Crypto-Lending-Risk-Simulator` still pairs endogenous feedback
  with a reverse stress frontier, but for liquidation cascades in crypto
  lending. It models no redemption and no issuer reserve, so it is not the same
  artefact.

The defensible position is therefore narrow and worth stating exactly: this is
an open source implementation, for stablecoin reserve redemption, of mechanisms
that exist in the research literature but were not found implemented in open
source for this problem, applied to Singapore reserve assets under
P015-2026, with a parallel compiled core. Implementing published work nobody has
implemented openly is worth something. It is not a discovery.

The remaining hole is unchanged: the GitHub API returns HTTP 403 without a
linked account, so neither repository search nor code search could be run, and
every negative above rests on web search plus the repositories actually read.


## Gate 1b run properly, 22 Dec 2026, with GitHub access

A GitHub account was connected, so repository search and code search ran for the
first time. Authenticated as vijayy-exe. This is the run the two earlier
attempts were standing in for.

### Verdict: fails on both criteria

Not narrowly. The combination gate 1b was written to protect is already public,
and in a broader form on the behavioural side.

### What code search found

Nothing. Queries for `hawkes redemption`, `redemption_intensity`,
`coverage_sensitivity`, `reverse_stress stablecoin`, `critical_reserve_ratio`
and `stablecoin reverse-stress` return either no results or results from
unrelated domains: a Solidity collateral contract, an NVIDIA library, a physics
repository. Multi term code search is an AND across all terms and returns
nothing for every phrase tried, so this is weak evidence of absence rather than
strong.

### What repository search found: PegGuard

`madhupolluru/IS4228-TeamBulge-PegGuard`, cloned and read on 22 Dec 2026. 2,332
lines of Python across `pegguard/`, plus a Streamlit front end and a live
deployment. IS4228 is an NUS module, Information Technology and Financial
Services, so this is a student team project for a Singapore university course.

It has, in its own code:

- **Coverage driven panic feedback, in the same functional form as this
  repository's.** `pegguard/engine.py` carries `panic_sensitivity`, documented
  as extra redemptions per one percentage point below par, and computes
  `under = max(0.0, 1.0 - signal)` then `panic = 1.0 + panic_sensitivity *
  under * 100`. That is the multiplier implemented here, arrived at
  independently, and it cites Diamond and Dybvig (1983) for it.
- **A choice of signal**, `panic_signal`, either true coverage or the market
  price. That is both of the drivers implemented here on 22 Dec, as one
  parameter, plus a `panic_lag_days` this repository does not have.
- **The MAS framework.** A T+5 redemption window labelled as MAS, per asset MAS
  eligibility flags in `pegguard/reserves.py`, and simplified GENIUS, MAS, MiCA
  and Hong Kong reserve checks side by side.
- **A survival frontier.** `survival_frontier` returns `max_run_holds` over a
  rate shock by run size grid, drawn as a breaking point heat map. That is
  reverse stress output solving for a threshold rather than requiring a shock to
  be chosen.
- **Monte Carlo**, over the assumptions nobody knows precisely: liquidity, fire
  sale discounts, price impact, run size and recovery.
- Several things this repository has no equivalent of: a secondary market price
  with a required return and a fear premium, spillover, interest accrual, and a
  deployed interface.

### What PegGuard does not have

Checked by reading its source, not its README.

- **Stochastic arrival times.** Its intra horizon schedule is deterministic, a
  front loaded decay that sums to one. Its Monte Carlo redraws assumptions, not
  arrival times. There is no Poisson or Hawkes process anywhere in it, so
  clustered arrivals and their effect on the tail are genuinely absent.
- Holder depletion, a direct redeemer share, or any two tier holder structure.
- A compiled core, property tests, sanitizers or a cross checked second
  implementation.

### The other repositories cloned

- `AAH20/mica-stablecoin-reserve-auditor`, 12 files, standard library only, a
  MiCA proof of reserve and liquidity stress tester with a thirty percent single
  day run. No feedback and no stochastic arrivals.
- `karimmd/stablecoin-redemption`, a single file, artefacts for a manuscript.

### Consequence for the claim

The honest position is now narrow, and it is not about feedback, reverse stress
or Singapore. All three are public in PegGuard. What is left:

- A stochastic, clustered arrival process, which PegGuard does not have and
  which is what makes a tail rather than a scenario.
- Depletion of the redeemable base and a two tier holder structure.
- The engineering: a parallel C++17 core cross checked against a Python
  implementation of the same model, property tested invariants, sanitizer clean
  tests and a reproducible benchmark.

PegGuard is broader on behaviour and regulation. This is deeper on the arrival
process and on engineering. Neither statement should be dressed up as more than
it is, and nothing here may be described as new.
