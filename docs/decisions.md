# Decisions

Newest first. Each entry states the options, the tradeoff and the choice.

## 22 Dec 2026: Vijay approved continuing, and gate 1b replaces gate 1

Gate 1 failed on 20 Dec 2026 and `HANDOFF.md` recorded that the decision to
continue was not the builder's to make alone. On 22 Dec 2026 Vijay reviewed the
gate 1 finding and the prior art and directed that the project continue and be
taken further. That is the approval `NEXT_PHASE.md` requires, recorded here.

What this approval does and does not settle. It settles that the work goes on
and that the engineering stands on its own. It does not make gate 1 pass, and
nothing here may be claimed as first, only or novel. The original gate 1 pass
condition is retired because it cannot be met: `mlassst/stablecoin-depeg-risk`
models Hawkes redemptions against tranched reserves and that is published.

Gate 1b replaces it, with a narrower and harder test. It passes only when no
public open source tool combines redemption intensity that responds to par
coverage, reverse stress output that solves for a critical cash buffer, and a
two tier holder structure with depletion, and none does so with Singapore
reserve assets under the MAS draft. The test is on open source tools, not on
the research literature, where endogenous redemption and fire sale loops are
well covered. The reading list is in the README.

Gate 1b is not run yet. It is run after the Phase B model work exists, because
until then there is nothing to compare. Options considered and rejected: run it
now against the plan, which would test an intention rather than an artefact;
and drop the gate, which would leave the claim unchecked.

## 20 Dec 2026: continue after gate 1 failed

Gate 1 found `mlassst/stablecoin-depeg-risk`, pushed four days earlier, which
models the same thing: Hawkes redemptions with lognormal sizes, tranched
reserves with haircuts, price impact and settlement delays, ruin on the first
unpaid day, and regulatory reserve rules as parameters. Details and the other
overlapping repositories are in `docs/prebuild.md`.

Options:

1. Abandon the project and pick a different one, which is what
   PREBUILD_CHECKS.md says to do on a direct match.
2. Continue, drop every claim about the model being new, cite the overlapping
   work in the README, and rest the project on what is actually different: a
   C++17 Monte Carlo core with a numpy reference implementation for cross
   checking and a published speedup, MAS draft parameters rather than MiCA, and
   YAML scenario configuration with parameter sweeps.
3. Change the subject inside the same code, for example to multi issuer
   contagion, which PROJECT_SPEC.md puts out of scope.

Tradeoff: option 1 is the honest reading of the gate, and it throws away a spec
that is otherwise sound. Option 2 keeps the work but the project can then only
be presented as an implementation exercise, not as new modelling, and a
reviewer who finds the prior art will judge it on the C++ and the testing
rather than on the idea. Option 3 is scope drift into a harder problem with no
gate run against it at all.

Chosen: option 2, with the claim in PROJECT_SPEC.md reduced further. The
project was always forbidden from claiming novelty, so option 2 changes the
pitch rather than the code, and option 3 is ruled out by the spec itself.

This was decided without the builder present, on a standing instruction to keep
working rather than wait for answers. It is the one decision here that a person
should overrule if they disagree, and it should be settled before anything is
published.

## 20 Dec 2026: simulation time is continuous, reported on a daily grid

The spec describes arrivals in continuous time, settlement lags in days and a
redemption window in days. Options were a fully continuous event driven loop, a
fixed daily step with arrivals aggregated into the step, or continuous arrivals
with a daily settlement and reporting grid.

Chosen: the third. Hawkes arrival times are generated in continuous time by
thinning, because clustering is the point of the model and a daily bucket would
hide it. Settlement, payment and breach checks happen on a daily grid, because
lags and the regulatory window are quoted in days. Step length is a parameter
so the grid can be made finer.

## 21 Dec 2026: the second project is not built

Gate 4 failed. `cdrc1103/agentic-runtime-governance` already publishes, under
Apache 2.0, the schemas, conformance matrix, scenarios, disposition engine and
tamper evident audit log that the SAFR harness in PROJECT_SPEC.md's appendix was
to supply, and an official reference implementation appears to exist behind a
request to MAS. Detail in `docs/prebuild.md`.

Options: build it anyway as a second implementation; narrow it to something the
existing work does not cover; or drop it.

Chosen: drop it, and record why here rather than quietly letting it sit in the
appendix. Building a second unofficial SAFR reference three weeks behind a
better resourced one, in a field with several gateway projects at many hundreds
of stars, is not a good use of the time. If something in this direction is still
wanted, the honest starting point is to read the existing implementation, find a
real gap, and gate that instead.

This is a recommendation, not a decision anyone is bound by. Like the gate 1
decision above, it was taken without the builder present.

## 21 Dec 2026: yields come from data.gov.sg, and are context rather than input

