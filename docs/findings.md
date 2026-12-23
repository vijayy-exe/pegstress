# Findings

Written by `bench/study.py`, 40,000 paths a row, on `scenarios/severe.yaml`
unless stated. Every sentence that makes a claim is checked by an assertion in
that script. The scenario's inputs are assumptions, so these are statements about
the model. Finding four says how much that matters.

A miss is a request still unpaid at its deadline, five business days after it was
made. A miss over 1% of the float is called material below, because a deadline
missed by a rounding error and a collapse should not be counted as one event.

## One. Bursts matter more than their size suggests

Same expected redemptions, only the clustering changes. The branching ratio is how
many further requests each request sets off on average.

With 75% of the float expected to redeem:

| branching ratio | miss over 1% of float | standard error | whole float asked for |
| --- | --- | --- | --- |
| 0.0 | 2.77% | 0.08% | 1.59% |
| 0.4 | 4.66% | 0.11% | 3.03% |
| 0.6 | 8.22% | 0.14% | 5.80% |
| 0.8 | 17.12% | 0.19% | 14.36% |
| 0.9 | 22.96% | 0.21% | 20.70% |

With 60%:

| branching ratio | miss over 1% of float | standard error | whole float asked for |
| --- | --- | --- | --- |
| 0.0 | 0.15% | 0.02% | 0.10% |
| 0.4 | 0.31% | 0.03% | 0.19% |
| 0.6 | 0.94% | 0.05% | 0.61% |
| 0.8 | 5.81% | 0.12% | 4.62% |
| 0.9 | 12.57% | 0.17% | 11.09% |

At a branching ratio of 0.8 a material miss is 6.2 times as likely as with
independent arrivals in the first table and 38 times in the second. The
milder the average run, the more clustering matters, because only a burst reaches
the edge at all. It works mainly by fattening the tail of how much is asked for.

A fixed daily schedule carrying the same 75% never misses, at any shape tried,
including one that puts 95% on the first day. It gives one answer, not a risk.

## Two. Settlement time is a cliff

Business days to settle every asset that is not cash, against a five business day
window:

| days to settle | any miss | miss over 1% of float |
| --- | --- | --- |
| 0 | 9.31% | 8.82% |
| 1 | 9.31% | 8.82% |
| 2 | 9.31% | 8.82% |
| 3 | 9.31% | 8.82% |
| 4 | 9.31% | 8.82% |
| 5 | 100.00% | 99.93% |
| 6 | 100.00% | 100.00% |

Up to four days makes no material difference. At five, the window itself, almost
every path fails, because a request made during a day is only sold for at that
day's close. A rule about reserve assets that settle inside the window is doing nearly
all of the work here, and shaving a day off settlement well inside it does almost
none.

## Three. Cash limits the damage, a buffer prevents it

| cash share | any miss | miss over 1% of float | size of a miss, share of float |
| --- | --- | --- | --- |
| 0% | 9.38% | 8.89% | 4.18% |
| 20% | 9.10% | 8.56% | 3.70% |
| 40% | 8.74% | 8.21% | 3.12% |
| 60% | 8.28% | 7.83% | 2.43% |
| 80% | 7.77% | 7.33% | 1.46% |
| 95% | 7.29% | 0.00% | 0.43% |

| reserve above par | any miss | miss over 1% of float | size of a miss, share of float |
| --- | --- | --- | --- |
| 0% | 9.31% | 8.82% | 4.06% |
| 1% | 8.82% | 8.27% | 3.30% |
| 2% | 8.28% | 7.82% | 2.52% |
| 3% | 7.82% | 7.06% | 1.67% |
| 4% | 7.13% | 1.93% | 0.80% |
| 5% | 2.08% | 0.36% | 0.57% |

Moving from no cash to 80% cash barely changes how often a deadline is missed, and
cuts the size of a miss from 4.2% of the float to
1.5%. A reserve at exactly par has nothing to absorb the cost
of selling, so when everyone asks, something goes unpaid. Five percent above par
takes a material miss from 8.8% to
0.36%.

An earlier version of this file said the cash share hardly mattered. It was
counting misses and not measuring them.

## Four. Which assumptions carry the answer

Nothing here is calibrated, so all seven assumptions were varied together, 600
random combinations over wide ranges, and the chance of a material miss was ranked
against each. One is a perfect ordering, zero is none.

| assumption | rank correlation |
| --- | --- |
| price impact | +0.55 |
| size of the run | +0.39 |
| spread of request sizes | +0.34 |
| reserve above par | -0.23 |
| clustering | +0.23 |
| cash share | -0.10 |
| settlement days | -0.02 |

Price impact comes first, and it is the input with the weakest support: nobody
publishes what an issuer pays to sell in a hurry. Next is how much is asked for,
then how unequal the requests are, which is the few large holders question.

Clustering comes after those three, which tempers finding one. Its effect is large but
concentrated at high branching ratios, so across the whole range it orders outcomes
less than those three do. Settlement was varied from zero to four days, inside the
window, and does nothing there, as finding two says.

The order depends on the ranges, which were chosen by hand and are in `sensitivity`
in the script. The most useful data to have would be real liquidation costs and the
distribution of redemption sizes. The second is on chain and public.

## Five. USDC, March 2023

On 10 March 2023 USDC had 3.3 billion of its reserve at Silicon Valley Bank,
7.5% of the float. Losing every cent of it was worth a price of
0.9247. Dividing the real discount by that share gives the loss on the
deposit that the market was pricing, with nothing fitted:

| day | average price | lowest | model, deposit written off until the guarantee | loss on the deposit implied by the average |
| --- | --- | --- | --- | --- |
| 2023-03-11 | 0.9347 | 0.8767 | 0.9247 | 87% |
| 2023-03-12 | 0.9611 | 0.9415 | 0.9247 | 52% |
| 2023-03-13 | 0.9940 | 0.9803 | 1.0000 | 8% |
| 2023-03-14 | 0.9990 | 0.9973 | 1.0000 | 1% |

At its lowest, 0.8767, USDC traded below the value of a reserve that had lost
the whole deposit, so that hour was about something other than this asset. Averaged
over the day it did not. The guarantee came on the evening of 12 March and the
implied loss fell away.

Replaying the actual redemptions, 18.4% of the float in eleven days
starting on a Saturday, the model pays everyone on time even with the deposit gone.
It would have done so up to 5.4 times that run. This checks
that the model is not absurd. It is one episode and an easy one for the reserve.

An earlier version matched the 0.88 low by tuning a fear premium. The match was
hollow: the model reached its low on day twelve and the market on day one.
