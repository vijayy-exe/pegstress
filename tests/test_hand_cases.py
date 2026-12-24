"""Cases worked by hand, checked in all three engines, and regressions from review.

The hand arithmetic is written beside each case, so an agreement between engines
that share a mistake is caught by the numbers and not only by each other.
"""

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from pegstress import _core as core
from pegstress import answer as A
from pegstress import buffer as B
from pegstress import reference as ref
from pegstress.config import ConfigError, load_scenario, parse_scenario

ROOT = Path(__file__).resolve().parents[1]
THU, MON = 3, 0


def _cfg(amounts, buckets, circ, window, half_life=0.0, weekday=None):
    c = core.SimConfig()
    c.circulation = circ
    c.redemption_window_days = window
    c.horizon_days = len(amounts)
    c.step_days = 1.0
    c.arrival_model = core.ArrivalModel.Schedule
    c.arrivals = core.ArrivalParams(schedule_amounts=[float(a) for a in amounts])
    c.buckets = buckets
    c.paths = 1
    c.impact_half_life_days = half_life
    if weekday is not None:
        c.calendar = core.CalendarParams(business_days=True, start_weekday=weekday)
    return c


def _js(cfgs):
    page = (ROOT / "explorer/index.html").read_text()
    engine = re.search(r'<script id="engine">(.*?)</script>', page, re.S).group(1)
    code = engine + """
    const out = JSON.parse(require("fs").readFileSync(0)).map(c => { const r = pegstress.run(c, 0, false);
      return [r.missed, r.peak, r.asked, r.paid, r.cost]; });
    console.log(JSON.stringify(out));"""
    data = [{"seed": c.seed, "circulation": c.circulation, "horizon": c.horizon_days,
             "window": int(c.redemption_window_days), "business": c.calendar.business_days,
             "weekday": c.calendar.start_weekday, "decay": 1.0,
             "memory": c.impact_half_life_days, "excitation": 0.0, "baseline": 0.0,
             "schedule": list(c.arrivals.schedule_amounts),
             "buckets": [{"notional": b.notional, "haircut": b.haircut, "lag": b.lag_days,
                          "impact": b.impact_k} for b in c.buckets]} for c in cfgs]
    out = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True,
                         text=True, check=True)
    return json.loads(out.stdout)


def _newton(target, k, n, p0=0.0, h=0.99):
    # f (h - k sqrt(p0 + f / n)) = target, solved for the face f.
    f = target / h
    for _ in range(100):
        g = f * (h - k * math.sqrt(p0 + f / n)) - target
        d = h - k * math.sqrt(p0 + f / n) - k * f / (2 * n * math.sqrt(p0 + f / n))
        f -= g / d
    return f


# Each case: config, then (missed, overdue, asked, paid, cost) by hand.
f1 = _newton(30, 0.2, 200)
p2 = (f1 / 200) * 2 ** -0.5          # half life 2 days, one day later
CASES = {
    # Thursday start, one business day window. 60 asked on Friday. Cash 20 pays at
    # once; 40 / 0.95 of the bond is sold for 40 and settles two business days after
    # Friday, on Tuesday. The deadline is Monday, so 40 is late.
    "settles after the deadline": (
        _cfg([0, 60], [core.Bucket("cash", 20, 0, 0, 0), core.Bucket("bond", 100, 0.05, 2, 0)],
             100, 1, weekday=THU),
        (True, 40.0, 60.0, 20.0, 40 / 0.95 - 40)),
    # The same with one day to settle: the bond money arrives Monday, in time.
    "settles on the deadline": (
        _cfg([0, 60], [core.Bucket("cash", 20, 0, 0, 0), core.Bucket("bond", 100, 0.05, 1, 0)],
             100, 1, weekday=THU),
        (False, 0.0, 60.0, 60.0, 40 / 0.95 - 40)),
    # Square root impact with pressure that halves every two days.
    "lingering impact": (
        _cfg([30, 40], [core.Bucket("bill", 200, 0.01, 0, 0.2)], 200, 5, half_life=2.0),
        (False, 0.0, 70.0, 70.0, f1 - 30 + _newton(40, 0.2, 200, p0=p2) - 40)),
    "no memory": (
        _cfg([30, 40], [core.Bucket("bill", 200, 0.01, 0, 0.2)], 200, 5, half_life=0.0),
        (False, 0.0, 70.0, 70.0, f1 - 30 + _newton(40, 0.2, 200) - 40)),
    # Monday start, one day window. Day 1: cash 100 paid, 400 of bond sold for 200.
    # Day 2: 200 settles and clears day 1; 400 asked; the last 500 of bond raises
    # 250. Day 3: 250 paid, 150 still owed past its deadline.
    "replayed run": (
        _cfg([300, 400], [core.Bucket("cash", 100, 0, 0, 0), core.Bucket("bond", 900, 0.5, 1, 0)],
             1000, 1, weekday=MON),
        (True, 150.0, 700.0, 550.0, 450.0)),
}


