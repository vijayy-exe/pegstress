"""The browser explorer runs the same model as the core, path by path.

It is a third implementation, in JavaScript, with its own copy of the random
generator, so it can be compared run by run and not only in distribution.
"""

import json
import math
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from pegstress import _core as core
from pegstress import frontier
from pegstress.config import load_scenario

ROOT = Path(__file__).resolve().parents[1]
PATHS = 300

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def in_browser(cfgs):
    page = (ROOT / "explorer/index.html").read_text()
    engine = re.search(r'<script id="engine">(.*?)</script>', page, re.S).group(1)
    code = engine + f"""
    const out = JSON.parse(require("fs").readFileSync(0)).map(c =>
      Array.from({{length: {PATHS}}}, (_, i) => {{ const r = pegstress.run(c, i, false);
        return [r.missed, r.first, r.peak, r.asked, r.paid, r.cost, r.count]; }}));
    console.log(JSON.stringify(out));"""
    done = subprocess.run(["node", "-e", code], input=json.dumps(cfgs),
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def as_js(s):
    c = s.to_core()
    # The browser engine leaves these channels out, so a case that uses one cannot
    # be compared and must not be passed silently.
    assert not c.calendar.holidays, "the browser engine has no holidays"
    assert c.step_days == 1.0, "the browser engine steps one day at a time"
    assert c.redemption_window_days == int(c.redemption_window_days), "whole day windows only"
    assert all(b.reflexive == 0.0 for b in c.buckets), "no reflexive haircuts in the browser"
    assert c.holders.direct_share == 1.0, "no indirect holders in the browser"
    assert c.impact == core.ImpactModel.SquareRoot, "the browser has square root impact only"
    assert c.feedback.coverage_sensitivity == 0.0 and c.feedback.depletion == 0.0
    assert c.market.writedown == 0.0 and c.market.fear_premium == 0.0
    assert c.market.required_return_pa == 0.0
    # The browser treats Hawkes with no excitation as Poisson; the core does not
    # draw the same numbers for the two.
    assert not (s.arrival_model == "hawkes" and s.excitation == 0.0)
    return {
        "seed": c.seed, "circulation": c.circulation, "horizon": c.horizon_days,
        "window": int(c.redemption_window_days), "business": s.business_days,
        "weekday": s.start_weekday, "decay": s.decay, "memory": s.impact_half_life_days,
        "excitation": s.excitation if s.arrival_model == "hawkes" else 0.0,
        "baseline": s.baseline_intensity, "mu": s.size_mu, "sigma": s.size_sigma,
        "sizes": list(c.size.empirical) or None,
        "schedule": list(s.schedule_amounts) if s.arrival_model == "schedule" else None,
        "buckets": [{"notional": b.notional, "haircut": b.haircut, "lag": b.lag_days,
                     "impact": b.impact_k} for b in c.buckets],
    }


def test_the_explorer_matches_the_core_on_every_path():
    base = load_scenario(ROOT / "scenarios/severe.yaml")
    cases = [
        base,
        replace(base, arrival_model="poisson", excitation=0.0, baseline_intensity=8.0),
        replace(base, business_days=False),
        replace(base, start_weekday=4, redemption_window_days=3, seed=99),
        replace(base, min_reserve_ratio=1.03, size_sigma=2.0),
        frontier.set_cash_share(base, 0.6),
        replace(base, impact_half_life_days=2.0),
        replace(base, impact_half_life_days=0.5, min_reserve_ratio=1.02),
    ]
    missed = 0
    for scenario, theirs in zip(cases, in_browser([as_js(s) for s in cases])):
        for i, row in enumerate(theirs):
            r = core.run_path(scenario.to_core(), i)
            ours = [r.breached, r.time_to_first_breach, r.peak_overdue, r.total_demand,
                    r.total_paid, r.liquidation_cost, r.arrivals]
            assert row[0] == ours[0] and row[6] == ours[6], (i, row, ours)
            for a, b in zip(row[1:6], ours[1:6]):
                assert math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-3), (i, row, ours)
            missed += r.breached
    assert missed > 50  # the comparison has to include runs that fail


def _node(code, data=None):
    page = (ROOT / "explorer/index.html").read_text()
    scripts = "".join(re.search(rf'<script id="{k}">(.*?)</script>', page, re.S).group(1)
                      for k in ("engine", "model"))
    done = subprocess.run(["node", "-e", scripts + code], input=json.dumps(data),
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_the_page_carries_the_data_its_generator_writes():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ed", ROOT / "scripts" / "explorer_data.py")
    ed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ed)
    assert ed.block() in (ROOT / "explorer/index.html").read_text()


def test_empirical_sizes_and_replays_match_the_core():
    import importlib.util
    spec = importlib.util.spec_from_file_location("replay", ROOT / "bench" / "replay.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    (usdc, _), _, (svb, _) = R.events()[0]
    cal = load_scenario(ROOT / "scenarios/calibrated.yaml")
    cases = [cal, replace(cal, seed=7, start_weekday=3, redemption_window_days=2),
             frontier.with_demand_fraction(cal, 1.2), usdc["replay"], svb["replay"]]
    missed = 0
    for scenario, theirs in zip(cases, in_browser([as_js(s) for s in cases])):
        for i, row in enumerate(theirs):
            r = core.run_path(scenario.to_core(), i)
            ours = [r.breached, r.time_to_first_breach, r.peak_overdue, r.total_demand,
                    r.total_paid, r.liquidation_cost, r.arrivals]
            assert row[0] == ours[0] and row[6] == ours[6], (i, row, ours)
            for a, b in zip(row[1:6], ours[1:6]):
                assert math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-3), (i, row, ours)
            missed += r.breached
    assert missed > 0


def test_the_page_replay_matches_the_bench_replay():
    import importlib.util
    spec = importlib.util.spec_from_file_location("replay", ROOT / "bench" / "replay.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    theirs = _node("""
      console.log(JSON.stringify(DATA.events.map(e => pegstress.run(model.replay(e), 0, false).peak / e.circulation)));""")
    ours = [float(R.late(e["replay"], 1)[0]) for e, _ in R.events()[0]]
    assert theirs == pytest.approx(ours, rel=1e-9, abs=1e-12)
    assert theirs[2] > 0.1


def test_the_page_buffer_is_the_python_buffer_on_the_same_paths():
    from pegstress import answer as A
    from pegstress import buffer as B
    import numpy as np
    paths = 400
    r = A.load_reserve(ROOT / "examples/reserves/usdc_jan2023.yaml")
    mix = {"bills": 0.795125, "cash": 0.126927, "frozen": 0.077948}
    theirs = _node(f"""
      const out = [1, 2].map(k => pegstress.findBuffer(model.make({json.dumps(mix)}, k, 5, null), {paths}));
      console.log(JSON.stringify(out));""")
    for k, t in zip((1, 2), theirs):
        ours = B.find_buffer(A.draw(A.scenario_for(r, k, 5), -np.ones(8), k), paths=paths,
                             threads=2, bootstrap=0)
        assert t["above"] == ours.above_range
        assert t["grid"] == pytest.approx(list(ours.grid), abs=1e-12)
        assert t["p"] == pytest.approx(list(ours.chance), abs=1e-12)
        assert t["buffer"] == pytest.approx(ours.buffer, abs=1e-9)
    assert theirs[1]["buffer"] > 0.01  # the comparison includes a case that needs a buffer
