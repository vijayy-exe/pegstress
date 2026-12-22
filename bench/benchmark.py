"""Measure speed and write docs/benchmarks.md. Every figure in it is timed here.

    python bench/benchmark.py
"""

from __future__ import annotations

import os
import platform
import statistics
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

from pegstress import _core as core, reference
from pegstress.config import load_scenario

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vectorised_arrivals import generate_arrivals_vectorised  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def timed(f, repeats=7):
    f()
    out = []
    for _ in range(repeats):
        t = time.perf_counter()
        f()
        out.append(time.perf_counter() - t)
    return statistics.median(out)


def cpu() -> str:
    if platform.system() == "Darwin":
        return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                              capture_output=True, text=True).stdout.strip()
    return platform.machine()


def main():
    s = load_scenario(ROOT / "scenarios/severe.yaml")
    n = 40_000
    whole = {t: timed(lambda: core.run_paths_arrays(s.to_core(paths=n, threads=t)))
             for t in (1, 2, 4) if t <= (os.cpu_count() or 1)}
    first = core.run_paths_arrays(s.to_core(paths=n, threads=1))
    for t in whole:
        other = core.run_paths_arrays(s.to_core(paths=n, threads=t))
        assert all(np.array_equal(first[k], other[k], equal_nan=True) for k in first)
    arrivals = timed(lambda: core.arrival_totals(s.to_core(paths=n)))
    vector = timed(lambda: generate_arrivals_vectorised(
        paths=n, horizon=s.horizon_days, baseline=s.baseline_intensity,
        excitation=s.excitation, decay=s.decay, size_mu=s.size_mu,
        size_sigma=s.size_sigma, seed=1), 3)
    m = 300
    ref = timed(lambda: reference.run_paths_arrays(reference.from_core(s.to_core(paths=m))), 1)
    us = lambda seconds, paths: 1e6 * seconds / paths
    text = f"""# Benchmarks

Written by `bench/benchmark.py` on {date.today():%d %b %Y}. {cpu()}, {os.cpu_count()} cores,
{platform.system()}, CMake Release, `scenarios/severe.yaml`, {n:,} paths, median of
seven. Figures move with the machine.

| threads | paths a second | speedup |
| --- | --- | --- |
""" + "\n".join(f"| {t} | {n / v:,.0f} | {whole[1] / v:.2f} |" for t, v in whole.items()) + f"""

Results are identical for every thread count, checked array by array in this run.

One path takes {us(whole[1], n):.1f} microseconds. Generating its arrivals is
about {us(arrivals, n):.0f} of that when timed alone, which includes some memory allocation
the full run avoids.

| arrival generation only | paths a second |
| --- | --- |
| C++, one thread | {n / arrivals:,.0f} |
| numpy, vectorised across paths | {n / vector:,.0f} |

On this part alone, one thread against one, numpy runs at {arrivals / vector:.2f} times the speed
of the core. The core's case is the whole path, the threads and the tracing, not
this loop.

The readable reference in `pegstress/reference.py` does {m / ref:,.0f} paths a second.
It loops in Python and exists to check answers, so that gap is not evidence of
anything.

An earlier version of this page said numpy was 3.62 times faster than the core at
arrivals. That was a timing mistake. The C++ side was timed through a call that
builds a Python object for every arrival, and building them was most of the cost.
"""
    (ROOT / "docs/benchmarks.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
