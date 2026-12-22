# Handoff

Written 22 Dec 2026, at the end of the session that built weeks 1 to 6. For
whoever picks this up next, human or model. Everything here is either checkable
in the repo or marked as unverified.

## Read these first, in this order

1. `CLAUDE.md`, the standing rules. They are binding and some of them are
   unusual. Summary in "Rules you must follow" below, but read the file.
2. `docs/prebuild.md`, the gate results. **Gate 1 and gate 4 both failed.** This
   is the most important thing in the repo.
3. `docs/decisions.md`, every modelling choice that was not forced, newest
   first, with the options and the reasoning.
4. `docs/model.md`, what the simulator computes and what it does not.
5. `PROJECT_SPEC.md`, the original spec. Its claim has been reduced and its
   second project has been dropped; both are marked in the file.

Then `git log` for the eleven commits. The tree is clean.

## The open decision, which is not yours to make alone

Gate 1 failed. `mlassst/stablecoin-depeg-risk`, pushed 16 Dec 2026, four days
before this work started, already implements the model in `PROJECT_SPEC.md`:
Hawkes redemptions with lognormal sizes, tranched reserves with haircuts, linear
price impact and settlement delays, ruin on the first unpaid day, seeded Monte
Carlo, and regulatory reserve rules as parameters. It is MiCA rather than MAS and
has no compiled core. Two further repositories cover the waterfall and an agent
based version of the run.

`PREBUILD_CHECKS.md` says a direct match means pick a different project. The work
continued anyway, on a standing instruction from Vijay to keep building without
waiting for answers. The claim was reduced to the engineering, the prior art is
cited in the README, and the reasoning is in `docs/decisions.md` under
20 Dec 2026.

**Nothing should be published until Vijay has reviewed that.** If he disagrees,
the correct outcome is to stop, not to keep polishing.

Gate 4 failed separately and the second project in the spec's appendix is
dropped. `cdrc1103/agentic-runtime-governance` already publishes the SAFR
schemas, conformance matrix, scenarios, disposition engine and tamper evident
audit log that the harness was to supply, and an official reference appears to
exist behind a request to MAS.

## What is built

Six weeks of `PROJECT_SPEC.md`, in eleven commits. Verified 22 Dec 2026.

| | |
|---|---|
| C++ core | 1,253 lines across `core/` and `bindings/` |
| Python package | 1,934 lines across `pegstress/` and `bench/` |
| Tests | 2,769 lines, more test than implementation |
| Docs | 1,196 lines |
| Python tests | 104 passing |
| C++ test cases | 23 passing, about 200,000 assertions |
| Throughput | 17,673 paths a second, Apple M1, Release, one thread |

Definition of done, all met: a clean clone installs with `pip install -e .`,
`pegstress run scenarios/base.yaml` writes a report with no arguments, every
invariant has a property test, the benchmark names its hardware, and the README
states the limits.

### File map

```
core/include/pegstress/   rng.hpp, types.hpp, arrivals.hpp, waterfall.hpp, engine.hpp
core/src/                 arrivals.cpp, waterfall.cpp, engine.cpp
core/tests/test_core.cpp  23 cases: generator, arrivals, waterfall, engine, validation
bindings/module.cpp       pybind11 wrapper, plus run_paths_arrays for column output
pegstress/config.py       scenario loading and strict validation
pegstress/scenarios.py    sweeps and one lever at a time sensitivity
pegstress/metrics.py      breach probability, expected shortfall, summaries
pegstress/reference.py    numpy implementation of the same model
pegstress/data.py         published Singapore rates, cached with the retrieval date
pegstress/report.py       dated report, prints every assumption
pegstress/cli.py          run, summary, sweep, fetch-data
scenarios/                base.yaml, severe.yaml, sweep_window.yaml
bench/benchmark.py        paths a second, scaling, speedup against the reference
tests/                    binding, invariants (hypothesis), config, metrics,
                          reference agreement, report and CLI
```

### Decisions taken without Vijay

All in `docs/decisions.md` with full reasoning. The ones that change results:

- **One invariant in the spec is false.** Par coverage measured against
  outstanding liabilities rises when an over collateralised issuer pays at par,
  since for assets A, liabilities L and payment x, (A - x) / (L - x) exceeds
  A / L exactly when A exceeds L. The ratio was kept because it is the
  meaningful one, and two true statements are tested instead.
