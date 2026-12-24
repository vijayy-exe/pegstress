# Decisions

Newest first. Each entry states the options, the tradeoff and the choice.

## 24 Dec 2026: below par reserves, and the fix search

The second simulated sceptic found that a reserve of 991 against 1,000 coins passes:
the miss rule, fixed before any result, allows up to 1% of coins unpaid. The rule is
kept, since changing it after seeing results is what the rules forbid. Instead:

- When the reserve is less than the coins issued, the verdict sentence says it cannot
  pay every coin if all are asked back, on the page, in `pegstress check` and in the
  report.
- Coins still unpaid when the run ends are called unpaid, not late.
- A fix is never shown if it leaves the reserve below the coins issued. This only
  removes fixes; it changes no verdict.
- The fix ladder now reaches 100% of coins. At 80% it missed that moving every bill
  to cash passes a one day deadline, and said nothing passed.
- Added cash is always costed as bill interest given up, even when small. It was shown
  as "No interest given up", a sentence meant for moving money between banks.
- A shortfall under 2% of coins is shown to two decimals, so a miss never reads as
  exactly the 1% bar.

## 24 Dec 2026: changes after the first simulated users

Three simulated users, fresh agents given only the page or README, tried the page.
These are simulated, not user research. What changed, and why:

- **Opening setup.** The page now opens on USDC with a run twice as bad and two
  business days, the US OCC rule. The earlier opening, March 2023 pace and five days,
  gave "Depends on assumptions", which read as vague to the first screen. The new one
  misses for a stated cause and has two fixes. The answer is written into the page,
  so it shows at once, and a test checks it against pegstress/product.py.
- **Run labels.** They now say "on average", and how often every coin is asked for:
  1 run in 10 at twice, most runs at three times. The old labels read as the size of
  every run.
- **No serious miss.** A run can pay a little late and still be under the 1% bar. The
  page said "No test run missed" beside a "first missed deadline" mark. Now it says
  no run missed by more than 1% of coins, states what was late, and marks the first
  late payment.
- **Matters most.** When every one of the 24 settings gives the same verdict, no
  input is named. Naming one was true of the numbers but misleading.
- **Fix text.** "Try a bigger reserve" was dropped: it was wrong for a reserve already
  at 200%. Kinds of change that never passed are now named. Added cash is costed as
  what it would earn in bills, and says so.
- **Inputs.** A bad amount now marks the verdict out of date and stops the test,
  instead of leaving the old verdict up. An unreadable link says so. A coins row
  given twice is refused. The report names the data source.

No modelling assumption changed. No threshold changed.

## 24 Dec 2026: product defaults, costs and old links

- **Opening example.** The page opens on the USDC reserve of 31 Jan 2023 with its
  Silicon Valley Bank deposit locked, a run like March 2023 and five business days.
  It is dated and public, and its verdict turns on an unmeasured input, which shows
  the "Depends on assumptions" case. A made up mix that passes was the other option;
  it shows less.
- **Fix ladder extended to 80% of coins.** At 50% a one business day deadline found
  no fix at all, though moving every bill to cash passes. The ladder was fixed before
  results otherwise; this was found while checking the command line, and is a change
  of search range only. The rule for showing a fix is unchanged.
- **Costs.** A fix's yearly cost is the amount moved times the yield given up: bills
  at the 3 month bill rate, notes at the 2 year rate, overnight loans at SOFR. Cash
  and a frozen deposit are assumed to earn nothing. Added cash is costed at the bill
  rate, as money that could have been in bills. Rates are for 22 Dec 2026. This is a
  rough guide, not a funding cost.
- **Old links.** Version 2 links (`#mix=...&run=...&days=...`) open as the matching
  reserve in the new page. `#v1` opens `v1.html`. New links carry the reserve itself.
- **Wrong earlier, fixed here.** The page first guessed weekdays from the pattern of
  open days. Both engines now carry the weekday of each day.

## 24 Dec 2026: product verdict rules, fixed before any result

