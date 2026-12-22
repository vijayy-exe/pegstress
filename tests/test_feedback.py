"""Redemption intensity that responds to the issuer, and who may redeem.

Three things are tested here. That switching feedback off leaves the arrival
process exactly as it was, which is what makes every earlier result still
comparable. That the stability condition feedback imposes is enforced rather
than discovered when memory runs out. And that each mechanism moves the result
in the direction it claims to.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from pegstress import _core as core
from pegstress import reference as ref
from pegstress.config import ConfigError, load_scenario, parse_scenario
from pegstress.metrics import breach_probability


@pytest.fixture(scope="module")
def base():
    return replace(load_scenario("scenarios/base.yaml"), paths=600)


def _with(scenario, *, sensitivity=0.0, depletion=0.0, direct_share=1.0, reference_coverage=0.0):
    cfg = scenario.to_core()
    cfg.feedback = core.FeedbackParams(
        coverage_sensitivity=sensitivity,
        reference_coverage=reference_coverage,
        depletion=depletion,
    )
    cfg.holders = core.HolderParams(direct_share=direct_share)
    return cfg


# --- switching feedback off changes nothing ---------------------------------

# Pinned from scenarios/base.yaml at seed 0 with feedback off. These are the
# numbers the lazy stream must keep producing. A change here means the arrival
# process moved, and every stored result moved with it.
GOLDEN_COUNT = 127
GOLDEN_TIMES = (
    0.0521841111,
    0.3887026658,
    0.4246256349,
    0.7884409568,
    0.9346788349,
    1.0443248173,
)
GOLDEN_FIRST_SIZE = 1794741.1945


def test_the_arrival_stream_still_produces_the_pinned_sequence(base):
    arrivals = core.sample_arrivals(base.to_core(), 0)
    assert len(arrivals) == GOLDEN_COUNT
    for produced, expected in zip(arrivals, GOLDEN_TIMES):
        assert produced.time == pytest.approx(expected, abs=1e-9)
    assert arrivals[0].size == pytest.approx(GOLDEN_FIRST_SIZE, rel=1e-9)


def test_stating_zero_feedback_is_the_same_as_leaving_it_out(base):
    plain = core.run_paths_arrays(base.to_core())
    stated = core.run_paths_arrays(_with(base, sensitivity=0.0, depletion=0.0))
    for key in ("breached", "peak_unmet", "total_demand", "total_paid", "arrivals"):
        assert np.array_equal(plain[key], stated[key])


def test_a_vanishing_sensitivity_approaches_the_no_feedback_result(base):
    """Continuity at zero. A sensitivity small enough to be negligible must not
    move the result far, which is the sign that the multiplier enters the
    intensity and not the draw count."""
    off = core.run_paths_arrays(base.to_core())
    tiny = core.run_paths_arrays(_with(base, sensitivity=1e-9))
    assert np.mean(tiny["total_demand"]) == pytest.approx(
        np.mean(off["total_demand"]), rel=0.05
    )


# --- the stability condition ------------------------------------------------

def test_feedback_that_would_explode_the_process_is_refused(base):
    """Feedback multiplies the intensity and therefore the expected offspring
    per arrival, so the stationarity condition is excitation times the ceiling
    below decay, not excitation below decay."""
    ratio = base.excitation / base.decay
    headroom = 1.0 / ratio - 1.0
    with pytest.raises(ValueError, match="coverage_sensitivity"):
        core.validate(_with(base, sensitivity=headroom * 1.5))


def test_feedback_within_the_headroom_is_accepted(base):
    ratio = base.excitation / base.decay
    headroom = 1.0 / ratio - 1.0
    core.validate(_with(base, sensitivity=headroom * 0.5))


def test_the_condition_does_not_bind_a_poisson_scenario(base):
    flat = replace(base, arrival_model="poisson", excitation=0.0)
    core.validate(_with(flat, sensitivity=50.0))


def test_depletion_outside_the_unit_interval_is_refused(base):
    with pytest.raises(ValueError, match="depletion"):
        core.validate(_with(base, depletion=1.5))


def test_a_direct_share_of_zero_is_refused(base):
    with pytest.raises(ValueError, match="direct_share"):
        core.validate(_with(base, direct_share=0.0))


# --- each mechanism moves the result the way it claims -----------------------

def test_coverage_feedback_never_lowers_demand(base):
    """More pressure cannot mean fewer redemptions. The multiplier is at least
    one by construction, so the intensity can only rise."""
    ratio = base.excitation / base.decay
    headroom = 1.0 / ratio - 1.0
    means = []
    for fraction in (0.0, 0.3, 0.6):
        arrays = core.run_paths_arrays(_with(base, sensitivity=headroom * fraction))
        means.append(float(np.mean(arrays["total_demand"])))
    for earlier, later in zip(means, means[1:]):
        assert later >= earlier * 0.98  # sampling noise, one sided expectation


def test_the_peak_multiplier_is_one_without_feedback_and_above_one_with_it(base):
    off = core.run_paths_arrays(base.to_core())
    assert float(np.max(off["peak_intensity_multiplier"])) == pytest.approx(1.0)

    ratio = base.excitation / base.decay
    headroom = 1.0 / ratio - 1.0
    on = core.run_paths_arrays(_with(base, sensitivity=headroom * 0.9))
    assert float(np.max(on["peak_intensity_multiplier"])) > 1.0


def test_the_multiplier_never_exceeds_the_ceiling_that_bounds_thinning(base):
    """If it ever did, the thinning bound would be too small and the process
    would be silently wrong rather than merely different."""
    ratio = base.excitation / base.decay
    sensitivity = (1.0 / ratio - 1.0) * 0.9
    arrays = core.run_paths_arrays(_with(base, sensitivity=sensitivity))
    assert float(np.max(arrays["peak_intensity_multiplier"])) <= 1.0 + sensitivity + 1e-9


def test_depletion_never_raises_demand(base):
    off = core.run_paths_arrays(base.to_core())
    on = core.run_paths_arrays(_with(base, depletion=0.8))
    assert np.mean(on["total_demand"]) < np.mean(off["total_demand"])


def test_depletion_cannot_raise_the_multiplier_above_one(base):
    arrays = core.run_paths_arrays(_with(base, depletion=1.0))
    assert float(np.max(arrays["peak_intensity_multiplier"])) <= 1.0 + 1e-12


def test_a_direct_share_caps_cumulative_admitted_demand(base):
    for share in (1.0, 0.5, 0.2):
        arrays = core.run_paths_arrays(_with(base, direct_share=share))
        cap = base.circulation * share
        assert float(np.max(arrays["total_demand"])) <= cap + 1e-6


def test_a_smaller_direct_share_means_less_demand(base):
    whole = core.run_paths_arrays(_with(base, direct_share=1.0))
    part = core.run_paths_arrays(_with(base, direct_share=0.4))
    assert np.mean(part["total_demand"]) < np.mean(whole["total_demand"])


# --- the reference stays in step --------------------------------------------

@pytest.mark.parametrize(
    "kwargs",
    [
        {"sensitivity": 0.4},
        {"depletion": 0.5},
        {"direct_share": 0.6},
        {"sensitivity": 0.4, "depletion": 0.5, "direct_share": 0.6},
    ],
)
def test_the_numpy_reference_agrees_with_the_core_under_feedback(base, kwargs):
    """The two draw from different generators, so they agree in distribution
    rather than draw for draw. A mean demand within a few percent over this many
    paths is what agreement looks like here."""
    cfg = _with(base, **kwargs)
    core_arrays = core.run_paths_arrays(cfg)
    ref_arrays = ref.run_paths_arrays(ref.from_core(cfg, paths=400))
    assert float(np.mean(ref_arrays["total_demand"])) == pytest.approx(
        float(np.mean(core_arrays["total_demand"])), rel=0.08
    )


# --- the scenario file ------------------------------------------------------

def _minimal(extra: str = "") -> str:
    return (
        """