Gate 3 wanted SGS yields, MAS bill yields and SORA from the MAS API Gateway. The
Gateway served a maintenance page on every attempt on 20 and 21 Dec 2026, so the
fallback named in PREBUILD_CHECKS.md is used: dataset
`d_5fe5a4bb4a1ecc4d8a56a095832e2b24` on data.gov.sg, published by the Singapore
Department of Statistics, which names MAS as its source. It carries SGS bond
yields at two, five, ten, fifteen and twenty years, the one year Treasury bill
yield, SORA and three month compounded SORA. The cache records the retrieval
date and the licence attribution, which the report prints.

Worth recording for whoever reads PREBUILD_CHECKS.md next: that document says
every novelty API call returned HTTP 403. The data.gov.sg API returns 403 to a
request that sends no User Agent header. The 403s were probably the client, not
the service.

The second half of this decision: published yields do not feed the simulation.
The model has no inflows, so no yield can change any figure, and the report says
so rather than listing yields where a reader would assume they were inputs.
Accruing yield would contradict the invariant that reserve assets never rise and
would be a change to the model the spec describes, not a detail.

## 21 Dec 2026: the shipped scenarios assume a five day redemption window

The consultation draft says MAS will specify the redemption window and does not
give a figure, and the loader refuses a scenario with no window set, so a
shipped scenario has to assume one. The definition of done requires
`pegstress run scenarios/base.yaml` to work with no arguments, so the base
scenario carries a value.

Chosen: five days, labelled in the file and in the report as an assumption
rather than a draft value. `scenarios/sweep_window.yaml` sweeps one to ten days,
which is the honest way to present a parameter nobody has published. Anyone
reading a single number from the base scenario is reading an assumption, which
is why the report prints the label next to it.

A result worth noting: in the severe scenario the breach probability stops
falling once the window passes three days, because the longest settlement lag in
that reserve is three days. Past that point the binding constraint is the
balance sheet, not the window.

## 21 Dec 2026: one invariant from the spec is restated, because it is false

PROJECT_SPEC.md lists as an invariant that par coverage is monotonically non
increasing in the absence of inflows. With coverage measured as assets over
outstanding liabilities, that is not true above one. Paying a redemption at par
takes the same amount off both sides, and for assets A, liabilities L and a
payment x, (A - x) / (L - x) is greater than A / L exactly when A is greater
than L. An issuer holding 110 against 100 that pays 50 moves from 1.10 to 1.20.

Options were to measure coverage against the opening circulation instead, which
makes the invariant hold because assets only fall, or to keep the economically
meaningful ratio and restate the invariant.

Chosen: keep assets over outstanding liabilities, because that is the number
that answers whether the remaining float can be met, and test the two true
statements instead:

- reserve assets at book never rise, there being no inflows in this model
- coverage never rises while it is at or below one, which is the regime a
  breach can happen in

A third, stronger property is tested alongside them: cash, proceeds in flight,
unsold face value, cumulative payouts and cumulative liquidation cost always sum
to the opening reserve. That is the strict form of the spec's rule that payouts
cannot exceed what was liquidated plus the starting cash.

## 21 Dec 2026: cumulative demand is capped at the circulation

The arrival process does not know how many tokens are left outstanding, so on a
heavy path it can ask for more than exists. Options were to leave it, to
truncate demand at the circulation, or to make the intensity depend on the
remaining supply.

Chosen: truncate. Cumulative admitted demand stops at the circulation, with the
arrival that crosses the line admitted in part. Nobody can redeem more than is
in circulation, so uncapped demand makes par coverage meaningless. Making the
intensity depend on remaining supply is the better model and is not built,
because it changes the arrival process the spec asks for.

`PathResult` reports both counts: `arrivals` is what the process produced and
`arrivals_admitted` is what the cap let through. A large gap between them means
the scenario is asking for a run larger than the whole float.

## 21 Dec 2026: a path runs one redemption window past the horizon

Arrivals stop at the horizon, but settlement, payment and breach checks carry on
for a further `redemption_window_days`. A request arriving on the last day of
the horizon has the whole window to be paid in, and stopping the loop at the
horizon reported such requests as met when they never were. This was a bug found
by inspecting week 1 output, not a modelling preference.

## 20 Dec 2026: cash is a bucket, not a special case

The spec says cash liquidates instantly with no haircut and is paid out first.
Rather than special casing a cash balance, cash is a bucket with a zero
haircut, no price impact and no settlement lag. The cheapest first rule then
selects it before anything else without needing to know what it is, and a
scenario can hold several cash like buckets at different banks.

Sales are ranked by the unit cost of raising what is still wanted, with a
shorter settlement lag breaking a tie. Lags are otherwise respected only in
when the proceeds arrive. Ranking by cost and lag jointly would need a view on
how urgently the cash is needed, which is a treasury policy the spec does not
specify.

## 20 Dec 2026: unmet demand carries forward rather than being dropped

A redemption that cannot be paid today is not cancelled. It stays in a queue
and is paid when proceeds arrive. A breach is recorded when a request has been
outstanding for longer than the redemption window, measured from its arrival
time, not from the start of the path. The alternative, dropping unpaid demand
at the end of each step, would make peak unmet demand depend on the step length
and would understate breaches.