Written before the product test was run on any reserve. The rules live in one place,
`pegstress/product.py`, and are copied into the page by a script, with a test that the
copies match.

- A serious miss is more than 1% of coins unpaid past the deadline, as in version 2.
- The test runs 4,000 paths at the calibrated inputs, and 24 draws of the uncertain
  inputs at 500 paths each. Fixed seeds throughout.
- The chance of a serious miss is read at the reserve as entered, not as a buffer.
- Pays on time: chance at or below 0.5%. Close to the limit: above 0.5% and at most 1%.
  Misses the deadline: above 1%. The 1% line is the target from version 2. The 0.5%
  line gives a margin of about three standard errors of 4,000 paths at 0.5%.
- The verdict uses the calibrated chance. If the chance averaged over the 24 draws falls
  in a different band, the verdict is "Depends on assumptions", and the page names the
  input whose draws move the chance most (largest correlation in absolute value).
- A fix is shown only if both its calibrated and its averaged chance are at or below
  0.5%, so a shown fix never reads "Close" or "Depends".
- The draws use a small portable generator (mulberry32), written the same way in the page
  and in Python, so the page, the command line and the report give the same numbers.

Options not taken: a single band at 1%, which gives no warning near the line; and using
the averaged chance for the verdict, which would hide what the best estimates say.

A 24 hour deadline is not offered. The engine counts deadlines and settlement on one
calendar, either business days or every day. A 24 hour clock that runs through a weekend
while sales cannot settle needs both at once, and the engine does not model that.

Holdings of the same kind are merged before the test: two rows of bills are one market,
and selling from either moves the same price.

## 24 Dec 2026: third review round

A third reviewer checked the second round's fixes. It found no critical issue and
recomputed every main figure from docs/answer.json. Fixed: two sentences said an
averaged answer "comes from" the top of a range, where the effect is graded or near an
edge; they now give the subset's resampled range and the answer at three caps. The
demo footer said every example reserve came from a published report, which is true
of two of four.

Not changed, with reasons:

- The core's guard on expected requests ignores scheduled amounts and feedback.
  Scheduled amounts are a fixed list, not a rate, and feedback strength is bounded by
  its own check, so neither can make a path loop for ever.
- "e-money tokens" is the term MiCA uses, so it stays as a quotation of the law.
- A comment says the numpy reference bisects and another says it uses golden section
  search. Both are right: it bisects for the size of a sale and uses golden section
  for the largest useful sale.
- The reviewer could not fetch the OCC rule from federalregister.gov. Its citation is
  unchanged from the earlier fact check, which read it.

## 24 Dec 2026: second review round

Fresh reviewers checked the fixes above. Fixed: finite but absurd inputs that still
hung or overflowed (tiny steps, huge rates, lags of billions of days); selling the same
asset again within one raise, which beat the single sale optimum, now each asset sells
once a raise; a caveat that said nothing moves the buffer when no buffer was enough;
a merged count of draws that need more than 1 point (27%) with those that need the
full amount (23%); a description of PegGuard's replays as starting from the last
report before each, which holds for two of its four events; and several citations.
The demo now shows the averaged answer under the calibrated one.

A second statistical review found no wrong number but four things said too little.
Fixed: the documents now say that at the March 2023 pace the frozen reserve's averaged
answer comes from branching ratios above 0.8 and is about zero at or below 0.8; that
the two year notes answer at twice the pace rests on price impact above five times its
calibrated value; and they give a 95% range for each averaged answer from resampling
the 100 draws. The averaged answer is described as keeping the chance at or below 1%
averaged over assumed distributions, not as the answer outright. Each draw's inputs
and curve are saved in docs/answer.json so the averages can be checked without a
rerun. Smaller points fixed: the importance sampling claim is checked row by row; the
Monday share is described as first shortfalls of any size; the frozen share is read
from the reserve file; the merge section says what else moves with the window.

Not changed, with reasons:

