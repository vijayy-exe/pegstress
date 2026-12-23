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
    return {
        "seed": c.seed, "circulation": c.circulation, "horizon": c.horizon_days,
        "window": int(c.redemption_window_days), "business": s.business_days,
        "weekday": s.start_weekday, "decay": s.decay, "memory": s.impact_half_life_days,
        "excitation": s.excitation if s.arrival_model == "hawkes" else 0.0,
        "baseline": s.baseline_intensity, "mu": s.size_mu, "sigma": s.size_sigma,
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
