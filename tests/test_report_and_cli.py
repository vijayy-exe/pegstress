"""The report and the command line, end to end on small path counts."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from pegstress import data
from pegstress.cli import main
from pegstress.config import load_scenario
from pegstress.report import build
from pegstress.scenarios import run_sweep
from tests.test_config import SCENARIOS
from tests.test_data import FIXTURE


@pytest.fixture
def small():
    return replace(load_scenario(SCENARIOS / "base.yaml"), paths=200)


@pytest.fixture
def cache(tmp_path):
    directory = tmp_path / "cache"
    directory.mkdir()
    (directory / data.CACHE_NAME).write_text(json.dumps(FIXTURE, sort_keys=True))
    return directory


def test_a_report_states_what_it_is_not(small, tmp_path, cache):
    path = build(small, out_dir=tmp_path, charts=False, cache_dir=cache)
    text = path.read_text()
    assert "not law" in text
    assert "not endorsed, approved or certified by MAS" in text
    assert "not a compliance product" in text
    assert "does not assess any real issuer" in text


def test_a_report_prints_every_assumption(small, tmp_path, cache):
    text = build(small, out_dir=tmp_path, charts=False, cache_dir=cache).read_text()
    for key in small.assumptions():
        assert key in text, f"{key} is missing from the report"


def test_a_report_labels_the_window_as_an_assumption(small, tmp_path, cache):
    text = build(small, out_dir=tmp_path, charts=False, cache_dir=cache).read_text()
    assert "an assumption, not a published MAS figure" in text


def test_a_report_carries_the_data_attribution(small, tmp_path, cache):
    text = build(small, out_dir=tmp_path, charts=False, cache_dir=cache).read_text()
    assert data.LICENCE in text
    assert "Contains information from" in text
    assert "context, not inputs" in text


def test_a_report_without_cached_data_says_so(small, tmp_path):
    text = build(
        small, out_dir=tmp_path, charts=False, cache_dir=tmp_path / "absent"
    ).read_text()
    assert "no cached rates" in text


def test_a_report_lists_its_limits_and_how_to_reproduce_it(small, tmp_path, cache):
    text = build(small, out_dir=tmp_path, charts=False, cache_dir=cache).read_text()
    assert "## Limits" in text
    assert "Redemption arrivals are exogenous" in text
    assert f"Seed: {small.seed}" in text
    assert "pegstress run" in text


def test_a_report_includes_a_sweep_when_one_is_given(tmp_path, cache):
    scenario = replace(load_scenario(SCENARIOS / "sweep_window.yaml"), paths=100)
    points = run_sweep(scenario, {"redemption_window_days": [1, 5]})
    text = build(
        scenario, out_dir=tmp_path, charts=False, sweep_points=points, cache_dir=cache
    ).read_text()
    assert "## Sweep" in text
    assert "redemption_window_days=1" in text
    assert "Regulatory levers swept here" in text


def test_charts_are_written_when_asked_for(tmp_path, cache):
    scenario = replace(load_scenario(SCENARIOS / "severe.yaml"), paths=300)
    path = build(scenario, out_dir=tmp_path, charts=True, cache_dir=cache)
    charts = list(tmp_path.glob("*.png"))
    assert charts, "no charts were written"
    text = path.read_text()
    for chart in charts:
        assert chart.name in text


def test_the_cli_runs_a_scenario(tmp_path, capsys):
    code = main(["run", str(SCENARIOS / "base.yaml"), "--out", str(tmp_path),
                 "--paths", "100", "--no-charts"])
    assert code == 0
    assert "Wrote" in capsys.readouterr().out
    assert list(tmp_path.glob("*.md"))


def test_the_cli_prints_a_summary(capsys):
    assert main(["summary", str(SCENARIOS / "base.yaml"), "--paths", "100"]) == 0
    out = capsys.readouterr().out
    assert "breach probability" in out
    assert "expected shortfall" in out


def test_the_cli_sweeps_a_field_on_request(capsys):
    code = main([
        "sweep", str(SCENARIOS / "base.yaml"), "--paths", "100",
        "--field", "redemption_window_days", "--values", "1,3",
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert "redemption_window_days=1" in out
    assert "redemption_window_days=3" in out


def test_the_cli_refuses_a_sweep_with_no_values():
    with pytest.raises(SystemExit, match="needs --values"):
        main(["sweep", str(SCENARIOS / "base.yaml"), "--field", "seed"])


def test_the_cli_refuses_a_scenario_with_no_sweep_block():
    with pytest.raises(SystemExit, match="no sweep block"):
        main(["sweep", str(SCENARIOS / "base.yaml")])


def test_the_cli_reports_a_bad_scenario_file(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("issuer: {circulation: 1}\n")
    assert main(["run", str(bad), "--out", str(tmp_path)]) == 2
    assert "Scenario error" in capsys.readouterr().err


def test_the_cli_reports_a_missing_scenario_file(tmp_path, capsys):
    assert main(["run", str(tmp_path / "nope.yaml"), "--out", str(tmp_path)]) == 2
    assert "no such scenario file" in capsys.readouterr().err


def test_the_cli_refuses_a_path_count_below_one():
    with pytest.raises(SystemExit, match="at least 1"):
        main(["summary", str(SCENARIOS / "base.yaml"), "--paths", "0"])


def test_fetch_data_uses_the_cache_without_the_network(cache, capsys):
    assert main(["fetch-data", "--cache", str(cache)]) == 0
    out = capsys.readouterr().out
    assert "Cached 4 series" in out
    assert data.LICENCE in out