- The pace input's spread uses the Poisson error of 104 events. Under clustering a
  count varies more, by about 1/(1 - n), so this range is too narrow at high n.
  Widening it would make the high n draws, which already drive the averaged frozen
  answer, more extreme. Left as is and stated here; the effect is unverified.

- The numpy reference agrees with the core to about 1e-8 once price pressure is above
  zero, because its golden section search stops near the square root of machine
  precision. The tests allow for this; nothing claims exact agreement there.
- With no impact memory between days, a sale on each new day is priced as if no
  earlier sale happened. That is what a half life of zero means, and it is stated.
- The demo uses 20 draws of 500 paths where the study uses 100 of 4,000, so its
  averaged figures differ a little. The page says so.

## 24 Dec 2026: independent review, what was fixed and what was not

Four reviewers worked separately before release: a statistician, a C++ and Python
engineer who worked three cases by hand, a treasury reader using only the README and
the demo, and a fact checker who opened every source. Each finding was checked here
before it was acted on. The statistician's main simulation was rerun with new seeds
and gave the same conclusion (a true 0.5 read as 0.21 on average, coverage 50%).

**The clustering headline was wrong.** The entry below calls clustering at the hourly
scale weak. At the size of the March 2023 fit, about 104 events, the estimator reads a
true branching ratio of 0.5 as about 0.15 to 0.2, close to the real fit, so the data
cannot tell weak clustering from moderate. The estimator check now includes that
regime, and every document says not identified instead of weak. The time rescaling
comparison was also dropped as evidence: both models fail the test outright.

**The central answer hid the uncertainty.** For the frozen deposit, the calibrated
inputs give no buffer at the March 2023 pace, but a large share of input draws need
the full amount. Options: (a) report the calibrated answer with a percentile range,
(b) add the chance of a serious miss averaged over the draws and the buffer that
brings it to 1%. Chosen: (b), beside (a). It treats the input ranges as beliefs, which
is stated. Draws went from 40 to 100, since the 95th percentile from 40 was unstable.

**The 30 day run decides the frozen answer.** For locked assets the miss is set by
total demand against what can be reached, so the deadline barely matters and run
length does. Options: (a) a different fixed horizon, which would be as arbitrary, (b)
keep 30 days and show 45 and 60. Chosen: (b), with the answer framed as a sum.

**The merge window.** 60 minutes was chosen after seeing the data and sets how much
the total asked for varies. It is kept, and the answer is shown at 10 minutes and 6
hours too.

**Clustering draws changed the run size.** The draws used baseline equals rate times
one minus n, which holds only once the process has run a long time. Paths start
empty, so high clustering gave a smaller run (73 requests against 101 at n of 0.95).
Draws now hold the expected count over the run fixed, exactly. The central draw is
unchanged.

**The buffer search drew a line across a jump.** It now refines to steps of 0.05
points and reports the step. A bootstrap resample whose curve never reaches the
target counts as above the grid instead of being dropped.

**Engine faults, fixed:** NaN and infinity passed validation and could hang or give a
silent zero; an exception in a worker thread killed the process; one raise with no
impact memory could sell the same asset in chunks, each priced as if alone. Pressure
now builds within a raise in all three engines. Selling in chunks still raises more
than one sale of the same size would, because each sale is priced at the pressure so
far; that is the model's convention for any half life, and `assets_at_liquidation_value`
is a one sale figure.

**Not changed, with reasons:**

- With the calendar off, a request with a fractional deadline is checked on the next
  grid point, so a payment up to one step late counts as on time. Every published
  result uses the business calendar, where deadlines fall on whole days. Documented in
  `docs/model.md` instead.
- Schedule arrivals past a fractional horizon, and extra schedule days dropped
  silently. Replays use whole day horizons equal to the schedule length. Recorded as a
  limit.
- The reflexive haircut agreement test uses loose relative tolerances. Its result is
  not used by any answer here.
- Selling ahead of a weekend. The one day result is labelled as a result of the sell
  on demand rule; the policy itself is not modelled.
