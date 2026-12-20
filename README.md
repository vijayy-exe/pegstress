# pegstress

Unofficial simulator of stablecoin reserve adequacy under clustered redemption
runs. A C++17 Monte Carlo core with a numpy reference implementation for cross
checking, parameterised on the Monetary Authority of Singapore's September 2026
consultation draft.

Status: the engine, the scenario loader, the sweeps, the report and the
benchmarks are built and tested. Calibration is not done. Every reserve figure
in the shipped scenarios is a placeholder.

## What this is not

It models a consultation draft that is not law. MAS consulted on stablecoin
rules under the Payment Services Act from 1 Sep to 16 Oct 2026; as of
20 Dec 2026 no enactment date had been found. MAS has not approved, endorsed or
certified this tool, and nothing here should be read as suggesting otherwise.

It is not a compliance product and it does not assess any real issuer. Its
output is a distribution under assumptions that are printed next to it.

## Install and run

Needs a C++17 compiler, CMake 3.20 or later and Python 3.11 or later.

```
python -m venv .venv && . .venv/bin/activate
pip install -e .
pegstress run scenarios/base.yaml
```

That writes a dated report to `reports/` listing every parameter the run used.

Other commands:

```
pegstress summary scenarios/severe.yaml
pegstress sweep scenarios/sweep_window.yaml
pegstress sweep scenarios/base.yaml --field redemption_window_days --values 1,3,5,10
pegstress fetch-data
```

Tests:

```
pip install -e ".[dev]" && python -m pytest
cmake -S . -B build -DPEGSTRESS_BUILD_TESTS=ON && cmake --build build && ./build/core_tests
```

Install it editable for development, as above. A non editable install puts the
compiled module in site packages, where the `pegstress/` directory in the source
tree shadows it, and the tests then fail to import `pegstress._core`. Run them
from a clean checkout or an editable install.

Verified from a clean clone on 21 Dec 2026: `pip install -e ".[dev]"`, 104
Python tests passing, 23 C++ test cases passing, and
`pegstress run scenarios/base.yaml` writing a report.

## The model in one paragraph

Redemptions arrive as a self exciting Hawkes process with an exponential
kernel, so that redemptions beget redemptions and runs cluster; a Poisson
baseline is available for comparison and the Hawkes process reduces to it when
excitation is zero. Each arrival carries a lognormal size, or a size resampled
from a file of observed redemptions if the scenario names one. The reserve is a set
of buckets with haircuts, settlement lags and square root or linear price
impact. Cash pays first and assets are then sold cheapest first, with proceeds
arriving after each bucket's lag. A request unpaid past the redemption window is
a breach. `docs/model.md` gives the detail and the limits.

## Benchmarks

Measured 21 Dec 2026 on an Apple M1, eight cores, macOS 26.7, CMake Release
build, single threaded, on `scenarios/severe.yaml`. Full table and method in
`docs/benchmarks.md`.

| implementation | paths a second |
| --- | --- |
| C++ core | 17,673 |
| numpy reference | 1,174 |

About fifteen times faster than the reference on identical parameters, and
within one percent of linear scaling from one thousand to one hundred thousand
paths. The reference is written to be read rather than to be fast, so this is a
measurement against that reference and not a claim about the fastest possible
Python.

The two implementations agree within four Monte Carlo standard errors across
five parameter settings and the shipped base scenario, which is what
`tests/test_reference_agreement.py` checks.

## Prior art

Searched on GitHub, PyPI and npm on 20 Dec 2026; the queries and results are in
`docs/prebuild.md`. This work is not new and nothing here is claimed as first or
only. Overlapping public work, all read from its README and file tree rather
than run:

- `mlassst/stablecoin-depeg-risk`, MIT, pushed 16 Dec 2026. A ruin model with
  Hawkes redemptions, lognormal sizes, tranched reserves with haircuts, linear
  price impact and settlement delays, applied to USDC in March 2023 and to MiCA
  reserve rules. This covers the same model as the one implemented here, for a
  different jurisdiction and without a compiled core.
- `devsoniclk/stablecoin-stress`, MIT, pushed 7 Dec 2026. Hourly redemption run
  stress tests where cash pays first and other assets settle later under a fire
  sale haircut. The same waterfall, with deterministic scenarios rather than
  Monte Carlo.
- `thanatchon36/stablerun`, MIT, pushed 6 Nov 2026, with a working paper and a
  Zenodo DOI. An agent based run model with a redemption queue, a liquidation
  waterfall and square root and linear price impact, aimed at spillover to the
  Treasury bill market. Broader in scope and better documented than this.
- `VeroniCup/dai-abm-simulation` and `Ahmed-Badi3/stablecoin-risk-lab` cover
  adjacent ground on collateralised and peg risk.

What is different here, and it is engineering rather than modelling: a C++17
core with a numpy reference implementation and a published speedup and agreement
test, strict YAML scenario validation with parameter sweeps, property tested
invariants, and MAS draft parameters rather than MiCA.

## Limits

Arrivals are exogenous, so the model cannot produce a run that starts because
the reserve is visibly thin. There is one issuer and no contagion. There are no
inflows, so published yields are reported for context and do not reach any
result. Price impact is static and prices do not recover. Liquidation is
cheapest first, which no real treasury is. Sizes are lognormal unless a file
of observed sizes is supplied, and such a file is resampled without smoothing.
Nothing is calibrated to any issuer. Full list in `docs/model.md`.

## Data and attribution

Published Singapore interest rates are fetched from data.gov.sg, cached under
`data/cache/` with the retrieval date, and printed in every report. The MAS API
Gateway served a maintenance page on every attempt on 20 and 21 Dec 2026, so the
fallback is used.

Contains information from Current Banks Interest Rates (End Of Period), Monthly
from data.gov.sg, published by the Singapore Department of Statistics with the
Monetary Authority of Singapore named as its source, made available under the
terms of the Singapore Open Data Licence version 1.0
(https://data.gov.sg/open-data-licence). Neither body endorses this tool.

## Repository layout

```
core/        C++17 simulation core and its unit tests
bindings/    pybind11 wrapper
pegstress/   Python package: config, scenarios, metrics, reference, report, CLI
scenarios/   shipped scenario files
bench/       benchmarks
docs/        model note, decisions, gate results, benchmarks
tests/       Python tests, including the property and agreement tests
```

`docs/decisions.md` records every modelling choice that was not forced, with the
options and the reasoning. `docs/prebuild.md` records the checks run before any
code was written, including the one that failed.
