# Benchmarks

Measured 2026-12-21 on the machine named below. These
numbers do not transfer to other hardware or to another build type.

## Machine and build

- CPU: Apple M1
- Cores reported: 8
- Platform: macOS-26.7-arm64-arm-64bit-Mach-O
- Python: 3.14.8
- Build: CMake Release, the default in CMakeLists.txt
- Threads: one. The path loop is serial; nothing here is parallelised.

Scenario: `scenarios/severe.yaml`, which is the heaviest shipped scenario.

## Paths a second, against path count

| paths | median seconds | paths a second | repeats |
| --- | --- | --- | --- |
| 1,000 | 0.0569 | 17,580 | 3 |
| 5,000 | 0.2840 | 17,603 | 3 |
| 20,000 | 1.1343 | 17,632 | 3 |
| 100,000 | 5.6582 | 17,673 | 3 |

From 1,000 to 100,000 paths, a 100 times increase, wall clock rose 99.5 times. A path loop with no shared state should scale linearly, and a ratio near the path ratio is what that looks like.

## Against the numpy reference

| implementation | paths | seconds | paths a second |
| --- | --- | --- | --- |
| C++ core | 100,000 | 5.6582 | 17,673 |
| numpy reference | 500 | 0.4259 | 1,174 |

Speedup on identical parameters: 15 times, comparing paths a second rather than wall clock, since the two were run over different path counts.

What the comparison is and is not: both implement the same model and agree within Monte Carlo error, which is checked in `tests/test_reference_agreement.py`. The reference is written to be read rather than to be fast, and its inner loop is Python, not vectorised numpy. The arrival process and the liquidation search are sequential and depend on state carried from the previous event, so there is no obvious way to vectorise them across a path. A faster Python implementation is certainly possible; this is not a claim about the fastest Python, only a measurement against this reference.
