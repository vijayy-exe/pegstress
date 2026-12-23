"""Print the data block embedded in explorer/index.html, from the files it comes from.

    python scripts/explorer_data.py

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


if __name__ == "__main__":
    print(block())
