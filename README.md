# pegstress

[![ci](https://github.com/vijayy-exe/pegstress/actions/workflows/ci.yml/badge.svg)](https://github.com/vijayy-exe/pegstress/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

pegstress tests whether a stablecoin reserve can pay every redemption on time in a
bad run, says what breaks first, and finds the smallest change that fixes it.

![The page: a verdict, one bad run day by day, and changes that pass](docs/screenshot.png)

**[Open it in your browser](https://vijayy-exe.github.io/pegstress/).** It opens on a
dated public example, already answered. Nothing to install. Nothing you type leaves
the page, and nothing is tracked.

A test under stated assumptions. Not advice, not an assessment of an issuer. Not
endorsed by MAS or any regulator.

## The question

Can this reserve pay everyone on time in a bad run? You give three things: what the
reserve holds, how bad the run is, and how many business days the rule allows. You
get one of three verdicts, or a fourth when the answer turns on an input that could
not be measured. A miss means more than 1% of coins still unpaid past the deadline.

<!-- example -->
Take the USDC reserve of 31 Jan 2023, with its Silicon Valley Bank deposit treated as locked, and test it against a run twice as bad as March 2023 with two business days to pay.

```
$ pegstress init usdc.yaml --example usdc2023
$ pegstress check usdc.yaml --run twice --deadline 2
Run: Twice as bad: on average about 80% of coins asked back over 30 days; 1 run in 10 asks for every coin
Deadline: 2 business days: US OCC rule, 23 Oct 2026
Verdict: Misses the deadline in this test
  18.6% of test runs left over 1% of coins unpaid. Typical shortfall 7.7% of coins, first on day 30.
What breaks first: Money is locked in the failed bank deposit past the deadline.
Changes that pass:
  1. Add 3.2 billion of cash to the reserve.
  2. Move 3.2 billion from the failing bank to other banks.
```

This is the reserve as published, under this test. It is not an assessment of Circle.
<!-- /example -->

## Install and run

Needs a C++17 compiler, CMake 3.20 or later and Python 3.11 or later.

```
git clone https://github.com/vijayy-exe/pegstress && cd pegstress
python -m venv .venv && . .venv/bin/activate
pip install -e .
pegstress init reserve.yaml && pegstress check reserve.yaml
```

`pegstress init reserve.csv --csv` writes a spreadsheet template instead, also in
[examples/reserve_template.csv](examples/reserve_template.csv).
`pegstress report reserve.yaml` writes the one page report the page prints. A bad
input gets a message that says what to change.

## Why trust it

- **The run is fitted to real redemptions:** 101,656 USDC burns on Ethereum from
  January 2022 to June 2023 ([docs/data.md](docs/data.md)).
- **The rules were fixed before any result.** The verdict thresholds, the fix
  ladder and the way inputs are varied are in
  [docs/decisions.md](docs/decisions.md), dated 24 Dec 2026.
- **Every shown fix is tested again**, at best estimates and averaged over 24
  settings of the inputs that could not be measured. Only fixes that pass both
  are shown.
- **The same numbers everywhere.** The page, `pegstress check` and the report are
  compared number for number in [tests/test_product.py](tests/test_product.py). The
  C++ core, a numpy reference and the browser engine are compared path by path.
- **Mistakes are on record** in [docs/decisions.md](docs/decisions.md).

The research behind the inputs, and its limits, is in [docs/research.md](docs/research.md)
and, shorter, [docs/note.md](docs/note.md).

## Limits

- **One kind of run.** It is shaped on March 2023 USDC, about 40% of coins asked
  for in 30 days, scaled to two or three times. Other runs may differ.
- **How much requests cluster is not measured.** The data cannot tell weak
  clustering from strong, so the test varies it over a wide range. This is the
  input that most often decides a borderline verdict.
- **Selling costs are assumed.** Bill spreads are published. How far a big sale
  moves the price has no public source ([docs/selling_costs.md](docs/selling_costs.md)).
- **Assets are sold only to meet requests already made.** Nothing is sold ahead of
  a weekend, so a one business day deadline is hard to meet without cash.
- **Five asset kinds**, with fixed haircuts and settlement days. One issuer, no
  contagion, no borrowing, no new coins during a run.
- **Fix costs** use yields of 22 Dec 2026 from FRED, and assume cash earns nothing.
- **Deadlines are dated rules.** Five business days follows the MAS framework of
  15 Aug 2023, two the US OCC rule of 23 Oct 2026, one the HKMA guideline of August
  2025 ([docs/regulation.md](docs/regulation.md)). None of them is applied here as
  law. A 24 hour deadline is not offered, because the model counts business days.

## Prior work

The mechanisms are known. These came before, and are worth reading:

- [mlassst/stablecoin-depeg-risk](https://github.com/mlassst/stablecoin-depeg-risk),
  MIT. Hawkes redemptions, tranched reserves and USDC in 2023. The closest to this,
  and the source of the reflexive haircut and the USDC supply and price files.
- [PegGuard](https://github.com/madhupolluru/IS4228-TeamBulge-PegGuard), a student
  project for IS4228. Panic feedback, MAS and other rules, a survival frontier, and
  replays of USDT, USDC, Silicon Valley Bank and BUSD from public disclosures. It
  has no licence, so nothing here is copied from it.
- Hammerl, arXiv 2508.09429: redemptions as exciting processes, inside a control
  problem.
- Ma, Zeng and Zhang, NBER 33882: few holders can redeem directly.
- BIS Working Paper 1355 and the IMF paper From Par to Pressure: runs with feedback.

## Not a compliance tool

Unofficial. It assesses no real issuer and is not advice. MAS has not approved,
endorsed or certified it. Data from MAS and other public sources is attributed where
it is used. [MIT](LICENSE) licence; data from other projects is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). To change the code, see
[CONTRIBUTING.md](CONTRIBUTING.md). The version 1 explorer, on made up inputs, is at
[explorer/v1.html](https://vijayy-exe.github.io/pegstress/v1.html).
