# Analysis plan for version 0.2

Written 24 Dec 2026, before any model was fitted to the burn data. The fetch of the
data had started; only its row counts had been seen. Changes made after fitted results
were seen are listed at the end, each with its reason and date. Nothing above that
list is edited after this file is first committed.

## The question this serves

For a given reserve, how much buffer above par keeps the chance of a serious missed
deadline below 1%, how sure is that, and what supports it. A serious miss is more than
1% of all coins unpaid past the deadline.

## Data

USDC `Burn` events on Ethereum, 1 Jan 2022 to 30 Jun 2023, from
`data/processed/usdc_burns.csv.gz`. Time is the block time, in hours from the start.

A burn is a proxy for a redemption. It may lag the request, and one burn may carry many
requests. The burner address only says which Circle account burned, not who redeemed.
Burns by the cross chain contract (CCTP) are not redemptions and are removed before any
fit. Everything else is kept, and what cannot be separated is listed in
`docs/data.md` with the direction of its bias.

## Periods, fixed now

- calm A: 2022-01-01 to 2022-04-30
- calm B: 2022-07-01 to 2022-10-31
- stress: 2023-03-01 to 2023-03-31, the Silicon Valley Bank episode
- whole: the full 18 months
- also reported, not used to choose anything: May 2022 (TerraUSD) and Nov 2022 (FTX)

## Step 1. Prove the estimator first

Simulate event times with known parameters and fit them with the same code used on the
real data. Cases:

1. Poisson with a constant rate. Truth: no clustering.
2. Hawkes with branching ratio 0.3 and 0.6, constant background.
3. Poisson whose background drifts over weeks and has a daily and weekly pattern.
   Truth: no clustering.
4. Case 3 plus Hawkes clustering at branching ratio 0.5.
5. Case 2 or 4 with batching: true requests are recorded only at the end of each
   batching interval, as one event.

For each, report the fitted branching ratio with its interval, how often the interval
covers the truth over repeated simulations, and the bias. Publish the cases where the
estimator fails, for example a constant background fitted to drifting data, which is
the mistake version 1 made.

## Step 2. Background rate before clustering

The background is multiplicative: a level for each calendar week, times a factor for
each hour of the day (UTC), times a factor for each day of the week. It is fitted as an
inhomogeneous Poisson process by maximum likelihood. This is the null model.

## Step 3. Clustering

The Hawkes model keeps the shape of that background, scaled by one free constant, and
adds an exponential kernel: intensity is c b(t) plus the sum over past events of
alpha exp(-beta (t - t_i)). The branching ratio is alpha over beta. Fitted by maximum
likelihood. The background shape is the one fitted in step 2 on the same data.

Comparison of Hawkes against the Poisson null with the same varying rate:

- **Time rescaling.** Under the right model the rescaled gaps are exponential with mean
  one. Report the Kolmogorov Smirnov distance for each model.
- **Held out likelihood.** Split the period into blocks of 14 days. Fit on even blocks,
  score odd blocks, then swap. A held out block takes its weekly level by averaging the
  levels of the training weeks next to it, so no held out event is used to fit
  anything. Report the held out log likelihood gain per event of Hawkes over Poisson.
- **Merging.** Refit after merging burns closer than 0, 1, 10 and 60 minutes into one
  event, amounts summed. Zero minutes means burns in the same block.

Decision rule, fixed now: clustering is called supported in a period only if the
Hawkes model wins on held out likelihood in both folds and its time rescaling
distance is smaller, and the branching ratio interval excludes zero. If clustering is
weak or absent in real data, the headline changes to say so.

## Step 4. Branching ratio

Profile likelihood interval at 95% for each period. Also a parametric bootstrap of 200
fits for the stress period if time allows.

## Step 5. Request sizes

Sizes as a share of USDC supply on that day. Compare a lognormal with a lognormal body
and a Pareto tail above the 95th percentile, fitted by maximum likelihood (the tail
index by the Hill estimator). Judge on the largest 1%: observed against predicted
counts above the 99th, 99.5th and 99.9th percentiles, and a quantile plot of the top
1%. The fit that misses the top 1% less is used.

## Step 6. From fit to simulator

The simulator runs in days. The calibrated scenario takes:

- arrival rate and branching ratio from the stress period;
- decay from the stress period fit;
- sizes from step 5;
- the selling cost from public sources, low, central and high.

Every value in `scenarios/calibrated.yaml` names its evidence or says assumption.

## What would change the headline

- Clustering fails the decision rule in the stress period: the README says clustering
  is not supported at the timescales the data can see, and the buffer is computed both
  with and without it.
- Merging changes the branching ratio by more than half: clustering at short gaps is
  reported as possibly an artefact of how burns are batched.

## Changes after results were seen

- 24 Dec 2026, before any fit to real data. The estimator check on simulated data
  showed the branching ratio biased low, 0.45 for a true 0.5, because the background
  was fitted to all events, offspring included. Steps 2 and 3 now use stochastic
  declustering (Zhuang, Ogata and Vere-Jones, 2002): the background is refitted with
  each event weighted by its chance of being a background event, four rounds. On the
  same simulated cases this moved the mean from 0.454 to 0.479. No real data had been
  fitted when this was decided.
- 24 Dec 2026, after the fits. The Stage 1 reconciliation failed date for date
  (correlation 0.28) and passed with supply shifted one day (0.74; an earlier version
  of this line said 0.85, which matches no run in the repo, and was corrected on 24 Dec
  2026 after review). The bar of 0.5 was kept; both numbers are reported in
  `docs/data.md`, which is generated. The shift is inferred from the
  data, not documented by the source.
- 24 Dec 2026, after the fits. The merging rule above was triggered: merging burns
  within 60 minutes cut the March 2023 branching ratio from 0.86 to 0.15. So step 6
  changed. The calibrated scenario is built from burns merged within 60 minutes, not
  from raw burns, because the simulator pays and settles in days and the plan's own
  rule flags clustering under an hour as possibly an artefact of batching. Its
  branching ratio carries the hourly interval, which for March 2023 is too wide to
  say anything.
- 24 Dec 2026, after the fits. Step 5 could not be applied to the hourly events: March
  2023 has 104 of them, so the largest 1% is one event. A lognormal fitted to them
  has a mean of about the whole supply per event against an observed 0.39%, so it is
  not used. The scenario resamples the 104 observed shares. No size larger than the
  largest observed, 7.5% of supply, can be drawn; that is a stated limit.
