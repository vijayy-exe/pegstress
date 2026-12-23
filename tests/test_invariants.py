"""Property tests for the invariants in docs/history/PROJECT_SPEC.md.

These use generated parameters rather than fixed examples, because an invariant
that only holds for one scenario is not an invariant. One invariant from the
spec is restated here; see docs/decisions.md, 21 Dec 2026, for why.
"""

import numpy as np
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from pegstress import _core as core

TOLERANCE = 1e-6

# Paths are the expensive part, so each example runs few of them and the
# strategies do the exploring instead.
# derandomize: the same examples every run, since nondeterminism is a bug here.
slow = settings(
    max_examples=60,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)

buckets = st.lists(
    st.builds(
        core.Bucket,
        name=st.sampled_from(["cash", "bill", "sgs", "deposit"]),
        notional=st.floats(min_value=0.0, max_value=5e8),
        haircut=st.floats(min_value=0.0, max_value=0.3),
        lag_days=st.integers(min_value=0, max_value=5),
        impact_k=st.floats(min_value=0.0, max_value=0.5),
    ),
    min_size=1,
    max_size=5,
)


@st.composite
def configs(draw, model=None):
    cfg = core.SimConfig()
    cfg.circulation = draw(st.floats(min_value=1e3, max_value=1e9))
    cfg.redemption_window_days = draw(st.floats(min_value=0.0, max_value=10.0))
    cfg.horizon_days = draw(st.floats(min_value=1.0, max_value=40.0))
    cfg.step_days = draw(st.sampled_from([0.25, 0.5, 1.0]))
    assume(cfg.step_days <= cfg.horizon_days)

    chosen = model if model is not None else draw(
        st.sampled_from([core.ArrivalModel.Poisson, core.ArrivalModel.Hawkes])
    )
    cfg.arrival_model = chosen
    decay = draw(st.floats(min_value=0.2, max_value=4.0))
    excitation = (
        0.0
        if chosen == core.ArrivalModel.Poisson
        else draw(st.floats(min_value=0.0, max_value=0.95)) * decay
    )
    cfg.arrivals = core.ArrivalParams(
        baseline_intensity=draw(st.floats(min_value=0.0, max_value=20.0)),
        excitation=excitation,
        decay=decay,
    )
    cfg.size = core.SizeDist(
        mu=draw(st.floats(min_value=5.0, max_value=14.0)),
        sigma=draw(st.floats(min_value=0.0, max_value=2.0)),
    )
    cfg.buckets = draw(buckets)
    cfg.impact = draw(
        st.sampled_from([core.ImpactModel.SquareRoot, core.ImpactModel.Linear])
    )
    # Lingering impact, off half the time so the old behaviour stays covered.
    cfg.impact_half_life_days = draw(st.sampled_from([0.0, 0.0, 0.3, 1.0, 5.0]))
    cfg.seed = draw(st.integers(min_value=0, max_value=2**32 - 1))
    cfg.paths = 1
    return cfg


