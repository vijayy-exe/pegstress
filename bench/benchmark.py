"""Benchmarks: paths a second, how that scales with the path count, and the
speedup of the C++ core over the numpy reference on identical parameters.

Run it with `python bench/benchmark.py --write docs/benchmarks.md`. The report
it writes names the machine it ran on, because a paths a second figure with no
hardware beside it says nothing.

The reference is given a smaller path count than the core, since it is far
slower, and the speedup is computed from paths a second rather than from wall
clock, so the two counts do not have to match.
"""

from __future__ import annotations

import argparse
import platform
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pegstress import _core as core  # noqa: E402
from pegstress import reference  # noqa: E402
from pegstress.config import load_scenario  # noqa: E402

SCENARIO = Path(__file__).resolve().parents[1] / "scenarios" / "severe.yaml"


@dataclass
class Timing:
    paths: int
    seconds: float
    repeats: int

    @property
    def paths_per_second(self) -> float:
        return self.paths / self.seconds if self.seconds > 0 else float("nan")


def hardware() -> dict[str, str]:
    info = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "python": platform.python_version(),
    }
    try:
        if sys.platform == "darwin":
            info["cpu"] = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True, text=True, timeout=10,
            ).stdout.strip()
            info["cores"] = subprocess.run(
                ["sysctl", "-n", "hw.ncpu"], capture_output=True, text=True, timeout=10
            ).stdout.strip()
        elif sys.platform.startswith("linux"):
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.startswith("model name"):
                    info["cpu"] = line.split(":", 1)[1].strip()
                    break
            info["cores"] = str(len(
                [l for l in Path("/proc/cpuinfo").read_text().splitlines()
                 if l.startswith("processor")]
            ))
    except (OSError, subprocess.SubprocessError):
        pass
    return info


def time_core(cfg, paths: int, repeats: int = 3) -> Timing:
    cfg.paths = paths
    core.run_paths_arrays(cfg)  # warm the build and the caches
    runs = []
    for _ in range(repeats):
        start = time.perf_counter()
        core.run_paths_arrays(cfg)
        runs.append(time.perf_counter() - start)
    return Timing(paths, statistics.median(runs), repeats)


def time_reference(cfg, paths: int, repeats: int = 1) -> Timing:
    ref_cfg = reference.from_core(cfg, paths=paths)
    reference.run_paths_arrays(reference.from_core(cfg, paths=min(paths, 50)))
    runs = []
    for _ in range(repeats):
        start = time.perf_counter()
        reference.run_paths_arrays(ref_cfg)
        runs.append(time.perf_counter() - start)
    return Timing(paths, statistics.median(runs), repeats)


def run(core_paths: list[int], reference_paths: int, repeats: int) -> dict:
    scenario = load_scenario(SCENARIO)
    cfg = scenario.to_core()

    scaling = [time_core(cfg, n, repeats) for n in core_paths]
    biggest = max(scaling, key=lambda t: t.paths)
    ref = time_reference(cfg, reference_paths)

    return {
        "scenario": str(SCENARIO.relative_to(SCENARIO.parents[1])),
        "hardware": hardware(),
        "scaling": scaling,
        "reference": ref,
        "speedup": biggest.paths_per_second / ref.paths_per_second,
        "core_best": biggest,
    }


def render(results: dict) -> str:
    lines: list[str] = []
    add = lines.append
    hw = results["hardware"]

    add("# Benchmarks")
    add("")
    add(f"Measured {time.strftime('%Y-%m-%d')} on the machine named below. These")
    add("numbers do not transfer to other hardware or to another build type.")
    add("")
    add("## Machine and build")
    add("")
    add(f"- CPU: {hw.get('cpu', hw.get('processor', 'unknown'))}")
    add(f"- Cores reported: {hw.get('cores', 'unknown')}")
    add(f"- Platform: {hw['platform']}")
    add(f"- Python: {hw['python']}")
    add("- Build: CMake Release, the default in CMakeLists.txt")
    add("- Threads: one. The path loop is serial; nothing here is parallelised.")
    add("")
    add(f"Scenario: `{results['scenario']}`, which is the heaviest shipped scenario.")
    add("")

    add("## Paths a second, against path count")
    add("")
    add("| paths | median seconds | paths a second | repeats |")
    add("| --- | --- | --- | --- |")
    for timing in results["scaling"]:
        add(
            f"| {timing.paths:,} | {timing.seconds:.4f} | "
            f"{timing.paths_per_second:,.0f} | {timing.repeats} |"
        )
    add("")
    first, last = results["scaling"][0], results["scaling"][-1]
    ratio_paths = last.paths / first.paths
    ratio_time = last.seconds / first.seconds if first.seconds else float("nan")
    add(
        f"From {first.paths:,} to {last.paths:,} paths, a {ratio_paths:,.0f} times "
        f"increase, wall clock rose {ratio_time:,.1f} times. A path loop with no "
        "shared state should scale linearly, and a ratio near the path ratio is "
        "what that looks like."
    )
    add("")

    add("## Against the numpy reference")
    add("")
    ref = results["reference"]
    best = results["core_best"]
    add("| implementation | paths | seconds | paths a second |")
    add("| --- | --- | --- | --- |")
    add(f"| C++ core | {best.paths:,} | {best.seconds:.4f} | {best.paths_per_second:,.0f} |")
    add(f"| numpy reference | {ref.paths:,} | {ref.seconds:.4f} | {ref.paths_per_second:,.0f} |")
    add("")
    add(
        f"Speedup on identical parameters: {results['speedup']:,.0f} times, comparing "
        "paths a second rather than wall clock, since the two were run over "
        "different path counts."
    )
    add("")
    add(
        "What the comparison is and is not: both implement the same model and agree "
        "within Monte Carlo error, which is checked in "
        "`tests/test_reference_agreement.py`. The reference is written to be read "
        "rather than to be fast, and its inner loop is Python, not vectorised numpy. "
        "The arrival process and the liquidation search are sequential and depend on "
        "state carried from the previous event, so there is no obvious way to "
        "vectorise them across a path. A faster Python implementation is certainly "
        "possible; this is not a claim about the fastest Python, only a measurement "
        "against this reference."
    )
    add("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--paths",
        default="1000,5000,20000,100000",
        help="comma separated path counts for the core (default 1000,5000,20000,100000)",
    )
    parser.add_argument(
        "--reference-paths", type=int, default=500, help="path count for the reference"
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--write", help="write the report to this file as well as printing it")
    args = parser.parse_args()

    core_paths = sorted(int(p) for p in args.paths.split(",") if p.strip())
    results = run(core_paths, args.reference_paths, args.repeats)
    text = render(results)
    print(text)
    if args.write:
        path = Path(args.write)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        print(f"Wrote {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