- Cumulative demand is capped at the circulation. Nobody can redeem more than
  exists. `arrivals` and `arrivals_admitted` are both reported so the gap is
  visible.
- A path runs one redemption window past the horizon. Without that a request
  arriving on the last day was recorded as met when it never was. This was a bug
  found by inspecting output, not a preference.
- Cash is a bucket with zero haircut, zero impact and zero lag, not a special
  case. The cheapest first rule then selects it on its own.
- The shipped scenarios assume a five day redemption window. MAS has published
  no figure. It is labelled an assumption everywhere it appears, and
  `sweep_window.yaml` sweeps one to ten days.
- Published yields do not feed the simulation. The model has no inflows, so no
  yield can change any figure, and the report says so where the yields appear.

## What is weak, stated plainly

Do not present this as more than it is.

- **The speedup is weak evidence.** The 15 times figure is against a reference
  written to be read, with a Python inner loop. A competently vectorised numpy
  version would close much of that gap. The spec's premise was a hot loop that
  genuinely needs C++, and that is not demonstrated yet. The core is also
  single threaded on an eight core machine.
- **The model is the easy half.** Arrivals are exogenous. Intensity does not
  respond to par coverage, to a depeg, or to anything the issuer does, so the
  simulator cannot produce the feedback loop that a run actually is. Clustering
  is imposed by the Hawkes kernel, not explained by it.
- **Nothing is calibrated.** Every reserve figure, intensity and size parameter
  in the three scenarios is a placeholder chosen until the scenario behaved. The
  severe case breaches on 9.3 percent of paths because that intensity was
  picked.
- **Gate 2 relied on secondary sources.** The MAS consultation paper itself was
  not retrieved. Marked unverified in `docs/prebuild.md`.

## The work queue

In order of payoff per unit effort. None of it needs Vijay, except where noted.

### 1. Parallelise the path loop

Mechanical, and it makes the C++ claim real. The loop is already structured for
it: `rng_for_path(seed, path_index)` gives each path its own generator, and
`run_paths` carries no shared state, so results do not depend on run order. There
is a test for exactly that, `a path does not depend on how many paths are run`.

Add a thread count parameter, default one. Release the GIL, which
`run_paths_arrays` already does. Expect 17,673 to go past 100,000 paths a second
on eight cores. Then rerun `bench/benchmark.py --write docs/benchmarks.md` and
update the README table, which states the thread count and must stay accurate.

The determinism tests must still pass unchanged. If they do not, the
parallelisation is wrong, not the tests.

### 2. Common random numbers across sweep points

Cheap, and it fixes a real statistical defect. Sweep points currently rerun from
the same seed, which helps, but a changed parameter shifts how many draws each
path consumes, so paths decorrelate across points. Differences between points
therefore carry sampling noise.

Draw the arrival stream and the size stream independently of the parameters
being swept, so that path `i` sees the same shocks at every point. Then a
difference between two points is the parameter alone. Report paired standard
errors for the difference rather than independent ones.

### 3. Endogenous redemption intensity

The real modelling contribution, and the one genuine differentiator from every
repository in the prior art list. Let intensity respond to observed par
coverage, so that a visibly thin reserve draws more redemptions. That is the
feedback loop a run is made of, and no public repository found in gate 1 has it.

This is a change to the model, not a detail. Before writing code, put the options
in `docs/decisions.md` with a date and pick the simpler one, as `CLAUDE.md`
requires. At least these:

- a multiplier on the baseline intensity as a function of coverage
- an additive term in the Hawkes intensity driven by the coverage shortfall
- a regime switch at a coverage threshold

Whichever is chosen, Ogata thinning needs a valid upper bound on the intensity
over the wait, and a coverage driven term can rise between arrivals as assets
are sold, which the current bound does not allow for. Solve that before
implementing, or thinning becomes silently wrong. Mirror it in `reference.py` in
the same commit and add a property test that zero feedback recovers the current
behaviour exactly.

### 4. Calibrate to USDC, March 2023

Turns placeholder output into a defensible result. The data is public: DefiLlama
for supply and price, and Circle's own reserve report for composition as of
6 March 2023. Note that `mlassst/stablecoin-depeg-risk` already does this, so
read what it did first and either cite it or do something it did not.