- Importance sampling in one pass with tilted sizes. Not built; the study says so.
- Collapsing the version 1 section of the demo, from the treasury review. Charts drawn
  inside a closed section get no width. It is labelled as made up inputs instead.
- Demo links to `docs/` on the main branch fail until the merge. They are checked
  after it.
- `docs/predictions.md` gives a BUSD archive address that redirects. It was fixed in
  advance and is not edited; the correction is in `docs/replays.md`.

## 24 Dec 2026: what the burn data could and could not settle

**Supply dates.** `data/external/usdc_supply_daily.csv` correlates 0.28 with
Ethereum burns date for date and 0.74 with one day of shift (`docs/data.md`). Options:
(a) shift the series, (b) keep it and report both. Chosen: (b) for anything fixed in
advance. `docs/predictions.md` named the series as it was, so the replay uses it, and
`docs/replays.md` shows the shifted replay beside it. Version 1 placed each daily
outflow one day late.

**Event scale.** Raw burns cluster within minutes (branching ratio near 0.86) because
one redemption is executed as many transfers. A deadline is days, so the scenario uses
burns merged within 60 minutes, where clustering is weak (0.15, interval 0 to 0.95).
Options: (a) raw burns, which would put operational batching into a run model, (b)
merged events, (c) daily totals, too few to fit. Chosen: (b). The merge window was
chosen after the raw fit was seen; `docs/analysis_plan.md` lists it as a change.

**Sizes.** A lognormal fitted to the merged March 2023 events has a mean near 98% of
supply, driven by the tail. Options: (a) lognormal, (b) resample the 104 observed
sizes. Chosen: (b). It cannot draw an event larger than the largest observed, 7.5% of
supply, which is stated where it is used.

**Run scale.** `pegstress buffer --scale k` multiplies the baseline rate only. The
expected count is baseline over one minus the branching ratio, so this multiplies the
run by k and leaves clustering unchanged. An earlier draft also multiplied the
excitation, which would have made a larger run more clustered. No published result
used that path, since every answer rebuilds the rates in `draw()`;
`tests/test_answer.py` now checks both properties.

**Frozen assets.** See the limit in `docs/model.md`: cheapest first would sell a zero
cost asset that settles after the deadline first. Options: (a) a deadline aware sale
policy, (b) mark frozen assets with a 99% haircut and a long lag so they go last.
Chosen: (b) for this release, because (a) changes the policy all three engines share.

## 24 Dec 2026: price impact that lingers

Version 1 priced each sale as if the market had recovered from the one before. That
understates the cost of selling day after day, and the model note said so.

Options. (a) A pressure for each asset, the share of it sold recently, decaying with
a half life; a sale is priced at the impact of pressure plus its own size. (b) A
full transient impact kernel in the style of Obizhaeva and Wang, pricing each unit
at the impact accumulated when it trades. (c) A daily volume limit for each asset.

Chosen: (a). It needs one parameter, `simulation.impact_half_life_days`, reduces
exactly to version 1 at zero, and keeps the selling cap in closed form. (b) is more
faithful within a sale but adds a second impact parameter that nothing public can
fix. Pressure decays on every simulated day, open or not, on the view that a market
goes on absorbing earlier sales over a weekend. Zero stays the default so every
version 1 scenario gives the same result, and `tests/test_impact_memory.py` checks a
case worked by hand in the core and the reference; `tests/test_explorer.py` checks the
browser engine path by path.

Older entries are kept as written. They mention files since removed or moved to
`docs/history`, and some of their claims are corrected in the first entry.

## 22 Dec 2026: an audit of this repository's own claims

Eight things here were wrong.

1. **Assets were sold twice.** Proceeds on their way were not counted, so the same
   demand triggered a new sale each day until the first one settled. The core and
   the reference had the same mistake, so their agreement did not show it.
   Agreement catches slips in code, not a shared misunderstanding.
   `tests/test_settlement.py` now has cases worked by hand.