@pytest.mark.parametrize("name", list(CASES))
def test_core_and_reference_match_the_hand_arithmetic(name):
    c, (missed, overdue, asked, paid, cost) = CASES[name]
    r = core.run_path(c, 0)
    f = ref.run_path(ref.from_core(c), 0)
    for got in ((r.breached, r.peak_overdue, r.total_demand, r.total_paid, r.liquidation_cost),
                (f["breached"], f["peak_overdue"], f["total_demand"], f["total_paid"],
                 f["liquidation_cost"])):
        assert got[0] == missed
        for a, b in zip(got[1:], (overdue, asked, paid, cost)):
            assert math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-7), (name, got)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_explorer_matches_the_hand_arithmetic():
    rows = _js([c for c, _ in CASES.values()])
    for (name, (_, want)), got in zip(CASES.items(), rows):
        assert got[0] == want[0], name
        for a, b in zip(got[1:], want[1:]):
            assert math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-7), (name, got)


def test_one_raise_cannot_split_a_sale_to_dodge_impact():
    # With no memory between days, a raise used to sell the same asset in chunks each
    # priced as if alone. Pressure now builds within a raise whatever the half life.
    def cfg(hl):
        # Window 0: the path is one day, so there is exactly one raise.
        return _cfg([40.0], [core.Bucket("x", 100, 0.0, 0, 1.0)], 100, 0, half_life=hl)
    none = core.run_path(cfg(0.0), 0).total_paid
    tiny = core.run_path(cfg(1e-9), 0).total_paid
    assert math.isclose(none, tiny, rel_tol=1e-9)
    assert math.isclose(ref.run_path(ref.from_core(cfg(0.0)), 0)["total_paid"], none,
                        rel_tol=1e-7)
    # The single sale optimum for k = 1 and notional 100 sells 400/9 of face for 400/27;
    # selling again in the same raise would beat it, so each asset sells once a raise.
    assert math.isclose(none, 400 / 27, rel_tol=1e-6)


@pytest.mark.parametrize("field", ["horizon_days", "circulation", "redemption_window_days"])
@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_the_core_refuses_numbers_that_are_not_finite(field, value):
    c = load_scenario(ROOT / "scenarios/severe.yaml").to_core(paths=10)
    setattr(c, field, value)
    with pytest.raises(ValueError, match="finite"):
        core.run_paths_arrays(c)


def test_the_core_refuses_a_bucket_that_is_not_finite():
    c = load_scenario(ROOT / "scenarios/severe.yaml").to_core(paths=10)
    b = c.buckets[0]
    c.buckets = [core.Bucket(b.name, math.nan, b.haircut, b.lag_days, b.impact_k)] + list(c.buckets[1:])
    with pytest.raises(ValueError, match="finite"):
        core.run_paths_arrays(c)


def test_a_scenario_file_refuses_nan():
    import yaml
    raw = yaml.safe_load((ROOT / "scenarios/severe.yaml").read_text())
    raw["simulation"]["horizon_days"] = float("nan")
    with pytest.raises(ConfigError, match="finite"):
        parse_scenario(raw, source=ROOT / "scenarios/severe.yaml")


def test_a_schedule_file_may_hold_a_day_with_nothing_asked(tmp_path):
    import yaml
    raw = yaml.safe_load((ROOT / "scenarios/usdc_mar2023.yaml").read_text())
    f = tmp_path / "s.csv"
    f.write_text("amount\n100\n0\n200\n")
    raw["redemptions"]["schedule_file"] = str(f)
    raw["simulation"]["horizon_days"] = 3
    s = parse_scenario(raw, source=tmp_path / "x.yaml")
    assert tuple(s.schedule_amounts) == (100.0, 0.0, 200.0)
    f.write_text("100\n-1\n")
    with pytest.raises(ConfigError, match="schedule_file"):
        parse_scenario(raw, source=tmp_path / "x.yaml")


def test_the_buffer_is_found_to_a_stated_resolution():
    # A frozen deposit gives a chance that jumps; the search must narrow the step
    # around the answer to RESOLUTION and say so, not draw one line across a wide step.
    r = A.load_reserve(ROOT / "examples/reserves/usdc_jan2023.yaml")
    s = A.draw(A.scenario_for(r, 2.0, 5), -np.ones(8), 2.0)
    res = B.find_buffer(s, paths=1000, bootstrap=20)
    assert 0 < res.resolution <= B.RESOLUTION + 1e-12
    k = int(np.nonzero(res.chance <= 0.01)[0][0])
    assert res.grid[k] - res.grid[k - 1] <= B.RESOLUTION + 1e-12
    assert res.grid[k - 1] <= res.buffer <= res.grid[k]


