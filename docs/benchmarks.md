# Benchmarks

Written by `bench/benchmark.py` on 22 Dec 2026. aarch64, 4 cores,
Linux, CMake Release, `scenarios/severe.yaml`, 40,000 paths, median of
seven. Figures move with the machine.

| threads | paths a second | speedup |
| --- | --- | --- |
| 1 | 57,567 | 1.00 |
| 2 | 113,239 | 1.97 |
| 4 | 213,964 | 3.72 |

Results are identical for every thread count, checked array by array in this run.

One path takes 17.4 microseconds. Generating its arrivals is
about 11 of that when timed alone, which includes some memory allocation
the full run avoids.

| arrival generation only | paths a second |
| --- | --- |
| C++, one thread | 87,228 |
| numpy, vectorised across paths | 99,100 |

On this part alone, one thread against one, numpy runs at 1.14 times the speed
of the core. The core's case is the whole path, the threads and the tracing, not
this loop.

The readable reference in `pegstress/reference.py` does 505 paths a second.
It loops in Python and exists to check answers, so that gap is not evidence of
anything.

An earlier version of this page said numpy was 3.62 times faster than the core at
arrivals. That was a timing mistake. The C++ side was timed through a call that
builds a Python object for every arrival, and building them was most of the cost.