2. **numpy is not 3.62 times faster than the core at arrivals.** The timing
   included building a Python object per arrival. Timed fairly the two are close to
   level on one thread. See `docs/benchmarks.md`.
3. **The clustering comparison was not matched.** The long run formula for expected
   arrivals was used on a thirty day horizon and overstated the clustered case by
   about fifteen percent. The exact finite horizon formula is used now, and the
   effect of clustering came out larger.
4. **Another tool does have clustered arrivals.** `mlassst/stablecoin-depeg-risk`
   uses a Hawkes process. This was recorded in one place and denied in others.
5. **MAS has published a window.** Five business days, in the framework of 15 August
   2023. The model now counts business days.
6. **The cash share does matter.** It hardly changes the chance of a miss but
   changes its size a great deal. Only the chance was being counted.
7. **The USDC depeg was not reproduced.** The level was matched by tuning a premium
   and the timing was off by more than a week.

8. **Rounding was counted as a missed deadline.** About one miss in a hundred on the
   severe scenario was a millionth of a dollar left on a paid request. It surfaced
   when the core and the browser engine disagreed on the date of one miss on a
   different processor. A miss now has to exceed one part in a billion of the float.
   The sensitivity ranking had a similar flaw in how it broke ties, also fixed.

Chosen: one script, `bench/study.py`, runs every experiment and asserts each claim
it prints. A third implementation, in the browser, is compared with the core path
by path.

## 22 Dec 2026: gate 1b run properly, and the claim cut to what is left

A GitHub account was connected and gate 1b ran with repository and code search
for the first time. It failed on both criteria, not narrowly.

`madhupolluru/IS4228-TeamBulge-PegGuard`, an NUS IS4228 course project with a
live Streamlit deployment, was cloned and read. It has coverage driven panic
feedback in the same functional form as the driver implemented here hours
earlier, computed as one plus a sensitivity times the shortfall below par, and
it cites Diamond and Dybvig (1983). Its `panic_signal` lets holders watch either
true coverage or the market price, which is both drivers added here as a single
parameter, with a reaction lag this has no equivalent of. It applies the MAS
redemption window and per asset MAS eligibility. Its `survival_frontier` solves
for the largest run that still pays on time across a rate shock grid.

So three things this repository had been treating as its own are not: coverage
feedback, reverse stress output, and the Singapore framing. The full record is
in `docs/prebuild.md`.

What survives, checked by reading PegGuard's source rather than its README:

- A stochastic, clustered arrival process. PegGuard's intra horizon schedule is
  a deterministic front loaded decay and its Monte Carlo redraws assumptions
  rather than arrival times, so there is no Poisson or Hawkes process in it and
  the effect of clustering on the tail is absent.
- Depletion of the redeemable base and a direct redeemer share.
- The engineering: a parallel compiled core, a second implementation to cross
  check it, property tested invariants, sanitizer clean tests, reproducible
  benchmarks.

The claim in `PROJECT_SPEC.md` and the README were rewritten to say only that,
and to say plainly that PegGuard is broader on behaviour and regulation while
this is deeper on the arrival process and the engineering.

Options considered and rejected. Dropping the project, which would throw away
work that stands on its own as engineering and as a stochastic model PegGuard
does not have. Keeping the earlier wording, which gate 1b exists to prevent.
Narrowing the gate until it passed, which is the failure mode the gate was
written against and was explicitly ruled out when it was written.

Worth recording for its own sake: the nearest competitor on every axis is a
student course project from the market this work is aimed at. That is the bar,
and it is higher than the earlier gates suggested.

## 22 Dec 2026: a reflexive haircut, borrowed from the competitor

Reading `mlassst/stablecoin-depeg-risk` for gate 1b turned up one idea this
repository did not have and should. Its `stressed_haircut` is
`haircut + reflexive * stress`, widening every tranche's haircut as stress
rises. That is reflexivity through the asset side, where everything added here
on 22 Dec acts on the arrival side.