def test_bootstrap_resamples_above_the_grid_open_the_upper_end(monkeypatch):
    # A chance that only just reaches the target at the top of the grid: many
    # resamples never do, and they must count as infinite, not be dropped.
    grid = np.array(B.COARSE)
    hit_share = np.where(grid < 0.5, 0.5, 0.0095)

    def fake_late(scenario, b, paths, threads, edit=None):
        share = float(np.interp(b, grid, hit_share))
        rng = np.random.default_rng(int(b * 1e6))
        return np.where(rng.random(paths) < share, 1.0, 0.0)

    monkeypatch.setattr(B, "_late", fake_late)
    res = B.find_buffer(None, paths=2000, bootstrap=100)
    assert res.boot_above > 0.1
    assert math.isinf(res.sim_high)


def test_the_range_of_draws_is_inf_not_nan_when_draws_are_above_the_range():
    a = A.Answer(reserve="x", scale=1, window=5, target=0.01, central=None,
                 draws=np.array([0.01, 0.02, math.inf, math.inf]), swing={})
    lo, mid, hi = a.range()
    assert hi == math.inf and not math.isnan(mid)


def test_clustering_draws_keep_the_expected_run_size():
    r = A.load_reserve(ROOT / "examples/reserves/usdc_jan2023.yaml")
    base = A.scenario_for(r, 1.0, 5)
    want = None
    for n in (0.0, 0.15, 0.5, 0.8, 0.95):
        for d in (0.1, 0.5, 0.9):
            u = -np.ones(8)
            u[0], u[2] = n / 0.95, d
            s = A.draw(base, u, 1.0)
            count = s.baseline_intensity * A._count_factor(s.excitation / s.decay, s.decay,
                                                          s.horizon_days)
            want = count if want is None else want
            assert math.isclose(count, want, rel_tol=1e-9), (n, d)


def test_the_averaged_answer_is_where_the_mean_chance_crosses_the_target():
    # Two draws: one never misses, one misses with chance 0.04 until a buffer of 0.05.
    # Their mean is 0.02 below 0.05 and 0 above, so the averaged buffer is the
    # crossing of the mean curve, between 0.04 and 0.05.
    g = np.array([0.0, 0.04, 0.05, 0.1])
    a = A.Answer(reserve="x", scale=1, window=5, target=0.01, central=None,
                 draws=np.array([0.0, 0.045]), swing={},
                 curves=[(g, np.zeros(4)), (g, np.array([0.04, 0.04, 0.0, 0.0]))])
    b, at_par = a.averaged()
    assert at_par == 0.02
    assert math.isclose(b, 0.045, rel_tol=1e-12)
    assert a.share_above(0.01) == 0.5


def test_one_at_a_time_swings_leave_out_seeds_and_weekdays():
    r = A.load_reserve(ROOT / "examples/reserves/bills_and_deposits.yaml")
    ans = A.answer(r, draws=2, paths=200, central_paths=200, threads=2)
    assert set(ans.swing) == set(A.NAMES) - set(A.SWUNG_OUT)
    assert len(ans.curves) == 2


@pytest.mark.parametrize("field,value", [("step_days", 1e-9), ("baseline", 1e9),
                                         ("lag", 2_000_000), ("feedback_lag", 1e300)])
def test_the_core_refuses_finite_but_absurd_inputs(field, value):
    c = load_scenario(ROOT / "scenarios/severe.yaml").to_core(paths=10)
    if field == "step_days":
        c.step_days = value
    elif field == "baseline":
        a = c.arrivals
        c.arrivals = core.ArrivalParams(baseline_intensity=value, excitation=a.excitation,
                                        decay=a.decay)
    elif field == "lag":
        b = c.buckets[0]
        c.buckets = [core.Bucket(b.name, b.notional, b.haircut, value, b.impact_k)] + list(c.buckets[1:])
    else:
        f = c.feedback
        c.feedback = core.FeedbackParams(lag_days=value)
    with pytest.raises(ValueError):
        core.run_paths_arrays(c)


def test_the_caveat_names_a_lag_equal_to_a_one_day_window():
    r = A.load_reserve(ROOT / "examples/reserves/bills_and_deposits.yaml")
    ans = A.answer(r, window=1, draws=2, paths=300, central_paths=300, threads=2)
    assert ans.central.above_range
    assert "last day of the 1 day window" in A.caveat(r, ans)


def test_subset_and_draw_bootstrap_of_the_averaged_answer():
    r = A.load_reserve(ROOT / "examples/reserves/usdc_jan2023.yaml")
    ans = A.answer(r, scale=2, draws=6, paths=300, central_paths=300, threads=2)
    assert len(ans.us) == 6 and all(len(u) == 8 for u in ans.us)
    everything = ans.subset(lambda u: True)
    assert everything.averaged() == ans.averaged()
    low = ans.subset(lambda u: u[0] < 0.5)
    assert len(low.curves) == sum(u[0] < 0.5 for u in ans.us)
    lo, hi = ans.boot_averaged(n=50, seed=1)
    assert lo <= hi
    assert (lo, hi) == ans.boot_averaged(n=50, seed=1)  # fixed seed, same range
