"""The processed USDC burn and mint files: order, duplicates, totals, ranges."""

from __future__ import annotations

import csv
import datetime as dt
import gzip
from pathlib import Path

import pytest

PROC = Path(__file__).resolve().parents[1] / "data" / "processed"
START = dt.datetime(2022, 1, 1, tzinfo=dt.timezone.utc).timestamp()
END = dt.datetime(2023, 7, 1, tzinfo=dt.timezone.utc).timestamp()


def rows(name):
    with gzip.open(PROC / name, "rt") as fh:
        data = list(csv.reader(line for line in fh if not line.startswith("#")))
    return data[0], data[1:]


@pytest.fixture(scope="module")
def burns():
    return rows("usdc_burns.csv.gz")


@pytest.fixture(scope="module")
def mints():
    return rows("usdc_mints.csv.gz")


def test_columns(burns, mints):
    assert burns[0] == ["unix_time", "block", "log_index", "tx_hash", "burner", "amount_micro"]
    assert mints[0] == ["unix_time", "block", "log_index", "tx_hash", "minter", "to", "amount_micro"]


@pytest.mark.parametrize("which", ["burns", "mints"])
def test_order_duplicates_and_range(which, request):
    _, data = request.getfixturevalue(which)
    keys = [(int(r[1]), int(r[2])) for r in data]
    assert keys == sorted(keys)
    assert len(set((r[3], r[2]) for r in data)) == len(data)
    times = [int(r[0]) for r in data]
    assert all(START <= t < END for t in times)
    # Block time never goes backwards as the block number rises.
    assert all(a <= b for a, b in zip(times, times[1:]))
    assert all(int(r[-1]) > 0 for r in data)


def test_daily_totals_match_the_events(burns, mints):
    with open(PROC / "usdc_daily_flows.csv") as fh:
        daily = list(csv.DictReader(fh))
    assert sum(int(d["burn_micro"]) for d in daily) == sum(int(r[5]) for r in burns[1])
    assert sum(int(d["mint_micro"]) for d in daily) == sum(int(r[6]) for r in mints[1])
    assert sum(int(d["burn_count"]) for d in daily) == len(burns[1])
    # 546 days from 1 Jan 2022 to 30 Jun 2023; 15 Apr 2023 had no mint or burn at all.
    assert len(daily) == 545


def test_counts_are_the_ones_fetched(burns, mints):
    # Recorded when the file was built on 24 Dec 2026. A rebuild that changes
    # these means the source or the fetch changed, and should be looked at.
    assert len(burns[1]) == 101_656
    assert len(mints[1]) == 36_376
