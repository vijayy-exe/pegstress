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
| 1,000 | 0.0610 | 16,383 | 3 |
| 5,000 | 0.3047 | 16,408 | 3 |
| 20,000 | 1.2247 | 16,331 | 3 |
| 100,000 | 6.1027 | 16,386 | 3 |

From 1,000 to 100,000 paths, a 100 times increase, wall clock rose 100.0 times. A path loop with no shared state should scale linearly, and a ratio near the path ratio is what that looks like.

## Against the numpy reference

| implementation | paths | seconds | paths a second |
| --- | --- | --- | --- |
| C++ core | 100,000 | 6.1027 | 16,386 |
| numpy reference | 500 | 0.7095 | 705 |

Speedup on identical parameters: 23 times, comparing paths a second rather than wall clock, since the two were run over different path counts.

What the comparison is and is not. Both implement the same model and agree within Monte Carlo error, which is checked in `tests/test_reference_agreement.py`. But the reference is written to be read, not to be fast, and its inner loop is Python rather than vectorised numpy. So this figure is a readability baseline and it is weak evidence for the core being worth writing. Treat the worker count table above as the stronger evidence, since it measures the same code against itself.

## Against worker count

`run_paths` over 40,000 paths, Release build.

| threads | median seconds | paths a second | speedup | results identical |
| --- | --- | --- | --- | --- |
| 1 | 2.4352 | 16,426 | 1.00 | yes |
| 2 | 1.2425 | 32,193 | 1.96 | yes |
| 4 | 0.6459 | 61,930 | 3.77 | yes |

Each worker takes a contiguous block of paths and writes its results by index, so nothing is shared and nothing is locked. Every path seeds its own generator from the path index, which is why the last column holds: the numbers do not depend on the worker count, only the wall clock does. A no in that column would mean the parallelism is wrong.

## What is still missing from this page

A numpy implementation vectorised across paths rather than within one. That is the baseline a reviewer should ask for and it is not here yet. Vectorising across paths is possible in principle: payment is first in first out, so the unpaid requests on a path are always a contiguous block, and the queue collapses to an index and a remainder rather than a list. What it costs is a padded array across paths with very different arrival counts. Until that exists, no claim is made about how this compares with well written numpy, Numba, or batched tensors.

## Sanitizers

The C++ tests were built and run under the address sanitizer and the undefined behaviour sanitizer, separately, with `-DPEGSTRESS_ASAN=ON` and `-DPEGSTRESS_UBSAN=ON`. Both passed all 23 cases and every assertion with no report. Rerunning them is part of changing the core, not an optional extra.