Judgment needed from Vijay on which issuer to model if this is to be framed
around a MAS regulated one rather than USDC. A Singapore facing portfolio piece
calibrated to a US issuer is a slightly odd artefact.

### Not worth doing

- A CI workflow. Not in the spec, and the tests run in seconds locally.
- More scenarios. Three is what the spec asked for and more placeholders add
  nothing.
- Multi issuer contagion, on chain components, a web frontend. All explicitly
  out of scope in `PROJECT_SPEC.md`, and scope drift was a named risk.

## Rules you must follow

From `CLAUDE.md`. These are not style preferences.

- **Never write first, only, novel or state of the art.** Novelty searching was
  incomplete and gate 1 failed.
- **Nothing may state or imply that MAS has approved, endorsed or certified
  this**, including code comments, commit messages, the README and any generated
  report. The Singapore Open Data Licence forbids implying endorsement and so
  does the repo.
- Every number in any document must trace to code output, a cited source or a
  stated assumption. Never fill a gap with a plausible figure.
- Date every claim about regulation and name the document it came from.
- Where something is unverified, write that it is unverified.
- **`pegstress/reference.py` must stay in step with the C++ core.** If core
  behaviour changes, update the reference and rerun the agreement test in the
  same commit.
- Every invariant gets a property test, not just an example test.
- Fixed seed runs must be reproducible. Any nondeterminism is a bug.
- No new third party dependency without asking. The approved set is in
  `PROJECT_SPEC.md`.
- Finance assumptions stay out of the C++ core. The core takes parameters.
  Defaults live in YAML.
- Benchmarks state the hardware they ran on.
- Prose style for docs, README and reports: plain and compact, no marketing
  language, no em dashes, no hyphenated compounds, short sentences.
- One logical change per commit, present tense subject under 72 characters. If a
  commit changes a modelling assumption, say which and why in the body.

## Environment

macOS on Apple silicon. Python 3.14, CMake 4.4, Apple clang 21.

```
python3 -m venv .venv
./.venv/bin/pip install -e ".[dev]"
./.venv/bin/python -m pytest tests -q

cmake -S . -B build -DPEGSTRESS_BUILD_TESTS=ON \
  -Dpybind11_DIR="$(./.venv/bin/python -m pybind11 --cmakedir)" \
  -DPython_EXECUTABLE="$PWD/.venv/bin/python"
cmake --build build -j8
./build/core_tests
```

After changing C++, rerun `pip install -e . --no-build-isolation` or Python will
keep importing the old extension. This wasted time once already.

Gotchas, each of which cost something to find:

- **A non editable install is shadowed** by the `pegstress/` directory in the
  repo root, and the tests then cannot import `pegstress._core`. Install
  editable.
- **CMake 4 refuses doctest 2.4.11's `cmake_minimum_required`.** `CMakeLists.txt`
  sets `CMAKE_POLICY_VERSION_MINIMUM` to 3.5 before `FetchContent_MakeAvailable`
  to get past it.
- **doctest's `Approx(x).epsilon(0.0)` is never true.** For exact equality write
  `a == b`.
- **Tolerances must be relative, not absolute.** Reserves run to billions, so a
  fixed `1e-6` is tighter than the rounding error of summing a path's payments.
  Two invariant tests failed this way.
- **data.gov.sg returns 403 to a request with no User Agent header.** This is
  very likely why `PREBUILD_CHECKS.md` records 403 on every novelty API call.
  Its `query` parameter is also ignored and there is no search endpoint, so
  dataset discovery meant paging all 563 pages.
- The MAS API Gateway served a maintenance page on every path tried on both
  20 and 21 Dec 2026. Rates come from data.gov.sg dataset
  `d_5fe5a4bb4a1ecc4d8a56a095832e2b24`, which carries SGS yields at 2, 5, 10, 15
  and 20 years, the 1 year Treasury bill yield, SORA and 3 month compounded
  SORA, with MAS named as the source.

## What needs Vijay

- The gate 1 decision. Whether this project continues at all.
- Which issuer to calibrate against, if calibration proceeds.
- Any publication, release, or push to a remote. There is no remote and nothing
  has been pushed.