Taken, with attribution in `core/include/pegstress/types.hpp`, the README and
`docs/prebuild.md`. Pairing it with intensity feedback closes the loop in both
directions: redemptions force sales, sales widen haircuts, wider haircuts lower
what the reserve can realise, and that draws more redemptions.

Stress is driven by par coverage at book, not by liquidation value. That is
deliberate and not a shortcut: liquidation value already depends on the haircut,
so driving stress from it would make the haircut depend on itself within a
single step. Book coverage has no such loop.

What it does, at 6,000 paths on `scenarios/feedback.yaml` with intensity
feedback off: breach runs 0.0385 at a reflexive coefficient of zero, 0.0392 at
0.05, 0.0405 at 0.15 and 0.0422 at 0.30, with mean liquidation cost rising from
2.64 to 3.13 percent of the float. On its own the channel is weak. With
intensity feedback at 0.7 as well, breach reaches 0.0815 against 0.0790 for
intensity feedback alone, so the two are close to additive rather than
amplifying each other.

That is worth saying plainly because the two sided loop sounds like it should
compound and here it does not. The asset side moves the cost of selling by
tenths of a percent of the float, while the arrival side moves how much gets
redeemed at all, and the second dominates.

## 22 Dec 2026: a second feedback driver, and what squaring it costs

The coverage at book driver grips weakly, for an arithmetic reason recorded in
`docs/findings.md`: paying a request at par removes the same amount from assets
and from liabilities, so coverage only falls through liquidation cost. The
obvious fix was to read the gap between par and what the reserve could actually
realise, which is the driver Hammerl uses (arXiv 2508.09429), where the feedback
term is driven by the square of the peg deviation.

It is implemented as `FeedbackDriver::PegDeviation` and it needed a correction
that was not obvious. Liquidation value prices the whole remaining book at what
dumping all of it at once would fetch, so it sits below liabilities from the
first step purely through price impact, with no stress at all. On
`scenarios/feedback.yaml` that opening gap is about nine percent, and measured
against par the multiplier read 1.005 on day one with the reserve untouched.
Both drivers now measure deterioration from where the path opened rather than
from par, so both read exactly one until something actually goes wrong. There
is a test for that.

The result is not what was expected. At 20,000 paths, coverage at book raises
breach from 0.0421 to 0.0574 to 0.0790 across sensitivities of 0, 0.3 and 0.7.
Peg deviation moves it only to 0.0450 and 0.0459, with mean demand almost flat,
even though both reach the same ceiling on the worst paths. Squaring the
deviation is what costs it: a squared deviation is near zero until the deviation
is large, by which point the path has already lost, so the loop fires too late
to change the outcome.

That says nothing against Hammerl, where the feedback sits inside an optimal
control problem with a spread fee the issuer sets, and where firing late may be
right. It does mean the earlier note calling coverage at book the weaker driver
was wrong about why. Liquidation value does respond faster. The square throws
that away.

Both drivers are kept. Neither is made the default, because the measurement
above is the finding and hiding one of them behind a default would bury it.
`CoverageBook` stays the default only because it was first and changing it would
move every stored result.

Options rejected: replacing the coverage driver, which would have discarded the
comparison that is the actual result; and using an unsquared deviation, which
would have been neither driver as published and would have needed its own
justification.

## 22 Dec 2026: redemption intensity responds to coverage, by a multiplier

The one mechanism no repository in the gate 1 list has. `NEXT_PHASE.md` asked
for the options to be written down before any code, so here they are.

Three were considered. A multiplier on the intensity as a function of par
coverage. An additive term in the Hawkes intensity driven by the coverage
shortfall. A regime switch at a coverage threshold. The multiplier was chosen:
it is the only one of the three whose ceiling is known in closed form, and that
ceiling is what makes thinning valid. The additive term needs a separate bound
that can drift out of step with the term itself, and the regime switch makes the
intensity jump upwards between arrivals, which breaks the bound outright.

