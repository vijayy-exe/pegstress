"""The secondary market price.

Most holders cannot redeem with the issuer, so what they can get is a price, not
par. The tests here are about that price meaning something: at par when nothing
is wrong, bounded, and reproducing the one real depeg the project can check
itself against.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
import yaml

from pegstress import _core as core
from pegstress import reference as ref
from pegstress.config import ConfigError, load_scenario, parse_scenario
from pegstress.scenarios import run_scenario


@pytest.fixture(scope="module")
def base():
    return replace(load_scenario("scenarios/base.yaml"), paths=400)


@pytest.fixture(scope="module")
def usdc():
    return load_scenario("scenarios/usdc_mar2023.yaml")


def _market(scenario, **kwargs):
    return replace(scenario, **kwargs).to_core()


# --- the price is inert until asked for -------------------------------------


@pytest.fixture(scope="module")
def all_cash(base):
    """A reserve that never has to sell anything at a loss, so nothing can
    legitimately push the price off par."""
    return replace(
        base,
        buckets=(
            replace(base.buckets[0], asset_class="cash", weight=1.0, haircut=0.0,
                    lag_days=0, impact_k=0.0),
        ),
    )


def test_the_price_sits_exactly_at_par_when_nothing_is_sold_at_a_loss(all_cash):
    arrays = core.run_paths_arrays(all_cash.to_core())
    assert float(np.min(arrays["min_market_price"])) == pytest.approx(1.0, abs=1e-12)
    assert float(np.max(arrays["days_below_peg"])) == 0.0


def test_realised_liquidation_cost_moves_the_price_off_par(base):
    """Not a defect. Once assets have actually been sold at a haircut the
    reserve really is worth less than it owes, and the price should say so. What
    must not happen is the price falling before anything has been sold, which is
    what valuing the whole book at forced sale prices used to do."""
    arrays = core.run_paths_arrays(base.to_core())
    lowest = float(np.min(arrays["min_market_price"]))
    assert lowest < 1.0
    assert lowest > 0.99  # the base scenario is mild; this is cost, not distress

    traced = core.run_path_traced(base.to_core(), 0)
    assert traced.steps[0].market_price == pytest.approx(1.0, abs=1e-12)


def test_market_parameters_do_not_change_any_payment(base):
    """The price is an observation, not a mechanism, unless it is wired to
    feedback. Turning it on must not move a single payment."""
    plain = core.run_paths_arrays(base.to_core())
    priced = core.run_paths_arrays(
        _market(base, market_required_return_pa=0.5, market_fear_premium=0.1)
    )
    for key in ("breached", "total_demand", "total_paid", "peak_unmet"):
        assert np.array_equal(plain[key], priced[key]), key


# --- bounds -----------------------------------------------------------------


def test_the_price_never_exceeds_par_or_falls_below_zero(usdc):
    arrays = core.run_paths_arrays(
        _market(usdc, market_writedown=1.0, market_required_return_pa=5.0,
                market_fear_premium=0.9)
    )
    price = float(arrays["min_market_price"][0])
    assert 0.0 <= price <= 1.0


def test_a_larger_writedown_never_raises_the_price(usdc):
    prices = [
        float(core.run_paths_arrays(_market(usdc, market_writedown=w))["min_market_price"][0])
        for w in (0.0, 0.25, 0.5, 1.0)
    ]
    for earlier, later in zip(prices, prices[1:]):
        assert later <= earlier + 1e-12


def test_a_higher_required_return_never_raises_the_price(usdc):
    prices = [
        float(
            core.run_paths_arrays(
                _market(usdc, market_writedown=1.0, market_required_return_pa=r)
            )["min_market_price"][0]
        )
        for r in (0.0, 0.2, 1.0)
    ]
    for earlier, later in zip(prices, prices[1:]):
        assert later <= earlier + 1e-12


def test_only_assets_flagged_at_risk_are_written_down(usdc):
    """A writedown with nothing flagged must change nothing, otherwise the flag
    is not doing the work it claims to."""
    unflagged = replace(usdc, buckets=tuple(replace(b, at_risk=False) for b in usdc.buckets))
    without = core.run_paths_arrays(unflagged.to_core())
    with_writedown = core.run_paths_arrays(_market(unflagged, market_writedown=1.0))
    assert float(with_writedown["min_market_price"][0]) == pytest.approx(
        float(without["min_market_price"][0]), abs=1e-12
    )


def test_a_fear_premium_does_not_discount_an_untroubled_issuer(all_cash):
    """Otherwise a calm issuer would trade below par for no reason. An all cash
    reserve that pays everything on arrival is never in distress, so the premium
    must never bite. The calendar is off because a weekend leaves requests
    waiting, which the premium does read as distress; docs/model.md lists that."""
    arrays = core.run_paths_arrays(
        _market(replace(all_cash, business_days=False), market_fear_premium=0.05))
    assert float(np.min(arrays["min_market_price"])) == pytest.approx(1.0, abs=1e-12)


# --- the episode ------------------------------------------------------------


def test_the_usdc_replay_reproduces_the_observed_depeg(usdc):
    """The decomposition in docs/findings.md, as a test. Writing the Silicon
    Valley Bank deposit off entirely accounts for about nine of the twelve
    points of the observed depeg before any sentiment is added."""
    arithmetic = core.run_paths_arrays(_market(usdc, market_writedown=1.0))
    assert float(arithmetic["min_market_price"][0]) == pytest.approx(0.908, abs=0.005)

    full = core.run_paths_arrays(
        _market(usdc, market_writedown=1.0, market_required_return_pa=0.20,
                market_fear_premium=0.03)
    )
    assert float(full["min_market_price"][0]) == pytest.approx(0.875, abs=0.005)


def test_the_replay_records_time_spent_below_the_peg(usdc):
    arrays = core.run_paths_arrays(_market(usdc, market_writedown=1.0))
    assert float(arrays["days_below_peg"][0]) > 0.0


# --- as a feedback driver ---------------------------------------------------


def test_the_market_price_driver_is_inert_at_zero_sensitivity(base):
    plain = core.run_paths_arrays(base.to_core())
    cfg = base.to_core()
    cfg.feedback = core.FeedbackParams(
        coverage_sensitivity=0.0, driver=core.FeedbackDriver.MarketPrice
    )
    assert np.array_equal(plain["total_demand"], core.run_paths_arrays(cfg)["total_demand"])


def test_the_market_price_driver_never_exceeds_the_ceiling(base):
    ratio = base.excitation / base.decay
    sensitivity = (1.0 / ratio - 1.0) * 0.9
    cfg = _market(base, market_writedown=1.0, market_fear_premium=0.05)
    cfg.feedback = core.FeedbackParams(
        coverage_sensitivity=sensitivity, driver=core.FeedbackDriver.MarketPrice
    )
    arrays = core.run_paths_arrays(cfg)
    assert float(np.max(arrays["peak_intensity_multiplier"])) <= 1.0 + sensitivity + 1e-9


def test_a_falling_price_draws_more_redemptions(usdc):
    """The point of wiring the price to feedback: holders act on the quote they
    can see, not on a balance sheet they cannot."""
    quiet = _market(usdc, market_writedown=1.0)
    quiet.feedback = core.FeedbackParams(
        coverage_sensitivity=0.0, driver=core.FeedbackDriver.MarketPrice
    )
    loud = _market(usdc, market_writedown=1.0)
    loud.feedback = core.FeedbackParams(
        coverage_sensitivity=0.5, driver=core.FeedbackDriver.MarketPrice
    )
    assert float(core.run_paths_arrays(loud)["total_demand"][0]) > float(
        core.run_paths_arrays(quiet)["total_demand"][0]
    )


# --- the reference and the schema -------------------------------------------


def test_the_reference_reproduces_the_priced_replay(usdc):
    cfg = _market(usdc, market_writedown=1.0, market_required_return_pa=0.20,
                  market_fear_premium=0.03)
    core_arrays = core.run_paths_arrays(cfg)
    ref_arrays = ref.run_paths_arrays(ref.from_core(cfg, paths=2))
    assert float(ref_arrays["min_market_price"][0]) == pytest.approx(
        float(core_arrays["min_market_price"][0]), rel=1e-9
    )
    assert float(ref_arrays["days_below_peg"][0]) == pytest.approx(
        float(core_arrays["days_below_peg"][0])
    )


def _minimal(extra: str) -> dict:
    return yaml.safe_load(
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


def test_the_market_block_is_read_from_the_scenario_file():
    raw = _minimal(
        "market: {required_return_pa: 0.25, writedown: 0.4, fear_premium: 0.02, "
        "depeg_threshold: 0.995}\n"
    )
    scenario = parse_scenario(raw)
    assert scenario.market_required_return_pa == 0.25
    assert scenario.market_writedown == 0.4
    assert scenario.market_fear_premium == 0.02
    assert scenario.depeg_threshold == 0.995
    assert scenario.assumptions()["market.writedown"] == 0.4


def test_an_unknown_market_key_is_rejected():
    with pytest.raises(ConfigError, match="panic_level"):
        parse_scenario(_minimal("market: {panic_level: 0.5}\n"))


def test_a_fear_premium_above_one_is_rejected():
    with pytest.raises(ConfigError):
        parse_scenario(_minimal("market: {fear_premium: 1.5}\n"))


def test_the_at_risk_flag_is_read_and_printed():
    raw = yaml.safe_load(
        """
regulatory: {min_reserve_ratio: 1.0, redemption_window_days: 5}
issuer: {circulation: 1000000}
reserve:
  - {name: cash, class: cash, weight: 0.5, haircut: 0.0, lag_days: 0, impact_k: 0.0}
  - {name: shaky, class: bank_deposit, weight: 0.5, haircut: 0.0, lag_days: 0, impact_k: 0.0, at_risk: true}
redemptions:
  model: poisson
  baseline_intensity: 1.0
  size: {dist: lognormal, mu: 10.0, sigma: 1.0}
simulation: {paths: 4, horizon_days: 10, seed: 1}
"""
    )
    scenario = parse_scenario(raw)
    flags = {b.name: b.at_risk for b in scenario.buckets}
    assert flags == {"cash": False, "shaky": True}
    assert scenario.assumptions()["reserve.shaky.at_risk"] is True
