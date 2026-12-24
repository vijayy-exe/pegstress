# The main screen, in words

Written on 24 Dec 2026 before any code for the product page. The page must say these
things and no more. Numbers in braces come from the test. Every sentence is under 20
words and uses no word that needs a glossary.

## Top

Can this reserve pay everyone on time in a bad run?

A test under stated assumptions. Not advice, not an assessment of an issuer.

Runs in your browser. Nothing you type leaves this page.

## The verdict

One of four labels, in large type, with a shape beside it so colour is never the only
signal:

- Pays on time in this test
- Close to the limit
- Misses the deadline in this test
- Depends on assumptions

One sentence under it:

- Pays: "None of {N} test runs left over 1% of coins unpaid past the deadline." Or,
  when some did: "{p} of test runs left over 1% of coins unpaid past the deadline."
- Close: "{p} of test runs left over 1% of coins unpaid. The limit is 1 in 100."
- Misses: "{p} of test runs left over 1% of coins unpaid. Typical shortfall {s} of
  coins, first on day {d}."
- Depends: "At our best estimates it {pays or misses}. It turns on {input}."

## Step 1. Your reserve

Start from an example, or type your own.

Examples, each with its date and source on hover and in the report:

- USDC, 31 Jan 2023, with the Silicon Valley Bank deposit frozen
- BUSD, 30 Dec 2022
- 80% bills, 20% cash (made up)
- 40% two year notes (made up)

Fields: Coins issued. Then one row per holding: what it is, and how much. Amounts can
be typed in money or in percent of coins issued. A box takes rows pasted from a
spreadsheet: name, kind, amount.

What a holding can be, with the one line the page shows:

- Cash at banks: paid out the same day.
- Overnight loans: back the next business day.
- Treasury bills: sold at almost no loss, cash the next business day.
- Two year notes: may sell at about a 2% loss.
- Deposit at a bank that fails: locked for 60 days in this test.

Under the rows: "Reserve {total}, which is {r} of coins issued."

## Step 2. The run

- Like USDC in March 2023: on average about 40% of coins asked back over 30 days.
- Twice as bad: on average about 80% of coins asked back over 30 days; 1 run in 10
  asks for every coin.
- Three times as bad: every coin asked back within 30 days in most runs.

Changed on 24 Dec 2026 after simulated users read the old lines as the size of every
run. The shares are averages over 4,000 runs, checked in tests/test_product.py.

Folded away: "Other size", from half to five times March 2023.

## Step 3. The deadline

- 5 business days: MAS stablecoin framework, 15 Aug 2023.
- 2 business days: US OCC rule, 23 Oct 2026.
- 1 business day: HKMA guideline, Aug 2025.

A 24 hour deadline is not offered. The test counts days, and markets close at
weekends; it cannot model a clock that runs through a weekend while sales cannot
settle.

## What breaks first

Title: One bad run, day by day.

Lines: Asked for. Paid. Waiting, not yet due. Late. Weekends are shaded. The first
missed deadline is marked.

The cause, one of:

- "Money is locked in the failed bank deposit past the deadline."
- "Assets were sold in time, but the cash arrived after the deadline."
- "Selling in a hurry lost enough to leave coins unpaid."
- "More was asked for than the reserve could raise in time."

When no test run missed: the title becomes "The hardest run", and the line is "No test
run missed by more than 1% of coins. Shown is the hardest of 4,000 runs." If some of
that run was paid late, under the bar, the line says how much. If the verdict depends
on assumptions, it adds "At some settings of {input}, runs do miss."

With one business day and the cause "settle", the line adds: "With one business day,
only cash on hand can pay a request made at a weekend."

## How to fix it

Title: Changes that pass.

Each fix is one line, smallest first, with its yearly cost and an Apply button:

- Move {x} from bills to cash.
- Add {x} of cash to the reserve.
- Move {x} from two year notes to bills.
- Move {x} from the failing bank to other banks.
- Move {x} from bills to overnight loans.

Cost line: "About {y} a year in lost interest, at yields of {date}." For added cash:
"About {y} a year: what that cash would earn in bills, at yields of {date}."

When nothing passes: "No change we tried passes, up to {most} moved or added." Kinds
of change that never passed are named: "These did not pass at any size up to {most}:
{kinds}." A fix that leaves the reserve below the coins issued is never shown.

When the reserve already passes: "Nothing to fix in this test."

## Compare

Keep this as A. Compare A with what is on screen now. Only rows that differ are marked,
in words as well as colour.

## Save or share

Print or save a one page report. Copy a link.

## How sure is this?

- Measured: the pace and sizes of USDC redemptions in March 2023.
- Assumed: what selling costs, how long a failed deposit stays locked, a 30 day run.
- Matters most here: {input}.
- Evidence: a link to the method and its checks.

## Elsewhere

The version 1 explorer, with made up inputs, on its own page.
