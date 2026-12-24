"""Print the data blocks embedded in explorer/index.html, from the files they come from.

    python scripts/explorer_data.py            # the DATA block
    python scripts/explorer_data.py --rules    # the RULES block, from pegstress/product.py

tests/test_explorer.py checks that the page carries exactly this block, so the page
cannot drift from the calibrated sizes or the replay inputs.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from pegstress.config import read_sizes

ROOT = Path(__file__).resolve().parents[1]


def data() -> dict:
    spec = importlib.util.spec_from_file_location("replay", ROOT / "bench" / "replay.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    scored, _ = R.events()
    weekday = {"monday": 0, "thursday": 3, "saturday": 5}
    events = []
    for e, miss in scored:
        events.append(dict(
            name=e["name"], circulation=e["circulation"], window=e["window"],
            weekday=weekday[e["start"]], run=e["run"], missed=miss,
            buckets=[dict(name=b["name"], amount=b["amount"], haircut=b["haircut"],
                          lag=b["lag_days"], impact=b["impact_k"]) for b in e["buckets"]]))
    sizes = read_sizes(ROOT / "scenarios" / "data" / "usdc_mar2023_event_shares.txt")
    return dict(sizes=list(sizes), events=events)


def block() -> str:
    return "const DATA = " + json.dumps(data(), separators=(",", ":")) + ";"


def rules() -> dict:
    """The product rules, kinds, choices and yields, from pegstress/product.py, which
    is the one place they are defined."""
    from pegstress import __version__
    from pegstress import product as P
    return dict(RULES=P.RULES, KINDS=P.KINDS, ORDER=P.ORDER, RUNS=P.RUNS,
                DEADLINES={str(k): v for k, v in P.DEADLINES.items()}, INPUTS=P.INPUTS,
                VERDICTS=P.VERDICTS, CAUSES=P.CAUSES, LADDER=P.LADDER, FIXES=P.FIXES,
                YIELD_OF=P.YIELD_OF, YIELDS=P.yields(), EXAMPLES=P.EXAMPLES,
                ASSUMPTIONS=P.ASSUMPTIONS, DISCLAIMER=P.DISCLAIMER, DEFAULT=P.DEFAULT,
                VERSION=__version__)


def rules_block() -> str:
    return "const RULES = " + json.dumps(rules(), separators=(",", ":")) + ";"


if __name__ == "__main__":
    import sys
    print(rules_block() if "--rules" in sys.argv else block())
