"""The replays in bench/replay.py, checked against sums worked by hand."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("replay", ROOT / "bench" / "replay.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)


def test_svb_shortfall_matches_the_balance_sheet_by_hand():
    (_, _, (svb, _)), _ = R.events()
    late = float(R.late(svb["replay"], 1)[0])
    # 140 billion asked; 13.803 cash, 26.069 AFS less 1 bp, 76.169 HTM at fair value.
    by_hand = (140e9 - 13.803e9 - 26.069e9 * 0.9999 - 76.169e9) / 173.109e9
    assert late == pytest.approx(by_hand, abs=0.002)
    assert late >= by_hand - 1e-9   # price impact can only add to the shortfall


def test_usdc_run_is_the_supply_fall():
    falls = R.supply_falls(date(2023, 3, 11), date(2023, 3, 12))
    # 43.1760447 to 42.200261242 to 40.661099587 billion in the supply file.
    assert falls == pytest.approx([0.975783458e9, 1.539161655e9], rel=1e-9)
    assert R.supply_falls(date(2023, 3, 11), date(2023, 3, 11), shift=1) == pytest.approx([1.539161655e9])


def test_simulated_run_has_the_observed_expected_total():
    (_, (busd, _), _), _ = R.events()
    from pegstress import frontier as F
    assert F.expected_demand_fraction(busd["sim"]) == pytest.approx(5_343_933_013 / 16_715_680_443.70)
    assert busd["flat"].excitation == 0
    assert F.expected_demand_fraction(busd["flat"]) == pytest.approx(F.expected_demand_fraction(busd["sim"]))