def starting_assets(cfg):
    return sum(b.notional for b in cfg.buckets)


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_total_assets_never_go_negative(cfg, index):
    trace = core.run_path_traced(cfg, index)
    for step in trace.steps:
        assert step.cash >= -TOLERANCE
        assert step.unsettled >= -TOLERANCE
        assert step.face_remaining >= -TOLERANCE


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_nothing_is_created_or_destroyed(cfg, index):
    """Face value sold either becomes proceeds or becomes liquidation cost, and
    proceeds either sit in the reserve or have been paid out. So at every step
    the five pots add back up to what the reserve started with. This is the
    strict form of the spec's rule that payouts cannot exceed what was
    liquidated plus the starting cash."""
    trace = core.run_path_traced(cfg, index)
    opening = starting_assets(cfg)
    scale = max(opening, 1.0)
    for step in trace.steps:
        total = (
            step.cash
            + step.unsettled
            + step.face_remaining
            + step.paid_cumulative
            + step.liquidation_cost_cumulative
        )
        assert abs(total - opening) <= 1e-6 * scale


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_assets_never_rise(cfg, index):
    """There are no inflows in this model: no yield is accrued, no new
    stablecoins are issued. Reserve assets at book can only fall."""
    trace = core.run_path_traced(cfg, index)
    assets = [s.cash + s.unsettled + s.face_remaining for s in trace.steps]
    scale = max(starting_assets(cfg), 1.0)
    for earlier, later in zip(assets, assets[1:]):
        assert later <= earlier + 1e-6 * scale


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_coverage_falls_once_it_is_short(cfg, index):
    """Par coverage measured against outstanding liabilities only falls while it
    is at or below one. Above one, paying at par raises it, which is why the
    spec's wording is restated: see docs/decisions.md, 21 Dec 2026."""
    trace = core.run_path_traced(cfg, index)
    for earlier, later in zip(trace.steps, trace.steps[1:]):
        if earlier.par_coverage <= 1.0 and earlier.liabilities > TOLERANCE:
            assert later.par_coverage <= earlier.par_coverage + 1e-9


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_payouts_never_exceed_demand_and_are_monotone(cfg, index):
    trace = core.run_path_traced(cfg, index)
    result = trace.result
    # Tolerances are relative. Reserves are quoted in currency units and can run
    # to billions, so a fixed absolute tolerance would be tighter than the
    # rounding error of summing a path's payments.
    slack = 1e-9 * max(cfg.circulation, 1.0)
    assert result.total_paid <= result.total_demand + slack
    assert result.total_demand <= cfg.circulation + slack
    paid = [s.paid_cumulative for s in trace.steps]
    for earlier, later in zip(paid, paid[1:]):
        assert later >= earlier - slack


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_a_breach_means_demand_went_unpaid_past_the_window(cfg, index):
    result = core.run_path_traced(cfg, index).result
    if result.breached:
        assert result.peak_unmet > 0.0
        assert result.time_to_first_breach >= cfg.redemption_window_days - TOLERANCE
    else:
        assert np.isnan(result.time_to_first_breach) or result.time_to_first_breach < 0.0


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_a_reserve_large_enough_never_breaches(cfg, index):
    """With one instantly liquidatable bucket worth more than the entire float,
    no redemption can go unpaid whatever the arrival process does."""
    cfg.buckets = [core.Bucket("cash", cfg.circulation * 2.0, 0.0, 0, 0.0)]
    result = core.run_path_traced(cfg, index).result
    assert not result.breached
    assert result.peak_unmet <= TOLERANCE
    assert abs(result.total_paid - result.total_demand) <= 1e-6 * max(
        result.total_demand, 1.0
    )


@slow
@given(cfg=configs(), index=st.integers(min_value=0, max_value=50))
def test_the_path_is_reproducible(cfg, index):
    first = core.run_path(cfg, index)
    second = core.run_path(cfg, index)
    assert first.total_demand == second.total_demand
    assert first.total_paid == second.total_paid
    assert first.liquidation_cost == second.liquidation_cost
    assert first.breached == second.breached


@slow
@given(cfg=configs(model=core.ArrivalModel.Hawkes), index=st.integers(0, 50))
def test_more_excitation_never_means_fewer_arrivals_on_average(cfg, index):
    """Raising excitation raises the expected count, since the branching ratio
    rises with it. Checked as a mean over paths, not path by path, because a
    single path is noise."""
    assume(cfg.arrivals.baseline_intensity > 1.0)
    calm = core.SimConfig()
    for field in (
        "circulation",
        "redemption_window_days",
        "horizon_days",
        "step_days",
        "size",
        "buckets",
        "impact",
        "seed",
        "arrival_model",
    ):
        setattr(calm, field, getattr(cfg, field))
    calm.arrivals = core.ArrivalParams(
        cfg.arrivals.baseline_intensity, 0.0, cfg.arrivals.decay
    )
    excited = core.SimConfig()
    for field in (
        "circulation",
        "redemption_window_days",
        "horizon_days",
        "step_days",
        "size",
        "buckets",
        "impact",
        "seed",
        "arrival_model",
    ):
        setattr(excited, field, getattr(cfg, field))
    excited.arrivals = cfg.arrivals

    calm_mean = np.mean([core.run_path(calm, i).arrivals for i in range(40)])
    excited_mean = np.mean([core.run_path(excited, i).arrivals for i in range(40)])
    assert excited_mean >= calm_mean * 0.85


# --- parallelism ------------------------------------------------------------


def test_results_do_not_depend_on_the_worker_count():
    """The guarantee the parallel path loop rests on.

    Every path seeds its own generator from the path index rather than drawing
    from a shared stream, and carries no state between paths, so splitting the
    loop across workers must change the wall clock and nothing else. If this
    ever fails, the parallelism is wrong, not the test.
    """
    import numpy as np

    from pegstress import _core as core
    from pegstress.config import load_scenario

    scenario = load_scenario("scenarios/base.yaml")
    baseline = None
    for threads in (1, 2, 3, 4, 7):
        cfg = scenario.to_core(paths=500, threads=threads)
        arrays = core.run_paths_arrays(cfg)
        if baseline is None:
            baseline = {key: np.asarray(value).copy() for key, value in arrays.items()}
            continue
        for key, value in arrays.items():
            produced = np.asarray(value)
            if produced.dtype.kind == "f":
                assert np.array_equal(baseline[key], produced, equal_nan=True), key
            else:
                assert np.array_equal(baseline[key], produced), key


