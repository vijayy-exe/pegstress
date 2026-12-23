"""The buffer answer for a reserve file, and the command that prints it."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from pegstress import answer as A
from pegstress.cli import main

EX = Path(__file__).resolve().parents[1] / "examples" / "reserves"


@pytest.mark.parametrize("name", sorted(p.name for p in EX.glob("*.yaml")))
def test_every_example_reserve_loads(name):
    r = A.load_reserve(EX / name)
    s = A.scenario_for(r)
    assert abs(sum(b.weight for b in s.buckets) - 1) < 1e-6
    assert r.source


def test_bad_reserves_get_clear_errors(tmp_path):
    cases = {
        "name: x\nreserve: []\n": "missing 'source'",
        "name: x\nsource: y\nreserve: []\n": "must be a list",
        "name: x\nsource: y\nreserve:\n  - {weight: 0.4}\n": "add to 0.400000",
        "name: x\nsource: y\nfoo: 1\nreserve:\n  - {weight: 1}\n": "unknown keys",
        "[1, 2": "not valid YAML",
    }
    for text, message in cases.items():
        f = tmp_path / "r.yaml"
        f.write_text(text)
        with pytest.raises(A.ReserveError, match=message):
            A.load_reserve(f)


def test_a_bucket_error_names_the_field(tmp_path):
    f = tmp_path / "r.yaml"
    f.write_text("name: x\nsource: y\nreserve:\n  - {name: a, class: cash, weight: 1, "
                 "haircut: 1.5, lag_days: 0, impact_k: 0}\n")
    with pytest.raises(A.ReserveError, match="haircut"):
        A.scenario_for(A.load_reserve(f))


def test_central_draw_is_the_calibrated_scenario():
    r = A.load_reserve(EX / "bills_and_deposits.yaml")
    base = A.scenario_for(r)
    s = A.draw(base, -np.ones(8), 1.0)
    assert s.baseline_intensity == pytest.approx(base.baseline_intensity, rel=1e-3)
    assert s.excitation == pytest.approx(base.excitation, rel=1e-3)
    assert s.size_samples == base.size_samples
    assert s.decay == pytest.approx(base.decay)
    assert s.impact_half_life_days == pytest.approx(base.impact_half_life_days)
    assert s.start_weekday == base.start_weekday
    for a, b in zip(s.buckets, base.buckets):
        assert a.haircut == pytest.approx(b.haircut) and a.impact_k == pytest.approx(b.impact_k)


def test_a_frozen_deposit_needs_a_buffer_once_the_run_is_big():
    r = A.load_reserve(EX / "usdc_jan2023.yaml")
    small = A.answer(r, scale=1, draws=2, paths=1000, central_paths=4000, threads=4)
    big = A.answer(r, scale=3, draws=2, paths=1000, central_paths=4000, threads=4)
    assert small.central.buffer < big.central.buffer
    # Everyone redeems at three times the pace, so the frozen 7.8% must be covered.
    assert 0.06 < big.central.buffer < 0.09


def test_the_command_prints_the_answer(capsys):
    code = main(["buffer", str(EX / "bills_and_deposits.yaml"), "--draws", "2", "--paths", "500"])
    out = capsys.readouterr().out
    assert code == 0
    for words in ("Buffer above par", "simulation error", "vary over their ranges",
                  "moves it most", "Main caveat", "Not endorsed"):
        assert words in out


def test_the_command_refuses_bad_arguments(capsys, tmp_path):
    assert main(["buffer", str(tmp_path / "missing.yaml")]) == 2
    assert "no such file" in capsys.readouterr().err
    assert main(["buffer", str(EX / "bills_and_deposits.yaml"), "--target", "2"]) == 2
    assert main(["buffer", str(EX / "bills_and_deposits.yaml"), "--scale", "0"]) == 2


def test_run_scale_multiplies_demand_and_keeps_clustering():
    from pegstress import frontier as F
    r = A.load_reserve(EX / "bills_and_deposits.yaml")
    one, three = A.scenario_for(r, 1.0), A.scenario_for(r, 3.0)
    assert three.excitation / three.decay == pytest.approx(one.excitation / one.decay)
    assert F.expected_demand_fraction(three) == pytest.approx(3 * F.expected_demand_fraction(one))
    d1, d3 = A.draw(one, -np.ones(8), 1.0), A.draw(three, -np.ones(8), 3.0)
    assert d3.excitation / d3.decay == pytest.approx(d1.excitation / d1.decay)
    assert F.expected_demand_fraction(d3) == pytest.approx(3 * F.expected_demand_fraction(d1))
