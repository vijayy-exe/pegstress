"""The deterministic schedule arrival mode.

This mode exists to be compared against, not because it is a better model. It is
the shape every stablecoin stress tool found in gate 1b uses: a fixed share of
the run each day, decaying by (1 - front_load). Its whole point is that nothing
about it varies, so the tests here are mostly about it being exactly as rigid as
it claims to be.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest
import yaml

from pegstress import _core as core
from pegstress import frontier as F
from pegstress import reference as ref
from pegstress.config import ConfigError, load_scenario, parse_scenario
from pegstress.scenarios import run_scenario


@pytest.fixture(scope="module")
def scheduled():
    base = load_scenario("scenarios/severe.yaml")
    return F.with_demand_fraction(
        replace(base, arrival_model="schedule", excitation=0.0, front_load=0.35, paths=40),
        F.expected_demand_fraction(base),
    )


def test_every_path_is_identical(scheduled):
    """The defining property. A deterministic schedule cannot produce a
    distribution, which is the reason it cannot produce a probability either."""
    arrays = run_scenario(scheduled)
    for key in ("total_demand", "peak_unmet", "breached", "liquidation_cost"):
        column = np.asarray(arrays[key])
        assert np.all(column == column[0]), key


def test_one_arrival_a_day_over_the_horizon(scheduled):
    arrivals = core.sample_arrivals(scheduled.to_core(), 0)
    assert len(arrivals) == int(scheduled.horizon_days)
    times = [a.time for a in arrivals]
    assert times == sorted(times)
    for index, time in enumerate(times):
        assert time == pytest.approx(index + 0.5)


def test_the_shares_follow_the_decay_and_sum_to_the_total(scheduled):
    arrivals = core.sample_arrivals(scheduled.to_core(), 0)
    sizes = [a.size for a in arrivals]
    decay = 1.0 - scheduled.front_load
    for index, size in enumerate(sizes[1:], start=1):
        assert size == pytest.approx(sizes[index - 1] * decay, rel=1e-9)
    expected = (
        scheduled.baseline_intensity
        * scheduled.horizon_days
        * math.exp(scheduled.size_mu + 0.5 * scheduled.size_sigma**2)
    )
    assert sum(sizes) == pytest.approx(expected, rel=1e-9)


def test_the_total_matches_the_poisson_expectation_it_was_built_from(scheduled):
    """The matching that makes the comparison fair. A schedule and a Poisson
    process with the same baseline deliver the same expected total, so a
    difference between them is the shape and not the size."""
    arrays = run_scenario(scheduled)
    delivered = float(arrays["total_demand"][0]) / scheduled.circulation
    assert delivered == pytest.approx(F.expected_demand_fraction(scheduled), rel=1e-6)


def test_a_flat_front_load_spreads_the_run_evenly(scheduled):
    flat = replace(scheduled, front_load=0.0)
    sizes = [a.size for a in core.sample_arrivals(flat.to_core(), 0)]
    assert all(size == pytest.approx(sizes[0], rel=1e-9) for size in sizes)


def test_no_draw_is_taken_from_the_generator(scheduled):
    """Changing the seed must change nothing, because nothing is random."""
    first = core.run_paths_arrays(scheduled.to_core())
    second = core.run_paths_arrays(replace(scheduled, seed=scheduled.seed + 991).to_core())
    assert np.array_equal(first["total_demand"], second["total_demand"])
    assert np.array_equal(first["breached"], second["breached"])


def test_feedback_still_applies_to_a_schedule(scheduled):
    """The timing is fixed but the amounts are not: a multiplier above one must
    still scale what arrives, otherwise feedback would be silently ignored in
    this mode."""
    cfg = scheduled.to_core()
    cfg.feedback = core.FeedbackParams(coverage_sensitivity=0.0)
    off = core.run_paths_arrays(cfg)
    cfg2 = scheduled.to_core()
    cfg2.feedback = core.FeedbackParams(coverage_sensitivity=0.9)
    on = core.run_paths_arrays(cfg2)
    assert float(on["total_demand"][0]) >= float(off["total_demand"][0])


def test_the_numpy_reference_reproduces_the_schedule_exactly(scheduled):
    """Unlike the stochastic modes, this one has no randomness at all, so the
    reference must match it to floating point rather than within Monte Carlo
    error."""
    cfg = scheduled.to_core()
    core_arrays = core.run_paths_arrays(cfg)
    ref_arrays = ref.run_paths_arrays(ref.from_core(cfg, paths=2))
    assert float(ref_arrays["total_demand"][0]) == pytest.approx(
        float(core_arrays["total_demand"][0]), rel=1e-9
    )
    assert float(ref_arrays["peak_unmet"][0]) == pytest.approx(
        float(core_arrays["peak_unmet"][0]), rel=1e-6
    )


# --- validation -------------------------------------------------------------


def _minimal(redemptions: str) -> dict:
    return yaml.safe_load(
        f"""
regulatory: {{min_reserve_ratio: 1.0, redemption_window_days: 5}}
issuer: {{circulation: 1000000}}
reserve:
  - {{name: cash, class: cash, weight: 1.0, haircut: 0.0, lag_days: 0, impact_k: 0.0}}
