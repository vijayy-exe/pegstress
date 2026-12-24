"""Command line interface.

`pegstress run scenarios/base.yaml` is the one command the project promises:
it simulates the scenario, sweeps it if the file asks for a sweep, and writes a
dated report with every assumption printed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pegstress import __version__


def _add_run(subparsers) -> None:
    run = subparsers.add_parser("run", help="simulate a scenario and write a report")
    run.add_argument("scenario", help="path to a scenario YAML file")
    run.add_argument("--out", default="reports", help="directory for the report (default reports)")
    run.add_argument("--paths", type=int, help="override the path count in the scenario")
    run.add_argument("--quantile", type=float, default=0.99, help="tail quantile (default 0.99)")
    run.add_argument("--no-charts", action="store_true", help="skip the charts")
    run.add_argument(
        "--no-sweep",
        action="store_true",
        help="ignore the sweep block in the scenario file",
    )


def _add_summary(subparsers) -> None:
    summary = subparsers.add_parser(
        "summary", help="print the metrics for a scenario without writing a report"
    )
    summary.add_argument("scenario")
    summary.add_argument("--paths", type=int)
    summary.add_argument("--quantile", type=float, default=0.99)


def _add_sweep(subparsers) -> None:
    sweep = subparsers.add_parser("sweep", help="print a sweep table for a scenario")
    sweep.add_argument("scenario")
    sweep.add_argument(
        "--field",
        help="sweep this field instead of the block in the file",
    )
    sweep.add_argument(
        "--values",
        help="comma separated values to sweep, required with --field",
    )
    sweep.add_argument("--paths", type=int)


def _add_fetch(subparsers) -> None:
    fetch = subparsers.add_parser(
        "fetch-data", help="fetch published Singapore interest rates into the cache"
    )
    fetch.add_argument("--cache", default="data/cache")
    fetch.add_argument("--force", action="store_true", help="refetch even if cached")


def _add_buffer(subparsers) -> None:
    buf = subparsers.add_parser(
        "buffer",
        help="how much reserve above par keeps a serious missed deadline below a target chance",
        description=(
            "Reads a reserve file (see examples/reserves) and prints the buffer above par "
            "that keeps the chance of a serious miss, more than 1%% of coins unpaid past "
            "the deadline, at or below --target. The run is the March 2023 USDC pace from "
            "scenarios/calibrated.yaml, times --scale."
        ),
    )
    buf.add_argument("reserve", help="reserve file, for example examples/reserves/bills_and_deposits.yaml")
    buf.add_argument("--target", type=float, default=0.01, help="chance to stay under (default 0.01)")
    buf.add_argument("--scale", type=float, default=1.0,
                     help="run size as a multiple of the March 2023 USDC pace (default 1)")
    buf.add_argument("--window", type=int, default=5, help="deadline in business days (default 5)")
    buf.add_argument("--draws", type=int, default=40, help="parameter draws for the range (default 40)")
    buf.add_argument("--paths", type=int, default=4000, help="paths for each draw (default 4000)")
    buf.add_argument("--threads", type=int, default=4)
    buf.add_argument("--seed", type=int, default=0)


def _print_buffer(args) -> int:
    from pegstress import answer as A

    reserve = A.load_reserve(args.reserve)
    if args.draws < 1 or args.paths < 100:
        raise A.ReserveError("--draws must be at least 1 and --paths at least 100")
    if args.threads < 0:
        raise A.ReserveError("--threads must be 0 or more (0 and 1 both run on one thread)")
    ans = A.answer(reserve, target=args.target, scale=args.scale, window=args.window,
                   draws=args.draws, paths=args.paths, threads=args.threads, seed=args.seed)
    lo, mid, hi = ans.range()
    c = ans.central
    top = ans.moves_most()
    print(f"Reserve: {reserve.name}")
    print(f"Source:  {reserve.source}")
    print(f"Run:     {args.scale:g} times the pace of USDC redemptions in March 2023, "
          f"deadline {args.window} business days")
    print()
    print(f"Buffer above par for a serious miss chance of {args.target:.2%} or less: "
          f"{A.fmt(c.buffer if not c.above_range else float('inf'))}")
    if not c.above_range and c.sim_low == c.sim_low:
        sim = (f"{A.fmt(c.sim_low)} to {A.fmt(c.sim_high)}" if c.sim_high - c.sim_low >= 1e-4
               else "less than 0.01 percentage points either way")
        step = (f"; searched to steps of {c.resolution * 100:.2f} percentage points"
                if c.resolution > 0 else "")
        print(f"  simulation error alone: {sim}{step}")
    print(f"  when the uncertain inputs vary over their ranges: {A.fmt(lo)} to {A.fmt(hi)} "
          f"(5th to 95th percentile of {len(ans.draws)} draws)")
    avg, at_par = ans.averaged()
    print(f"  averaged over those ranges: chance at par {at_par:.2%}, buffer {A.fmt(avg)}")
    if top is None:
        print("  assumption that moves it most: none in the ranges tried")
    else:
        a, b = ans.swing[top]
        print(f"  assumption that moves it most: {top} ({A.WORDS[top]}), "
              f"{A.fmt(a)} to {A.fmt(b)} from low to high")
    print()
    print(f"Main caveat: {A.caveat(reserve, ans)}")
    print("A model output under stated assumptions, not an assessment of any issuer and not "
          "advice. Not endorsed by MAS or any regulator.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pegstress",
        description=(
            "Test a stablecoin reserve against a bad run. Start with "
            "`pegstress init reserve.yaml`, then `pegstress check reserve.yaml`. "
            "A test under stated assumptions; not advice, not an assessment of an issuer, "
            "not endorsed by MAS or any regulator."
        ),
    )
    parser.add_argument("--version", action="version", version=f"pegstress {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    from pegstress import product_cli
    product_cli.add_parsers(subparsers)
    _add_run(subparsers)
    _add_summary(subparsers)
    _add_sweep(subparsers)
    _add_fetch(subparsers)
    _add_buffer(subparsers)
    return parser


def _load(path: str, paths: int | None):
    from pegstress.config import load_scenario
    from dataclasses import replace

    scenario = load_scenario(path)
    if paths is not None:
        if paths < 1:
            raise SystemExit("--paths must be at least 1")
        scenario = replace(scenario, paths=paths)
    return scenario


def _parse_values(text: str) -> list:
    values = []
    for piece in text.split(","):
        piece = piece.strip()
        if not piece:
            continue
        try:
            values.append(int(piece) if piece.isdigit() else float(piece))
        except ValueError:
            values.append(piece)
    if not values:
        raise SystemExit("--values parsed to nothing")
    return values


def main(argv: list[str] | None = None) -> int:
    from pegstress.answer import ReserveError
    from pegstress.config import ConfigError

    from pegstress.product import InputError

    args = build_parser().parse_args(argv)

    try:
        if args.command in ("check", "report", "init"):
            from pegstress import product_cli

            return product_cli.run(args)

        if args.command == "fetch-data":
            from pegstress import data

            payload = data.fetch(args.cache, force=args.force)
            print(f"Cached {len(payload['records'])} series, retrieved {payload['retrieved_at']}.")
            print(f"Cache: {Path(args.cache) / data.CACHE_NAME}")
            print(payload["attribution"])
            return 0

        if args.command == "buffer":
            return _print_buffer(args)

        scenario = _load(args.scenario, getattr(args, "paths", None))

        if args.command == "summary":
            from pegstress.scenarios import summarise_scenario

            summary = summarise_scenario(scenario, args.quantile)
            width = max(len(k) for k in summary.as_dict())
            for key, value in summary.as_dict().items():
                print(f"{key.replace('_', ' '):<{width}}  {value}")
            return 0

        if args.command == "sweep":
            from pegstress.scenarios import run_sweep

            if args.field:
                if not args.values:
                    raise SystemExit("--field needs --values")
                sweep = {args.field: _parse_values(args.values)}
            else:
                sweep = scenario.sweep
                if not sweep:
                    raise SystemExit(
                        f"{args.scenario} has no sweep block. Pass --field and --values, "
                        "or use scenarios/sweep_window.yaml."
                    )
            for point in run_sweep(scenario, sweep):
                s = point.summary
                print(
                    f"{point.label():<55} breach={s.breach_probability:.4f} "
                    f"ES={s.expected_shortfall:,.0f} peak_unmet={s.mean_peak_unmet:,.0f}"
                )
            return 0

        if args.command == "run":
            from pegstress.report import build
            from pegstress.scenarios import run_sweep

            points = None
            if scenario.sweep and not args.no_sweep:
                print(
                    f"Sweeping {len(scenario.sweep)} field(s) in {args.scenario}; "
                    "pass --no-sweep to skip.",
                    file=sys.stderr,
                )
                points = run_sweep(scenario, scenario.sweep, args.quantile)
            path = build(
                scenario,
                out_dir=args.out,
                charts=not args.no_charts,
                quantile=args.quantile,
                sweep_points=points,
            )
            print(f"Wrote {path}")
            return 0

    except ReserveError as exc:
        print(f"Reserve error. {exc}", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"Scenario error. {exc}", file=sys.stderr)
        return 2
    except InputError as exc:
        print(f"Reserve error. {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"Invalid configuration. {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"File error. {exc.strerror or exc}: {exc.filename or ''}".rstrip(": "), file=sys.stderr)
        return 2

    raise SystemExit(f"unknown command {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
