# Predictions, fixed before any replay

Written 24 Dec 2026, before any replay in this file was run and before the replay
script existed. This file is not edited after it is first committed. Results are in
`docs/replays.md`, written by `bench/replay.py`.

**These are not blind forecasts.** Every outcome below was public long before this was
written, and the author knew them. What this file fixes in advance is the inputs, the
method and what counts as the model failing, so the replay cannot be tuned to the
answer afterwards.

Three or four events prove little. A bank is not a stablecoin: it lends, it can borrow
from a central bank, and its deposits have no five day window. The bank is here as a
case the model should call a failure.

## Method for every event

1. **Reserve.** From the last public report dated before the event. Amounts as
   reported. Settlement lags, haircuts and price impact from `scenarios/calibrated.yaml`
   by asset type, unless an event below says otherwise.
2. **Run, replayed.** The observed outflow, day by day, as a fixed schedule. Business
   day calendar from the first day of the run.
3. **Run, simulated.** The calibrated arrival model from the March 2023 fit, scaled so
   the expected total over the replay horizon equals the observed total. 20,000 paths.
4. **Window.** Five business days for the stablecoins, the MAS framework of 15 Aug
   2023 applied to issuers it never governed, as a test only. One business day for
   the bank, an assumption for demand deposits.
5. **Serious miss.** More than 1% of the coins or deposits unpaid past the deadline.

## What counts as the model failing

For an event where everyone was paid, the model fails if the replay shows a serious
miss, or if the simulated chance of a serious miss is 50% or more. For the bank, the
model fails if the replay shows no serious miss, or if the simulated chance is below
50%.

## The contest

On every event, three simpler answers are scored with the same rule:

- **(a) Everyone is paid.** Always predicts no miss.
- **(b) Liquidity cover.** Cash plus every asset that settles inside the window, after
  its haircut, divided by the observed run. Predicts a miss when this is below one.
- **(c) The same model without clustering.** Branching ratio set to zero, the same
  expected total.

If a simpler answer does as well, the README says so.

## Events

### USDC, March 2023. Fitted.

Fitted, because the March 2023 burns are the data the clustering and sizes were fitted
to. Agreement here is weak evidence.

- Reserve from Circle's USDC reserve report for January 2023, examined by Deloitte &
  Touche LLP, report dated 2 Mar 2023:
  <https://6778953.fs1.hubspotusercontent-na1.net/hubfs/6778953/USDCAttestationReports/2023%20USDC_Circle%20Examination%20Report%20January%202023.pdf>.
  USDC in circulation 42,288,053,870 at 31 Jan 2023. Circle Reserve Fund 33,662,183,796.
  Bank cash 8,673,550,278.
- 3.3 billion of the bank cash was at Silicon Valley Bank, per Circle on 12 and 13 Mar
  2023: <https://www.circle.com/pressroom/3-3-billion-of-usdc-reserve-risk-removed-dollar-de-peg-closes>.
  That deposit is frozen (it cannot be sold or paid out) throughout, which is harsher
  than what happened, because it was released on 13 Mar.
- Run: the daily fall in all chain supply in `data/external/usdc_supply_daily.csv`,
  11 to 24 Mar 2023, with any day of rising supply counted as zero. Day one is
  Saturday 11 Mar.
- Outcome: Circle said it had cleared substantially all of its redemption backlog by
  15 Mar 2023, as reported by The Block on 16 Mar 2023:
  <https://www.theblock.co/post/220419/circle-substantially-clears-backlog-of-usdc-redemptions>.
  Everyone paid. The model should show no serious miss.

### BUSD, February 2023. Held out.

Held out: no BUSD data and no February 2023 data was used to set any parameter of the
calibrated scenario.

- Reserve from the Withum examination of Paxos BUSD as of 30 Dec 2022, dated 25 Jan
  2023, as captured on 13 Feb 2023:
  <http://web.archive.org/web/20230213145428id_/https://paxos.com/wp-content/uploads/2023/01/BUSD-December-Report-Fully-Executed.pdf>.
  Supply 16,715,680,443.70. US Treasury bills 3,888,435,500. Reverse repurchase
  agreements 12,576,600,064. Cash 582,836,893.
- Reverse repos are overnight, so they settle in one business day. An assumption.
- Run: supply fell from 15,873,279,873 on 13 Feb to 10,529,346,860 on 28 Feb 2023,
  per the Withum examination for February 2023:
  <https://bin.bnbstatic.com/static/images/busd-landing-page/busd_examination_report_february_2023.pdf>.
  Paxos said more than 2.8 billion was redeemed in the first week, on 18 Feb:
  <https://www.paxos.com/newsroom/update-from-paxos-ceo-co-founder-charles-cascarilla>.
  The schedule spreads 2.8 billion evenly over days one to six and the rest evenly
  over days seven to fifteen. The daily shape is an assumption; the totals are not.
  Day one is Monday 13 Feb.
- Outcome: no source found reports a failed redemption. The model should show no
  serious miss.

### USDT, May 2022. Left out.

The last report public before the run is Tether's assurance as of 31 Dec 2021, released
21 Feb 2022. Only its totals could be opened from a primary source; its line items were
found only in press summaries. The Q1 2022 report has line items but was signed on 18
May 2022, after the run. The inputs cannot be sourced, so the event is left out.

### Silicon Valley Bank, March 2023. Held out. The failure case.

- Balance sheet at 31 Dec 2022 from SVB Financial Group's 10-K, filed 24 Feb 2023, as
  read from the SEC XBRL API:
  <https://data.sec.gov/api/xbrl/companyfacts/CIK0000719739.json>. Total deposits
  173,109 million. Cash and equivalents 13,803 million. Securities available for sale
  26,069 million at fair value. Securities held to maturity 91,327 million at carrying
  value, 76,169 million at fair value.
- Held to maturity securities carry a haircut of one minus fair over carrying value,
  16.6%, because selling them realises that loss. Available for sale securities are
  already at fair value and take the Treasury haircut. Both settle in one business
  day. Loans are left out, as assets that cannot be sold within days. Borrowing from
  the Federal Home Loan Banks or the discount window is not modelled.
- Run: over 40 billion on Thursday 9 Mar and over 100 billion expected on Friday 10 Mar
  2023, per the Federal Reserve's review of 28 Apr 2023:
  <https://www.federalreserve.gov/publications/files/svb-review-20230428.pdf>.
  The schedule uses 40 and 100 billion.
- Window: one business day.
- Outcome: the bank was closed on 10 Mar 2023. The model should show a serious miss.