def test_more_workers_than_paths_is_harmless():
    """A worker count above the path count must not spawn empty workers or drop
    a path."""
    from pegstress import _core as core
    from pegstress.config import load_scenario

    cfg = load_scenario("scenarios/base.yaml").to_core(paths=3, threads=16)
    assert len(core.run_paths(cfg)) == 3


def test_a_thread_count_of_zero_is_treated_as_serial():
    from pegstress import _core as core
    from pegstress.config import load_scenario

    cfg = load_scenario("scenarios/base.yaml").to_core(paths=10, threads=0)
    assert len(core.run_paths(cfg)) == 10


@st.composite
def wide_configs(draw):
    """configs() plus the branches it leaves out: the business calendar with
    holidays, feedback of every driver, the market price, reflexive haircuts, at
    risk assets, a share of holders who redeem directly, empirical sizes and a
    replayed schedule."""
    cfg = draw(configs())
    bs = list(cfg.buckets)
    for b in bs:
        b.reflexive = draw(st.floats(0.0, 2.0))
        b.at_risk = draw(st.booleans())
    cfg.buckets = bs
    if draw(st.booleans()):
        cfg.step_days = 1.0
        cfg.horizon_days = float(max(1, round(cfg.horizon_days)))
        cfg.redemption_window_days = float(round(cfg.redemption_window_days))
        cfg.calendar = core.CalendarParams(
            business_days=True, start_weekday=draw(st.integers(0, 6)),
            holidays=draw(st.lists(st.integers(1, 40), max_size=5)))
    kind = draw(st.sampled_from(["as drawn", "empirical", "schedule"]))
    if kind == "empirical":
        cfg.size = core.SizeDist(empirical=draw(st.lists(st.floats(1.0, 1e7), min_size=1,
                                                          max_size=20)))
    elif kind == "schedule":
        days = int(np.ceil(cfg.horizon_days))
        cfg.arrival_model = core.ArrivalModel.Schedule
        cfg.arrivals = core.ArrivalParams(schedule_amounts=draw(
            st.lists(st.floats(0.0, 2e8), min_size=days, max_size=days)))
    sens = draw(st.floats(0.0, 3.0))
    if cfg.arrival_model == core.ArrivalModel.Hawkes and cfg.arrivals.excitation > 0:
        sens = max(0.0, min(sens, 0.99 * cfg.arrivals.decay / cfg.arrivals.excitation - 1))
    if cfg.arrival_model != core.ArrivalModel.Schedule:
        cfg.feedback = core.FeedbackParams(
            coverage_sensitivity=sens, depletion=draw(st.floats(0.0, 1.0)),
            driver=draw(st.sampled_from([core.FeedbackDriver.CoverageBook,
                                         core.FeedbackDriver.PegDeviation,
                                         core.FeedbackDriver.MarketPrice])),
            lag_days=draw(st.floats(0.0, 3.0)))
        cfg.holders = core.HolderParams(direct_share=draw(st.floats(0.05, 1.0)))
    cfg.market = core.MarketParams(required_return_pa=draw(st.floats(0.0, 0.5)),
                                   writedown=draw(st.floats(0.0, 1.0)),
                                   fear_premium=draw(st.floats(0.0, 0.2)))
    return cfg


@settings(max_examples=150, deadline=None, derandomize=True,
          suppress_health_check=list(HealthCheck))
@given(cfg=wide_configs(), index=st.integers(min_value=0, max_value=20))
def test_the_invariants_hold_on_every_branch(cfg, index):
    """Conservation, no negative pots, coverage that never recovers once below par
    without new money, payments within demand, demand within what direct holders
    can ask, and the same answer from the traced and untraced runs."""
    try:
        core.validate(cfg)
    except ValueError:
        assume(False)
    trace = core.run_path_traced(cfg, index)
    opening = starting_assets(cfg)
    scale = max(opening, 1.0)
    for step in trace.steps:
        assert step.cash >= -TOLERANCE
        assert step.unsettled >= -TOLERANCE
        assert step.face_remaining >= -TOLERANCE
        total = (step.cash + step.unsettled + step.face_remaining + step.paid_cumulative
                 + step.liquidation_cost_cumulative)
        assert abs(total - opening) <= 1e-6 * scale
    for a, b in zip(trace.steps, trace.steps[1:]):
        if a.par_coverage <= 1 and a.liabilities > 1e-6:
            assert b.par_coverage <= a.par_coverage + 1e-9
    r = trace.result
    slack = 1e-9 * cfg.circulation
    assert r.total_paid <= r.total_demand + slack
    if cfg.arrival_model != core.ArrivalModel.Schedule:
        assert r.total_demand <= cfg.circulation * cfg.holders.direct_share + slack
    again = core.run_path(cfg, index)
    assert again.peak_overdue == r.peak_overdue and again.total_paid == r.total_paid