redemptions:
{redemptions}
simulation: {{paths: 4, horizon_days: 10, seed: 1}}
"""
    )


def test_a_schedule_scenario_loads_with_its_front_load():
    raw = _minimal(
        "  model: schedule\n  baseline_intensity: 1.0\n  front_load: 0.5\n"
        "  size: {dist: lognormal, mu: 10.0, sigma: 1.0}\n"
    )
    scenario = parse_scenario(raw)
    assert scenario.arrival_model == "schedule"
    assert scenario.front_load == 0.5
    assert scenario.assumptions()["redemptions.front_load"] == 0.5


def test_front_load_is_refused_on_a_stochastic_model():
    raw = _minimal(
        "  model: poisson\n  baseline_intensity: 1.0\n  front_load: 0.5\n"
        "  size: {dist: lognormal, mu: 10.0, sigma: 1.0}\n"
    )
    with pytest.raises(ConfigError, match="only applies to the schedule model"):
        parse_scenario(raw)


def test_excitation_is_refused_on_a_schedule():
    raw = _minimal(
        "  model: schedule\n  baseline_intensity: 1.0\n  excitation: 0.3\n"
        "  size: {dist: lognormal, mu: 10.0, sigma: 1.0}\n"
    )
    with pytest.raises(ConfigError, match="must be zero or absent"):
        parse_scenario(raw)


def test_a_front_load_above_the_cap_is_refused():
    raw = _minimal(
        "  model: schedule\n  baseline_intensity: 1.0\n  front_load: 1.5\n"
        "  size: {dist: lognormal, mu: 10.0, sigma: 1.0}\n"
    )
    with pytest.raises(ConfigError):
        parse_scenario(raw)


def test_the_core_refuses_a_front_load_out_of_range():
    scenario = load_scenario("scenarios/base.yaml")
    cfg = scenario.to_core()
    cfg.arrivals = core.ArrivalParams(
        baseline_intensity=scenario.baseline_intensity,
        excitation=scenario.excitation,
        decay=scenario.decay,
        front_load=1.2,
    )
    with pytest.raises(ValueError, match="front_load"):
        core.validate(cfg)


# --- replaying an observed run ---------------------------------------------


@pytest.fixture(scope="module")
def observed():
    return load_scenario("scenarios/usdc_mar2023.yaml")


def test_an_observed_run_is_replayed_amount_for_amount(observed):
    """The point of `schedule_file`. A real run need not decay, and the USDC
    outflow of March 2023 peaked on its second day, which a front loaded decay
    cannot produce."""
    arrivals = core.sample_arrivals(observed.to_core(), 0)
    assert len(arrivals) == len(observed.schedule_amounts)
    for arrival, expected in zip(arrivals, observed.schedule_amounts):
        assert arrival.size == pytest.approx(expected, rel=1e-9)


def test_the_replayed_shape_is_not_monotone(observed):
    """If this ever becomes monotone the data has changed, and the reason the
    file exists has gone with it."""
    sizes = [a.size for a in core.sample_arrivals(observed.to_core(), 0)]
    assert sizes[1] > sizes[0]


def test_amounts_take_precedence_over_a_front_load(observed):
    with_decay = replace(observed, front_load=0.9)
    plain = [a.size for a in core.sample_arrivals(observed.to_core(), 0)]
    forced = [a.size for a in core.sample_arrivals(with_decay.to_core(), 0)]
    assert plain == pytest.approx(forced)


def test_days_past_the_list_redeem_nothing(observed):
    longer = replace(observed, horizon_days=observed.horizon_days + 4)
    arrivals = core.sample_arrivals(longer.to_core(), 0)
    assert len(arrivals) == len(observed.schedule_amounts)


def test_the_whole_observed_run_is_admitted(observed):
    arrays = run_scenario(observed)
    assert float(arrays["total_demand"][0]) == pytest.approx(
        sum(observed.schedule_amounts), rel=1e-9
    )


def test_the_reference_reproduces_a_replayed_run(observed):
    cfg = observed.to_core()
    core_arrays = core.run_paths_arrays(cfg)
    ref_arrays = ref.run_paths_arrays(ref.from_core(cfg, paths=2))
    assert float(ref_arrays["total_demand"][0]) == pytest.approx(
        float(core_arrays["total_demand"][0]), rel=1e-9
    )
    assert float(ref_arrays["total_paid"][0]) == pytest.approx(
        float(core_arrays["total_paid"][0]), rel=1e-6
    )


def test_a_schedule_file_is_refused_on_a_stochastic_model(tmp_path):
    amounts = tmp_path / "amounts.txt"
    amounts.write_text("# amount\n100\n200\n")
    raw = _minimal(
        f"  model: poisson\n  baseline_intensity: 1.0\n"
        f"  schedule_file: {amounts}\n"
        "  size: {dist: lognormal, mu: 10.0, sigma: 1.0}\n"
    )
    with pytest.raises(ConfigError, match="only applies to the schedule model"):
        parse_scenario(raw)
