"""Report generation.

The report prints every assumption that shaped the numbers in it, says what the
numbers are not, and dates itself. A reader who has only the report should be
able to tell which figures came from published data, which were assumed, and
what command to run to get the same numbers back.
"""

from __future__ import annotations

import platform
import subprocess
from datetime import date
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from pegstress import data as sgdata
from pegstress import metrics
from pegstress.config import Scenario
from pegstress.scenarios import REGULATORY_LEVERS, SweepPoint, run_scenario

DISCLAIMER = (
    "This tool models the Monetary Authority of Singapore's September 2026 "
    "consultation draft on stablecoin regulation under the Payment Services Act. "
    "That draft is not law. As of 21 Dec 2026 no enactment date had been found. "
    "The tool is not endorsed, approved or certified by MAS, it is not a "
    "compliance product, and it does not assess any real issuer. Every reserve "
    "figure in the shipped scenarios is a placeholder, not any issuer's "
    "disclosed position."
)

LIMITS = [
    "Nothing is calibrated. Price impact, request sizes and clustering are "
    "assumptions, and the answer depends on all three. See docs/findings.md.",
    "Redemptions react to the issuer's state only when the scenario sets "
    "feedback, and not at all to news.",
    "There is one issuer. Contagion between issuers is out of scope.",
    "There are no inflows. No yield is accrued and no stablecoins are issued "
    "during a path, so reserve assets can only fall. Published yields are "
    "reported for context and do not feed the simulation.",
    "Each sale is priced on its own size, as if the market had fully recovered "
    "from the one before, which understates the cost of selling day after day.",
    "Liquidation is cheapest first, with a shorter settlement lag breaking a "
    "tie. A real treasury would weigh cost against urgency; this one does not.",
    "The redemption window, the required reserve ratio and every haircut, lag "
    "and impact coefficient are parameters. The values shipped are assumptions "
    "unless the report says otherwise beside them.",
    "Monte Carlo figures carry sampling error. Standard errors are given for "
    "the breach probability; tail figures from the worst one percent of paths "
    "are noisier than the headline numbers.",
]


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def _fmt(value: Any) -> str:
    if value is None:
        return "not set"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        if value != value:  # NaN
            return "not applicable"
        if abs(value) >= 1e6:
            return f"{value:,.0f}"
        if abs(value) >= 1000:
            return f"{value:,.2f}"
        return f"{value:.6g}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _charts(arrays: dict, out_dir: Path, name: str) -> list[tuple[str, str]]:
    """Write the charts and return a list of caption and filename pairs.

    Importing matplotlib here rather than at module scope keeps a plain
    `pegstress run --no-charts` free of the dependency.
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    written: list[tuple[str, str]] = []

    unmet = np.asarray(arrays["peak_unmet"], dtype=float)
    if unmet.size and unmet.max() > 0:
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.hist(unmet / 1e6, bins=50, color="#30506e")
        ax.set_xlabel("peak unmet demand, millions")
        ax.set_ylabel("paths")
        ax.set_title("Distribution of peak unmet demand")
        fig.tight_layout()
        filename = f"{name}_peak_unmet.png"
        fig.savefig(out_dir / filename, dpi=140)
        plt.close(fig)
        written.append(("Peak unmet demand across paths", filename))

    times = np.asarray(arrays["time_to_first_breach"], dtype=float)
    times = times[np.isfinite(times)]
    if times.size:
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.hist(times, bins=40, color="#8c3b2f")
        ax.set_xlabel("days from the start of the path")
        ax.set_ylabel("breaching paths")
        ax.set_title("Time to first breach, breaching paths only")
        fig.tight_layout()
        filename = f"{name}_breach_time.png"
        fig.savefig(out_dir / filename, dpi=140)
        plt.close(fig)
        written.append(("Time to first breach", filename))

    coverage = np.asarray(arrays["terminal_par_coverage"], dtype=float)
    if coverage.size:
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.hist(coverage, bins=50, color="#2f5d50")
        ax.axvline(1.0, color="black", linewidth=1, linestyle="--")
        ax.set_xlabel("terminal par coverage, assets over outstanding liabilities")
        ax.set_ylabel("paths")
        ax.set_title("Terminal par coverage")
        fig.tight_layout()
        filename = f"{name}_coverage.png"
        fig.savefig(out_dir / filename, dpi=140)
        plt.close(fig)
        written.append(("Terminal par coverage", filename))

    return written


def _sweep_chart(points: Sequence[SweepPoint], out_dir: Path, name: str) -> str | None:
    swept = sorted({k for p in points for k in p.overrides})
    if len(swept) != 1:
        return None
    field = swept[0]
    xs = [p.overrides[field] for p in points]
    if not all(isinstance(x, (int, float)) for x in xs):
        return None

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ys = [p.summary.breach_probability for p in points]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(xs, ys, marker="o", color="#30506e")
    ax.set_xlabel(field.replace("_", " "))
    ax.set_ylabel("probability of breach")
    ax.set_title(f"Breach probability against {field.replace('_', ' ')}")
    ax.set_ylim(bottom=0)
    fig.tight_layout()
    filename = f"{name}_sweep_{field}.png"
    fig.savefig(out_dir / filename, dpi=140)
    plt.close(fig)
    return filename


def build(
    scenario: Scenario,
    out_dir: str | Path = "reports",
    charts: bool = True,
    quantile: float = 0.99,
    sweep_points: Sequence[SweepPoint] | None = None,
    cache_dir: str | Path = "data/cache",
) -> Path:
    """Run the scenario and write a dated report. Returns the report path."""
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    name = f"{scenario.name}_{today}"

    arrays = run_scenario(scenario)
    summary = metrics.summarise(arrays, scenario.circulation, quantile)
    stderr = metrics.breach_probability_stderr(arrays)

    chart_files = _charts(arrays, directory, name) if charts else []
    sweep_chart = (
        _sweep_chart(sweep_points, directory, name) if charts and sweep_points else None
    )

    lines: list[str] = []
    add = lines.append

    add(f"# pegstress report: {scenario.name}")
    add("")
    add(f"Generated {today}. Unofficial.")
    add("")
    add("## What this is not")
    add("")
    add(DISCLAIMER)
    add("")

    add("## Headline")
    add("")
    add(f"- Paths simulated: {_fmt(summary.paths)}")
    add(
        f"- Probability of a redemption going unpaid past the window: "
        f"{summary.breach_probability:.4f}, standard error {stderr:.4f}"
    )
    add(
        f"- Redemption window used: {_fmt(scenario.redemption_window_days)} days "
        "(an assumption, not a published MAS figure)"
    )
    add(f"- Required reserve ratio used: {_fmt(scenario.min_reserve_ratio)} (draft value)")
    add(f"- Mean peak unmet demand: {_fmt(summary.mean_peak_unmet)}")
    add(
        f"- Expected shortfall at the {summary.shortfall_quantile:g} quantile: "
        f"{_fmt(summary.expected_shortfall)}"
    )
    add(f"- Mean terminal par coverage: {_fmt(summary.mean_terminal_par_coverage)}")
    add(f"- Lowest terminal par coverage on any path: {_fmt(summary.min_terminal_par_coverage)}")
    if summary.truncated_paths:
        add(
            f"- Paths where demand reached the whole float and was truncated: "
            f"{_fmt(summary.truncated_paths)} of {_fmt(summary.paths)}"
        )
    add("")

    add("## Every number this run used")
    add("")
    add("| parameter | value |")
    add("| --- | --- |")
    for key, value in scenario.assumptions().items():
        add(f"| {key} | {_fmt(value)} |")
    add("")
    if scenario.notes:
        add("Notes carried in the scenario file:")
        add("")
        for note in scenario.notes:
            add(f"- {' '.join(note.split())}")
        add("")

    add("## Results")
    add("")
    add("| metric | value |")
    add("| --- | --- |")
    for key, value in summary.as_dict().items():
        add(f"| {key.replace('_', ' ')} | {_fmt(value)} |")
    add("")

    if sweep_points:
        add("## Sweep")
        add("")
        add("Each point reruns from the same seed, so a difference between two")
        add("points is a difference in the parameter and not in the draws.")
        add("")
        add("| point | breach probability | expected shortfall | mean peak unmet |")
        add("| --- | --- | --- | --- |")
        for point in sweep_points:
            s = point.summary
            add(
                f"| {point.label()} | {s.breach_probability:.4f} | "
                f"{_fmt(s.expected_shortfall)} | {_fmt(s.mean_peak_unmet)} |"
            )
        add("")
        if sweep_chart:
            add(f"![Breach probability against the swept parameter]({sweep_chart})")
            add("")
        levers = [f for f in REGULATORY_LEVERS if any(f in p.overrides for p in sweep_points)]
        if levers:
            add(
                "Regulatory levers swept here: "
                + ", ".join(lever.replace("_", " ") for lever in levers)
                + "."
            )
            add("")

    if chart_files:
        add("## Charts")
        add("")
        for caption, filename in chart_files:
            add(f"![{caption}]({filename})")
            add("")

    add("## Published data used")
    add("")
    try:
        payload = sgdata.load(cache_dir)
    except sgdata.DataError as exc:
        add(f"None. {exc}")
        add("")
        add(
            "No published rate is used by the simulation itself in any case: this "
            "model has no inflows, so yields are reported for context only."
        )
        add("")
    else:
        period = sgdata.latest_period(payload)
        add(f"Retrieved {payload['retrieved_at']}, most recent month in the data {period}.")
        add("")
        add("| asset class | yield a year | series | note |")
        add("| --- | --- | --- | --- |")
        for asset_class, info in sgdata.yields_by_class(payload, period).items():
            rate = info["yield_pa"]
            add(
                f"| {asset_class} | {'not available' if rate is None else f'{rate * 100:.4g} percent'} "
                f"| {info['series'] or 'none'} | {info['note']} |"
            )
        add("")
        add(
            "These yields are context, not inputs. The model has no inflows, so no "
            "yield affects any figure above."
        )
        add("")
        add(payload["attribution"])
        add("")

    add("## Limits")
    add("")
    for limit in LIMITS:
        add(f"- {limit}")
    add("")

    add("## Reproducing this")
    add("")
    source = scenario.source or "the scenario passed in"
    add(f"- Scenario file: `{source}`")
    add(f"- Command: `pegstress run {source}`")
    add(f"- Seed: {scenario.seed}. The same seed and the same build give the same numbers.")
    commit = _git_commit()
    if commit:
        add(f"- Code version: commit `{commit}`")
    add(f"- Platform: {platform.platform()}, Python {platform.python_version()}")
    add("")

    path = directory / f"{name}.md"
    path.write_text("\n".join(lines))
    return path