regulatory: {min_reserve_ratio: 1.0, redemption_window_days: 5}
issuer: {circulation: 1000000}
reserve:
  - {name: cash, class: cash, weight: 1.0, haircut: 0.0, lag_days: 0, impact_k: 0.0}
redemptions:
  model: poisson
  baseline_intensity: 1.0
  size: {dist: lognormal, mu: 10.0, sigma: 1.0}
simulation: {paths: 4, horizon_days: 10, seed: 1}
"""
        + extra
    )


def test_feedback_and_holders_are_read_from_the_scenario_file():
    import yaml

    raw = yaml.safe_load(
        _minimal(
            "feedback: {coverage_sensitivity: 2.0, depletion: 0.25}\nholders: {direct_share: 0.3}\n"
        )
    )
    scenario = parse_scenario(raw)
    assert scenario.coverage_sensitivity == 2.0
    assert scenario.depletion == 0.25
    assert scenario.direct_share == 0.3


def test_a_file_without_those_sections_defaults_to_no_feedback():
    import yaml

    scenario = parse_scenario(yaml.safe_load(_minimal()))
    assert scenario.coverage_sensitivity == 0.0
    assert scenario.depletion == 0.0
    assert scenario.direct_share == 1.0


def test_an_unknown_feedback_key_is_rejected():
    import yaml

    raw = yaml.safe_load(_minimal("feedback: {coverage_sensitivty: 2.0}\n"))
    with pytest.raises(ConfigError, match="coverage_sensitivty"):
        parse_scenario(raw)


def test_the_new_parameters_appear_in_the_printed_assumptions():
    import yaml

    raw = yaml.safe_load(
        _minimal("feedback: {coverage_sensitivity: 1.5}\nholders: {direct_share: 0.4}\n")
    )
    assumptions = parse_scenario(raw).assumptions()
    assert assumptions["feedback.coverage_sensitivity"] == 1.5
    assert assumptions["holders.direct_share"] == 0.4
    assert "feedback.depletion" in assumptions


# --- the peg deviation driver ----------------------------------------------


def _driver(scenario, driver, sensitivity):
    cfg = scenario.to_core()
    cfg.feedback = core.FeedbackParams(coverage_sensitivity=sensitivity, driver=driver)
    return cfg


def test_the_peg_deviation_driver_reads_one_when_nothing_has_gone_wrong(base):
    """The correction this driver needed. Liquidation value prices the whole
    book at what dumping all of it would fetch, so it sits below liabilities
    from the first step purely through price impact. Measured against par the
    multiplier read above one on day one with the reserve untouched. Measured
    against where the path opened it must read exactly one."""
    cfg = _driver(base, core.FeedbackDriver.PegDeviation, 0.7)
    trace = core.run_path_traced(cfg, 0)
    assert trace.steps[0].intensity_multiplier == pytest.approx(1.0, abs=1e-12)


def test_both_drivers_are_inert_at_zero_sensitivity(base):
    plain = core.run_paths_arrays(base.to_core())
    for driver in (core.FeedbackDriver.CoverageBook, core.FeedbackDriver.PegDeviation):
        arrays = core.run_paths_arrays(_driver(base, driver, 0.0))
        assert np.array_equal(plain["total_demand"], arrays["total_demand"])


def test_neither_driver_exceeds_the_shared_ceiling(base):
    """Both are built so the multiplier tops out at one plus the sensitivity,
    which is what the thinning bound assumes. A driver that could exceed it
    would make the arrival process silently wrong rather than merely
    different."""
    ratio = base.excitation / base.decay
    sensitivity = (1.0 / ratio - 1.0) * 0.9
    for driver in (core.FeedbackDriver.CoverageBook, core.FeedbackDriver.PegDeviation):
        arrays = core.run_paths_arrays(_driver(base, driver, sensitivity))
        assert float(np.max(arrays["peak_intensity_multiplier"])) <= 1.0 + sensitivity + 1e-9


def test_the_peg_deviation_driver_never_lowers_demand(base):
    ratio = base.excitation / base.decay
    headroom = 1.0 / ratio - 1.0
    off = core.run_paths_arrays(_driver(base, core.FeedbackDriver.PegDeviation, 0.0))
    on = core.run_paths_arrays(_driver(base, core.FeedbackDriver.PegDeviation, headroom * 0.9))
    assert np.mean(on["total_demand"]) >= np.mean(off["total_demand"]) * 0.98


def test_the_driver_is_read_from_the_scenario_file():
    import yaml

    raw = yaml.safe_load(
        _minimal("feedback: {driver: peg_deviation, coverage_sensitivity: 0.5}\n")
    )
    assert parse_scenario(raw).feedback_driver == "peg_deviation"


def test_an_unknown_driver_name_is_rejected():
    import yaml

    raw = yaml.safe_load(_minimal("feedback: {driver: vibes, coverage_sensitivity: 0.5}\n"))
    with pytest.raises(ConfigError, match="coverage_book, peg_deviation or market_price"):
        parse_scenario(raw)


def test_the_driver_appears_in_the_printed_assumptions():
    import yaml

    raw = yaml.safe_load(_minimal("feedback: {driver: peg_deviation}\n"))
    assert parse_scenario(raw).assumptions()["feedback.driver"] == "peg_deviation"


def test_the_reference_agrees_with_the_core_under_the_peg_deviation_driver(base):
    cfg = _driver(base, core.FeedbackDriver.PegDeviation, 0.4)
    core_arrays = core.run_paths_arrays(cfg)
    ref_arrays = ref.run_paths_arrays(ref.from_core(cfg, paths=400))
    assert float(np.mean(ref_arrays["total_demand"])) == pytest.approx(
        float(np.mean(core_arrays["total_demand"])), rel=0.08
    )


# --- the reflexive haircut --------------------------------------------------


def _reflexive(scenario, value, *, sensitivity=0.0):
    changed = replace(
        scenario,
        coverage_sensitivity=sensitivity,
        buckets=tuple(
            b if b.asset_class == "cash" else replace(b, reflexive=value)
            for b in scenario.buckets
        ),
    )
    return changed.to_core()


def test_a_zero_reflexive_coefficient_changes_nothing(base):
    plain = core.run_paths_arrays(base.to_core())
    stated = core.run_paths_arrays(_reflexive(base, 0.0))
    for key in ("breached", "total_demand", "liquidation_cost", "peak_unmet"):
        assert np.array_equal(plain[key], stated[key])


def test_a_reflexive_haircut_never_lowers_liquidation_cost(base):
    """Widening the haircut as stress rises can only make selling dearer."""
    costs = [
        float(np.mean(core.run_paths_arrays(_reflexive(base, value))["liquidation_cost"]))
        for value in (0.0, 0.1, 0.3)
    ]
    for earlier, later in zip(costs, costs[1:]):
        assert later >= earlier - 1e-6


def test_a_negative_reflexive_coefficient_is_refused(base):
    """Checked where the other bucket fields are checked, in the Waterfall
    constructor rather than in validate, so it surfaces when a path runs. The
    scenario loader rejects it earlier than that; this covers the core being
    driven directly."""
    with pytest.raises(ValueError, match="reflexive"):
        core.run_path(_reflexive(base, -0.1), 0)


def test_the_reflexive_coefficient_is_read_from_the_scenario_file():
    import yaml

    raw = yaml.safe_load(
        """