The form is 1 + coverage_sensitivity times max(0, 1 - coverage / reference),
so it is one at or above the reference coverage and at most
1 + coverage_sensitivity when coverage reaches zero. The reference defaults to
the coverage the path opened at. No separate maximum multiplier parameter
exists, because a second parameter that must agree with the first is a bug
waiting to happen.

Depletion is the other multiplier, 1 - depletion times (1 - share of the
redeemable base still held). It never exceeds one, so it cannot raise the
ceiling. Together with a direct redeemer share, from Ma, Zeng and Zhang
(NBER 33882), the redeemable base is a share of the float rather than all of it.

### The arrival process had to become lazy

Arrivals were generated for a whole path before the path ran. An intensity that
depends on coverage cannot work that way, because coverage depends on payments
that have not happened. `ArrivalStream` replaces it, advanced one step at a
time with the multiplier that holds over that step.

Switching feedback off reproduces the old arrivals draw for draw, not merely in
distribution. Three things make that true. The bound uses the ceiling rather
than the current multiplier, and with feedback off the ceiling is one, so the
bound is the plain Hawkes bound. A candidate time drawn past the end of an
advance is held rather than tested, and nothing else draws from the generator in
between, so the draw order is unchanged. And a flat Poisson process with no
feedback skips thinning entirely, exactly as before. The pinned sequence in
`tests/test_feedback.py` is there to catch any future change to this.

### A stability condition that was not obvious

Feedback multiplies the intensity and therefore the expected offspring per
arrival, so the stationarity condition is no longer excitation below decay but
excitation times the ceiling below decay. Without that check a modest looking
sensitivity turns a stable process into an explosive one, and the first sign is
the arrival vector exhausting memory. That is how it was found. `validate` now
refuses it.

This has a consequence worth stating. Self excitation and coverage feedback
compete for the same stability budget. The base scenario, at a branching ratio
of 0.5, has room for a sensitivity of 1.0. The severe scenario, at 0.8, has room
for only 0.25. A modeller who wants strong feedback has to accept weaker self
excitation, and the two are not independent choices.

### What it does

On a variant of the severe scenario with the branching ratio lowered to 0.4 and
expected demand matched, breach probability runs 0.0385 at no feedback, 0.0577
at sensitivity 0.3, 0.0735 at 0.7 and 0.1047 at 1.2, with the peak multiplier
reaching 2.2. Depletion at 0.5 takes breach to 0.0008 by cutting mean demand
from 0.73 to 0.57 of the float. A direct share of 0.5 on the severe scenario
takes breach to zero, because demand then caps at 0.47 of the float against a
reserve at par.

## 22 Dec 2026: the frontier gets a reserve ratio lever, not only a cash share

The 22 Dec revision asked for a reverse stress frontier over the cash share.
Built and run, it is nearly flat: breach probability falls from 0.0941 at no
cash to 0.0710 at ninety nine percent cash, then drops to 0.0007 at an all cash
reserve. Twenty thousand paths, standard errors under 0.0021. Numbers in
`docs/findings.md`, regenerated by `bench/first_findings.py`.

The reason is arithmetic rather than numerical. Demand in the severe scenario
saturates at the circulation, the reserve opens at exactly par, so a saturating
path must sell nearly everything and any liquidation cost leaves the issuer
short. Cash share cannot repair a shortfall that is the cost of selling. An
ablation confirms it: removing haircuts alone changes little, removing price
impact as well collapses breach to near zero.

So `critical_reserve_ratio` was added beside `critical_cash_share`, searching
the margin above par with the same bisection. On this scenario the smallest
reserve holding breach at or below one percent is 1.049 times par.

Options considered. Report only the cash share frontier, which would have
published a flat line and called it a result. Retune the scenario until the
cash share mattered, which is how the placeholder parameters were set in the
first place and is the practice the 19 Dec review criticised. Or add the lever
the model says is binding and report why, which is what was done.

`CriticalShare.share` carries a ratio in the reserve case rather than a share.
A separate type was considered and rejected: the search is the same search, and
two near identical result types invite drift between them.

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
