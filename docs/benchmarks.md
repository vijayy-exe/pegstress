# Benchmarks

Measured 2026-12-22 on the machine named below. These
numbers do not transfer to other hardware or to another build type.

## Machine and build

- CPU: aarch64
- Cores reported: 4
- Platform: Linux-6.8.0-149-generic-aarch64-with-glibc2.35
- Python: 3.10.12
- Build: CMake Release, the default in CMakeLists.txt
- Threads: the scaling table below sets them. Every other table on this page is single threaded.

Scenario: `scenarios/severe.yaml`, which is the heaviest shipped scenario.

## Paths a second, against path count

| paths | median seconds | paths a second | repeats |
| --- | --- | --- | --- |
| 1,000 | 0.0607 | 16,485 | 3 |
| 5,000 | 0.3049 | 16,399 | 3 |
| 20,000 | 1.2163 | 16,444 | 3 |
| 100,000 | 6.1011 | 16,390 | 3 |

From 1,000 to 100,000 paths, a 100 times increase, wall clock rose 100.6 times. A path loop with no shared state should scale linearly, and a ratio near the path ratio is what that looks like.

## Against the numpy reference

| implementation | paths | seconds | paths a second |
| --- | --- | --- | --- |
| C++ core | 100,000 | 6.1011 | 16,390 |
| numpy reference | 500 | 0.9107 | 549 |

Speedup on identical parameters: 30 times, comparing paths a second rather than wall clock, since the two were run over different path counts.

What the comparison is and is not. Both implement the same model and agree within Monte Carlo error, which is checked in `tests/test_reference_agreement.py`. But the reference is written to be read, not to be fast, and its inner loop is Python rather than vectorised numpy. So this figure is a readability baseline and it is weak evidence for the core being worth writing. Treat the worker count table above as the stronger evidence, since it measures the same code against itself.

## Against worker count

`run_paths` over 40,000 paths, Release build.

| threads | median seconds | paths a second | speedup | results identical |
| --- | --- | --- | --- | --- |
| 1 | 2.4236 | 16,504 | 1.00 | yes |
| 2 | 1.2513 | 31,966 | 1.94 | yes |
| 4 | 0.6478 | 61,749 | 3.74 | yes |

Each worker takes a contiguous block of paths and writes its results by index, so nothing is shared and nothing is locked. Every path seeds its own generator from the path index, which is why the last column holds: the numbers do not depend on the worker count, only the wall clock does. A no in that column would mean the parallelism is wrong.

## Where the time goes, and what numpy does with it

Measured on 22 Dec 2026 on the four core aarch64 machine, on `scenarios/severe.yaml`, single threaded. The cost of crossing into the extension was measured separately, at 0.16 microseconds a call against a 38 microsecond workload, so it is not what any of this turns on.

| component | microseconds a path | share of a path |
| --- | --- | --- |
| arrival generation | 38.1 | 64% |
| waterfall, queue and payout | 22.3 | 36% |
| whole path | 60.4 | 100% |

Removing price impact entirely, which removes the bisection in the liquidation search, changes a path's cost by less than a percent. The search is not where the time is.

So arrival generation is the component worth comparing, and `bench/vectorised_arrivals.py` compares it. A numpy implementation vectorised across paths rather than within one does 94,970 paths a second against the core's 26,216, which is 3.62 times faster.

### What that means for the compiled core

It is not the fast choice for this workload, and this page should not pretend otherwise. On the component that is most of the work, well written numpy beats it by a factor of three and a half, because the thinning loop takes one candidate step per path at a time and that is exactly the shape numpy is built for. The fifteen times figure against `pegstress/reference.py` measures how much faster compiled code is than a Python loop written to be read, which was never in doubt.

What the core still earns is narrower and worth stating accurately. It runs paths independently, so it parallelises to 3.75 times on four cores with bit identical results, where a vectorised implementation holds every path in memory at once and a padded times array across paths with very different event counts is what that costs. It supports per path tracing, property tests on invariants and sanitizer runs. And it is checked against a second implementation, which is what makes any of its numbers believable.

The honest summary: the C++ is justified as the checkable, traceable, parallel implementation, not as the fastest one. A vectorised numpy version of the whole model would likely beat it single threaded, and nobody has written one.

## Sanitizers

The C++ tests were built and run under the address sanitizer and the undefined behaviour sanitizer, separately, with `-DPEGSTRESS_ASAN=ON` and `-DPEGSTRESS_UBSAN=ON`. Both passed all 23 cases and every assertion with no report. Rerunning them is part of changing the core, not an optional extra.
