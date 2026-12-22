"""Scenario loading, and the errors a bad scenario file should produce."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from pegstress.config import ConfigError, load_scenario, parse_scenario

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"

GOOD = {
    "meta": {"name": "test", "basis": "a test", "data_retrieved": None},
    "regulatory": {"min_reserve_ratio": 1.0, "redemption_window_days": 5},
    "issuer": {"circulation": 1_000_000},
    "reserve": [
        {"name": "cash", "class": "cash", "weight": 0.4, "haircut": 0.0,
         "lag_days": 0, "impact_k": 0.0},
        {"name": "sgs", "class": "sgs", "weight": 0.6, "haircut": 0.005,
         "lag_days": 2, "impact_k": 0.03},
    ],
    "redemptions": {
        "model": "hawkes",
        "baseline_intensity": 2.0,
        "excitation": 0.5,
        "decay": 1.0,
        "size": {"dist": "lognormal", "mu": 10.0, "sigma": 1.0},
    },
    "simulation": {"paths": 10, "horizon_days": 30, "step_days": 1, "seed": 1},
}


def tweak(**sections):
    raw = copy.deepcopy(GOOD)
    for key, value in sections.items():
        if isinstance(value, dict) and isinstance(raw.get(key), dict):
            raw[key] = {**raw[key], **value}
        else:
            raw[key] = value
    return raw


def test_the_shipped_scenarios_all_load():
    files = sorted(SCENARIOS.glob("*.yaml"))
    assert files, "no scenario files found"
    for path in files:
        scenario = load_scenario(path)
        scenario.to_core()
        assert scenario.name


def test_the_base_scenario_says_what_it_is_based_on():
    scenario = load_scenario(SCENARIOS / "base.yaml")
    assert "not enacted" in scenario.basis
    assert scenario.min_reserve_ratio == 1.0


def test_every_assumption_is_reported():
    scenario = load_scenario(SCENARIOS / "base.yaml")
    assumptions = scenario.assumptions()
    for key in (
        "regulatory.redemption_window_days",
        "regulatory.min_reserve_ratio",
        "redemptions.branching_ratio",
        "simulation.seed",
        "reserve.cash.haircut",
    ):
        assert key in assumptions
    # Every bucket appears with all of its parameters.
    for bucket in scenario.buckets:
        assert assumptions[f"reserve.{bucket.name}.face_value"] > 0


def test_a_good_scenario_parses():
    scenario = parse_scenario(GOOD)
    assert scenario.arrival_model == "hawkes"
    assert scenario.reserve_total == 1_000_000
    assert len(scenario.buckets) == 2


@pytest.mark.parametrize(
    "raw,fragment",
    [
        (tweak(regulatory={"redemption_window_days": None}), "redemption_window_days"),
        (tweak(regulatory={"min_reserve_ratio": -1}), "min_reserve_ratio"),
        (tweak(issuer={"circulation": 0}), "circulation"),
        (tweak(reserve=[]), "reserve"),
        (tweak(redemptions={"model": "cox"}), "poisson, hawkes or schedule"),
        (tweak(redemptions={"excitation": 1.0, "decay": 1.0}), "branching ratio"),
        (tweak(redemptions={"model": "poisson", "excitation": 0.5}), "poisson"),
        (tweak(simulation={"paths": 0}), "paths"),
        (tweak(simulation={"paths": 2.5}), "paths"),
        (tweak(simulation={"seed": -1}), "seed"),
        (tweak(simulation={"step_days": 100}), "longer than the horizon"),
        (tweak(simulation={"impact": "cubic"}), "sqrt or linear"),
    ],
)
def test_bad_values_are_refused_with_the_field_named(raw, fragment):
    with pytest.raises(ConfigError) as caught:
        parse_scenario(raw)
    assert fragment in str(caught.value)


def test_a_typo_in_a_key_is_an_error_not_a_silent_default():
    raw = tweak()
    raw["simulation"]["pathz"] = 10
    with pytest.raises(ConfigError, match="unknown key pathz"):
        parse_scenario(raw)


def test_bucket_weights_must_sum_to_one():
    raw = tweak()
    raw["reserve"][0]["weight"] = 0.5  # now sums to 1.1
    with pytest.raises(ConfigError, match="sum to 1"):
        parse_scenario(raw)


def test_duplicate_bucket_names_are_refused():
    raw = tweak()
    raw["reserve"][1]["name"] = "cash"
    with pytest.raises(ConfigError, match="duplicate bucket name"):
        parse_scenario(raw)


def test_a_fractional_lag_is_refused():
    raw = tweak()
    raw["reserve"][1]["lag_days"] = 1.5
    with pytest.raises(ConfigError, match="whole number of days"):
        parse_scenario(raw)


def test_an_unimplemented_size_distribution_is_refused():
    raw = tweak()
    raw["redemptions"]["size"] = {"dist": "pareto", "mu": 1.0, "sigma": 1.0}
    with pytest.raises(ConfigError, match="lognormal or empirical"):
        parse_scenario(raw)


def test_an_empirical_size_file_is_read_and_resampled(tmp_path):
    sizes = tmp_path / "sizes.csv"
    sizes.write_text("amount\n1000\n2500\n# a comment\n\n4000\n")
    scenario_file = tmp_path / "s.yaml"
    raw = tweak()
    raw["redemptions"]["size"] = {"dist": "empirical", "file": "sizes.csv"}
    scenario_file.write_text(yaml.safe_dump(raw))

    scenario = load_scenario(scenario_file)
    assert scenario.size_dist == "empirical"
    assert scenario.size_samples == (1000.0, 2500.0, 4000.0)
    assert list(scenario.to_core().size.empirical) == [1000.0, 2500.0, 4000.0]

    assumptions = scenario.assumptions()
    assert assumptions["redemptions.size_file"] == "sizes.csv"
    assert assumptions["redemptions.size_samples"] == 3
    assert assumptions["redemptions.size_mu"] is None


def test_an_empirical_scenario_only_draws_sizes_that_are_in_the_file(tmp_path):
    from pegstress import _core as core

    sizes = tmp_path / "sizes.csv"
    sizes.write_text("1000\n2000\n")
    scenario_file = tmp_path / "s.yaml"
    raw = tweak()
    raw["redemptions"]["size"] = {"dist": "empirical", "file": "sizes.csv"}
    scenario_file.write_text(yaml.safe_dump(raw))

    cfg = load_scenario(scenario_file).to_core()
    drawn = {a.size for a in core.sample_arrivals(cfg, 0)}
    assert drawn
    assert drawn <= {1000.0, 2000.0}


@pytest.mark.parametrize(
    "contents,fragment",
    [
        ("", "holds no sizes"),
        ("1000\nnot a number\n", "is not a number"),
        ("1000\n-5\n", "must be positive"),
    ],
)
def test_a_bad_size_file_is_refused(tmp_path, contents, fragment):
    sizes = tmp_path / "sizes.csv"
    sizes.write_text(contents)
    scenario_file = tmp_path / "s.yaml"
    raw = tweak()
    raw["redemptions"]["size"] = {"dist": "empirical", "file": "sizes.csv"}
    scenario_file.write_text(yaml.safe_dump(raw))
    with pytest.raises(ConfigError, match=fragment):
        load_scenario(scenario_file)


def test_a_missing_size_file_says_so(tmp_path):
    scenario_file = tmp_path / "s.yaml"
    raw = tweak()
    raw["redemptions"]["size"] = {"dist": "empirical", "file": "absent.csv"}
    scenario_file.write_text(yaml.safe_dump(raw))
    with pytest.raises(ConfigError, match="no such file"):
        load_scenario(scenario_file)


def test_a_missing_file_says_so():
    with pytest.raises(ConfigError, match="no such scenario file"):
        load_scenario("scenarios/does_not_exist.yaml")


def test_invalid_yaml_says_so(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("regulatory: [unclosed\n")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_scenario(bad)


def test_a_sweep_block_is_read_and_checked():
    raw = tweak()
    raw["sweep"] = {"redemption_window_days": [1, 2, 3]}
    assert parse_scenario(raw).sweep == {"redemption_window_days": [1, 2, 3]}

    raw["sweep"] = {"circulation": [1, 2]}
    with pytest.raises(ConfigError, match="cannot be swept"):
        parse_scenario(raw)

    raw["sweep"] = {"redemption_window_days": []}
    with pytest.raises(ConfigError, match="non empty list"):
        parse_scenario(raw)


def test_the_reserve_scales_with_the_required_ratio():
    raw = tweak(regulatory={"min_reserve_ratio": 1.05})
    scenario = parse_scenario(raw)
    assert scenario.reserve_total == pytest.approx(1_050_000)
    assert sum(b.notional for b in scenario.to_core().buckets) == pytest.approx(1_050_000)


def test_yaml_round_trips_through_a_file(tmp_path):
    path = tmp_path / "written.yaml"
    path.write_text(yaml.safe_dump(GOOD))
    assert load_scenario(path).name == "test"