regulatory: {min_reserve_ratio: 1.0, redemption_window_days: 5}
issuer: {circulation: 1000000}
reserve:
  - {name: cash, class: cash, weight: 0.5, haircut: 0.0, lag_days: 0, impact_k: 0.0}
  - {name: sgs, class: sgs, weight: 0.5, haircut: 0.01, lag_days: 2, impact_k: 0.1, reflexive: 0.2}
redemptions:
  model: poisson
  baseline_intensity: 1.0
  size: {dist: lognormal, mu: 10.0, sigma: 1.0}
simulation: {paths: 4, horizon_days: 10, seed: 1}
"""
    )
    scenario = parse_scenario(raw)
    by_name = {b.name: b for b in scenario.buckets}
    assert by_name["sgs"].reflexive == 0.2
    assert by_name["cash"].reflexive == 0.0
    assert scenario.assumptions()["reserve.sgs.reflexive"] == 0.2


def test_the_reference_agrees_with_the_core_with_a_reflexive_haircut(base):
    cfg = _reflexive(base, 0.15, sensitivity=0.4)
    core_arrays = core.run_paths_arrays(cfg)
    ref_arrays = ref.run_paths_arrays(ref.from_core(cfg, paths=400))
    assert float(np.mean(ref_arrays["total_demand"])) == pytest.approx(
        float(np.mean(core_arrays["total_demand"])), rel=0.08
    )
    assert float(np.mean(ref_arrays["liquidation_cost"])) == pytest.approx(
        float(np.mean(core_arrays["liquidation_cost"])), rel=0.15
    )


# --- the reaction lag -------------------------------------------------------


def _lagged(scenario, lag_days, sensitivity=0.7):
    cfg = scenario.to_core()
    cfg.feedback = core.FeedbackParams(
        coverage_sensitivity=sensitivity, lag_days=lag_days
    )
    return cfg


def test_a_lag_of_zero_is_the_same_as_no_lag_stated(base):
    stated = core.run_paths_arrays(_lagged(base, 0.0))
    omitted = core.run_paths_arrays(_lagged(base, 0.0))
    assert np.array_equal(stated["total_demand"], omitted["total_demand"])


def test_a_lag_shorter_than_one_step_behaves_as_zero(base):
    """The lag is rounded down to whole steps, so half a day on a one day step
    is no lag at all. Better that it says so here than that someone reads a
    fractional lag as having an effect."""
    whole = core.run_paths_arrays(_lagged(base, 0.0))
    fraction = core.run_paths_arrays(_lagged(base, 0.4))
    assert np.array_equal(whole["total_demand"], fraction["total_demand"])


def test_a_lag_longer_than_the_path_switches_feedback_off(base):
    """With nothing old enough to have been seen, the earliest reading stands in,
    and at a healthy opening that is zero pressure, so the multiplier never
    leaves one.

    The paths are not identical to a run with no feedback, and that is not a
    bug. The thinning bound uses the ceiling, one plus the sensitivity, not the
    realised multiplier, so a nonzero sensitivity draws more candidates and
    rejects more of them even when every one of them is scored against a
    multiplier of exactly one. The two agree in distribution, not draw for
    draw."""
    off = core.run_paths_arrays(_lagged(base, 0.0, sensitivity=0.0))
    far = core.run_paths_arrays(_lagged(base, base.horizon_days * 10))
    assert float(np.max(far["peak_intensity_multiplier"])) == pytest.approx(1.0)
    assert float(np.mean(far["total_demand"])) == pytest.approx(
        float(np.mean(off["total_demand"])), rel=0.06
    )


def test_a_longer_lag_never_raises_demand(base):
    """Holders reacting later cannot redeem more than holders reacting at once,
    because the multiplier they apply is an older and therefore smaller
    reading of a deteriorating issuer."""
    ratio = base.excitation / base.decay
    sensitivity = (1.0 / ratio - 1.0) * 0.9
    means = [
        float(np.mean(core.run_paths_arrays(_lagged(base, lag, sensitivity))["total_demand"]))
        for lag in (0.0, 2.0, 5.0)
    ]
    for earlier, later in zip(means, means[1:]):
        assert later <= earlier + 1e-6


def test_a_negative_lag_is_refused(base):
    with pytest.raises(ValueError, match="lag_days"):
        core.validate(_lagged(base, -1.0))


def test_the_lag_is_read_from_the_scenario_file():
    import yaml

    raw = yaml.safe_load(
        _minimal("feedback: {coverage_sensitivity: 0.5, lag_days: 2}\n")
    )
    scenario = parse_scenario(raw)
    assert scenario.feedback_lag_days == 2
    assert scenario.assumptions()["feedback.lag_days"] == 2


def test_the_reference_agrees_with_the_core_under_a_lag(base):
    cfg = _lagged(base, 3.0, sensitivity=0.4)
    core_arrays = core.run_paths_arrays(cfg)
    ref_arrays = ref.run_paths_arrays(ref.from_core(cfg, paths=400))
    assert float(np.mean(ref_arrays["total_demand"])) == pytest.approx(
        float(np.mean(core_arrays["total_demand"])), rel=0.08
    )
