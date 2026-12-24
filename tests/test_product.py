"""The page, `pegstress check` and `pegstress report` must say the same thing.

The page's product logic runs in node on the same setups as pegstress/product.py, and
every number, line and fix is compared. Invariants of the test get property tests.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from pegstress import cli
from pegstress import product as P

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "explorer" / "index.html"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# Every example at its opening test, and two harder tests.
CASES = [(e["id"], P.DEFAULT["run"], P.DEFAULT["deadline"]) for e in P.EXAMPLES] + [
    ("usdc2023", "march2023", 5), ("bills80", "three", 1), ("notes40", "twice", 2)]


def _scripts(page=PAGE):
    text = page.read_text()
    return "".join(re.search(rf'<script id="{k}">(.*?)</script>', text, re.S).group(1)
                   for k in ("engine", "model", "rules", "product"))


def _as_js(s: P.Setup) -> dict:
    return {"coins": s.coins, "holdings": [h.__dict__ for h in s.holdings], "run": s.run,
            "deadline": s.deadline, "scale": s.scale, "name": s.name, "as_of": s.as_of,
            "source": s.source}


def in_page(setups):
    code = _scripts() + """
    const out = JSON.parse(require("fs").readFileSync(0)).map(s => {
      const r = product.test(s);
      if (r.verdict !== "pays") { const f = product.findFixes(s); r.fixes = f.fixes; r.checked = f.checked; }
      return { r, report: product.report(s, r) };
    });
    console.log(JSON.stringify(out));"""
    done = subprocess.run(["node", "-e", code], input=json.dumps([_as_js(s) for s in setups]),
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def both():
    setups = [P.example(e, run, d) for e, run, d in CASES]
    ours = [P.test(s, threads=2) for s in setups]
    return setups, ours, in_page(setups) if shutil.which("node") else None


def _close(a, b, what):
    if a is None or b is None:
        assert a is None and b is None, what
    else:
        assert math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12), (what, a, b)


@needs_node
def test_the_page_and_python_agree_on_every_example(both):
    setups, ours, theirs = both
    for s, o, t in zip(setups, ours, theirs):
        r = t["r"]
        where = (s.name, s.run, s.deadline)
        assert r["verdict"] == o.verdict, where
        assert r["central"] == o.central and r["draws"] == o.draws, where
        _close(r["averaged"], o.averaged, where)
        assert r["decides"] == o.decides and r["matters"] == o.matters, where
        _close(r["shortfall"], o.shortfall, where)
        _close(r["first_day"], o.first_day, where)
        assert r["path"] == o.path and r["cause"] == o.cause, where
        assert len(r["days"]) == len(o.days), where
        for a, b in zip(r["days"], o.days):
            assert a["day"] == b["day"] and a["open"] == b["open"] and a["weekday"] == b["weekday"]
            for k in ("asked", "paid", "late"):
                assert math.isclose(a[k], b[k], rel_tol=1e-9, abs_tol=1e-9), (where, a, b)
        assert [(f["fix"], f["x"]) for f in r["fixes"]] == [(f["fix"], f["x"]) for f in o.fixes]
        for a, b in zip(r["fixes"], o.fixes):
            assert a["central"] == b["central"], where
            _close(a["averaged"], b["averaged"], where)
            _close(a["cost"], b["cost"], where)
        # The report the page prints says what the command line report says.
        assert t["report"] == P.report(s, o), where


@needs_node
def test_the_cases_cover_every_verdict_and_cause_that_occurs(both):
    _, ours, _ = both
    verdicts = {o.verdict for o in ours}
    assert {"pays", "misses", "depends"} <= verdicts
    assert {o.cause for o in ours} >= {"locked", "settle"}
    assert any(o.fixes for o in ours)


def test_every_shown_fix_passes_when_tested_again(both):
    setups, ours, _ = both
    for s, o in zip(setups, ours):
        for f in o.fixes:
            t = P.changed(s, f["fix"], f["x"])
            assert t.ratio >= 1 - 1e-12, (s.name, f)
            r = P.test(t, threads=2, fixes=False)
            assert r.verdict == "pays", (s.name, f)


def test_check_and_report_print_what_the_page_shows(tmp_path, capsys, both):
    setups, ours, _ = both
    s, o = setups[0], ours[0]
    path = tmp_path / "usdc.yaml"
    assert cli.main(["init", str(path), "--example", "usdc2023"]) == 0
    capsys.readouterr()
    assert cli.main(["check", str(path), "--threads", "2", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    rep = P.report(s, o)
    assert got["report"] == rep
    assert cli.main(["check", str(path), "--threads", "2"]) == 0
    text = capsys.readouterr().out
    for line in (rep["verdict"], rep["sentence"], rep["cause"], rep["total"], rep["disclaimer"]):
        assert line in text
    out = tmp_path / "r.html"
    assert cli.main(["report", str(path), "--threads", "2", "-o", str(out)]) == 0
    html = out.read_text()
    for line in (rep["verdict"], rep["sentence"], rep["run"], rep["deadline"]):
        assert line.replace("&", "&amp;") in html
    assert "first missed deadline" not in html or o.cause is not None


def test_the_page_carries_the_rules_pegstress_defines():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ed", ROOT / "scripts" / "explorer_data.py")
    ed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ed)
    page = PAGE.read_text()
    assert ed.rules_block() in page


def test_the_version_1_page_runs_the_same_engine():
    get = lambda p: re.search(r'<script id="engine">(.*?)</script>', p.read_text(), re.S).group(1)
    assert get(ROOT / "explorer" / "v1.html") == get(PAGE)


@needs_node
def test_the_generator_is_the_same_in_both():
    code = _scripts() + """
    const r = product.mulberry(20261224); console.log(JSON.stringify(Array.from({length: 50}, () => r.uniform())));"""
    theirs = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True,
                                       check=True).stdout)
    r = P.Mulberry(20261224)
    assert theirs == [r.uniform() for _ in range(50)]


@needs_node
def test_shown_numbers_round_the_same_way():
    xs = [0.0125, 0.00025, 0.07742665665429314, 1.25e9, 3_172_500_000.0, 999_999.5, 0.5, 0.995]
    code = _scripts() + f"""
    const xs = {json.dumps(xs)};
    console.log(JSON.stringify(xs.map(x => [product.pct(x), product.money(x), product.fixed(x * 1000, 0)])));"""
    theirs = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True,
                                       check=True).stdout)
    assert theirs == [[P.pct(x), P.money(x), P.fixed(x * 1000, 0)] for x in xs]


@pytest.mark.parametrize("text,needle", [
    ("coins_issued: 0\nholdings:\n - {kind: cash, amount: 5}\n", "above zero"),
    ("coins_issued: 1e9\nholdings:\n - {kind: gold, amount: 5}\n", "not a kind"),
    ("coins_issued: 1e9\nholdings:\n - {kind: cash, amount: -5}\n", "below zero"),
    ("coins_issued: 1e9\nholdings:\n - {kind: cash, amount: abc}\n", "must be a number"),
    ("coins_issued: 1e9\nholdings:\n - {kind: cash, amount: 0}\n", "adds up to zero"),
    ("coins_issued: 1e9\nholdings:\n - {kind: cash, amount: 5e10}\n", "same units"),
    ("coins_issued: 1e9\nholdings: [{kind: cash, amount: 1e9}]\nrun: worst\n", "Unknown run"),
    ("coins_issued: 1e9\nholdings: [{kind: cash, amount: 1e9}]\ndeadline_business_days: 30\n",
     "1 to 10"),
    ("coins_issued: 1e9\nholdings: [{kind: cash, amount: 1e9}]\ncolour: red\n", "unknown keys"),
    ("holdings: [{kind: cash, amount: 1e9}]\n", "coins_issued"),
    ("coins_issued: [1\n", "not valid YAML"),
    ("- just a list\n", "expected coins_issued"),
])
def test_bad_reserve_files_get_a_message_not_a_traceback(tmp_path, capsys, text, needle):
    p = tmp_path / "bad.yaml"
    p.write_text(text)
    assert cli.main(["check", str(p)]) == 2
    err = capsys.readouterr().err
    assert needle in err and "Traceback" not in err


@pytest.mark.parametrize("text,needle", [
    ("name,kind,amount\nx,cash,5\n", "Coins issued"),
    ("x,cash\n", "expected name, kind and amount"),
    ("x,cash,lots\nCoins issued,coins,5\n", "must be a number"),
])
def test_bad_csv_files_get_a_message(tmp_path, capsys, text, needle):
    p = tmp_path / "bad.csv"
    p.write_text(text)
    assert cli.main(["check", str(p)]) == 2
    err = capsys.readouterr().err
    assert needle in err and "Traceback" not in err


def test_missing_files_and_existing_targets_get_messages(tmp_path, capsys):
    assert cli.main(["check", str(tmp_path / "none.yaml")]) == 2
    assert "pegstress init" in capsys.readouterr().err
    p = tmp_path / "r.yaml"
    assert cli.main(["init", str(p)]) == 0
    assert cli.main(["init", str(p)]) == 2
    assert "already exists" in capsys.readouterr().err
    assert cli.main(["init", str(tmp_path / "x.yaml"), "--example", "nope"]) == 2


def test_the_templates_check(tmp_path, capsys):
    for name, flag in (("t.yaml", []), ("t.csv", ["--csv"])):
        p = tmp_path / name
        assert cli.main(["init", str(p), *flag]) == 0
        assert cli.main(["check", str(p), "--threads", "2"]) == 0
    assert (ROOT / "examples" / "reserve_template.csv").read_text() == \
        __import__("pegstress.product_cli", fromlist=["x"]).TEMPLATE_CSV


def test_pasted_rows_read_like_the_csv_template():
    hs, coins = P.rows_from_text("Cash\tcash\t200m\nBills\tT-bills\t800,000,000\nCoins issued\tcoins\t1b\n")
    assert coins == 1e9 and [(h.kind, h.amount) for h in hs] == [("cash", 2e8), ("bills", 8e8)]


def test_verdict_bands_follow_the_rules():
    r = P.RULES
    assert P.band(0) == P.band(r["pays_max"]) == "pays"
    assert P.band(r["pays_max"] + 1e-9) == P.band(r["close_max"]) == "close"
    assert P.band(r["close_max"] + 1e-9) == "misses"


mixes = st.fixed_dictionaries({
    "cash": st.floats(0.0, 1.0), "bills": st.floats(0.0, 1.0),
    "notes": st.floats(0.0, 0.6), "frozen": st.floats(0.0, 0.2)}).filter(
        lambda m: sum(m.values()) > 0.05)


@settings(max_examples=20, deadline=None)
@given(mix=mixes, ratio=st.floats(0.9, 1.3), run=st.sampled_from(list(P.RUNS)),
       deadline=st.sampled_from([1, 2, 5]), extra=st.floats(0.005, 0.2))
def test_more_cash_never_raises_the_chance_of_a_miss(mix, ratio, run, deadline, extra):
    t = sum(mix.values())
    s = P.Setup(coins=1e9, holdings=[P.Holding(k, k, v / t * ratio * 1e9) for k, v in mix.items() if v > 0],
                run=run, deadline=deadline)
    more = P.changed(s, "add_cash", extra)
    a = P.assess(s, threads=2, with_draws=False)[0]
    b = P.assess(more, threads=2, with_draws=False)[0]
    assert b <= a


@settings(max_examples=20, deadline=None)
@given(mix=mixes, x=st.sampled_from(P.LADDER), fix=st.sampled_from([f[0] for f in P.FIXES]))
def test_a_fix_keeps_the_reserve_total_or_adds_to_it(mix, x, fix):
    t = sum(mix.values())
    s = P.Setup(coins=1e9, holdings=[P.Holding(k, k, v / t * 1e9) for k, v in mix.items() if v > 0])
    c = P.changed(s, fix, x)
    if c is None:
        src = next(f[1] for f in P.FIXES if f[0] == fix)
        assert s.by_kind()[src] < x * s.coins
        return
    added = x * s.coins if fix == "add_cash" else 0.0
    assert math.isclose(c.total, s.total + added, rel_tol=1e-12)
    assert all(h.amount > 0 for h in c.holdings)


def test_the_readme_example_is_what_check_prints(both):
    import importlib.util
    spec = importlib.util.spec_from_file_location("rx", ROOT / "bench" / "readme_example.py")
    rx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rx)
    setups, ours, _ = both
    i = CASES.index(rx.CASE)
    text = (ROOT / "README.md").read_text()
    assert "<!-- example -->\n" + rx.block(setups[i], ours[i]) + "\n<!-- /example -->" in text
    assert len(text.splitlines()) <= 120


def test_the_page_opens_on_the_answer_python_gives(both):
    import importlib.util
    spec = importlib.util.spec_from_file_location("ed", ROOT / "scripts" / "explorer_data.py")
    ed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ed)
    setups, ours, _ = both
    d = P.DEFAULT
    i = CASES.index((d["example"], d["run"], d["deadline"]))
    page = PAGE.read_text()
    got = re.search(r'<script id="opening" type="application/json">(.*?)</script>', page, re.S).group(1)
    assert json.loads(got) == json.loads(ed.opening_block(ours[i].as_dict()))


def test_run_labels_say_what_the_runs_ask_for():
    """The run lines on the page state averages; check them against the engine."""
    import numpy as np
    want = {"march2023": (0.35, 0.45, None), "twice": (0.75, 0.85, (0.05, 0.15)),
            "three": (0.95, 1.0, (0.5, 1.0))}
    for run, (lo, hi, every) in want.items():
        s = P.example("bills80", run, 5)
        _, _, out, _ = P.assess(s, threads=2, with_draws=False)
        asked = np.asarray(out["total_demand"]) / s.coins
        assert lo <= asked.mean() <= hi, (run, asked.mean())
        if every:
            assert every[0] <= (asked > 0.999).mean() <= every[1], run


def test_a_verdict_with_no_serious_miss_never_says_a_deadline_was_missed(both):
    setups, ours, _ = both
    for s, o in zip(setups, ours):
        line = P.report(s, o)["cause"]
        if o.cause is None:
            assert line.startswith("No test run missed by more than 1% of coins.")
            if o.verdict == "depends":
                assert o.decides in line


def test_tried_lists_only_kinds_that_never_passed(both):
    setups, ours, _ = both
    for s, o in zip(setups, ours):
        line = P.report(s, o)["tried"]
        for f in o.fixes:
            assert P.FIX_NAMES[f["fix"]] not in line.split(": ", 1)[-1].split(", ")


def test_a_coins_row_given_twice_is_refused(tmp_path, capsys):
    p = tmp_path / "two.csv"
    p.write_text("x,cash,5\nCoins issued,coins,10\nCoins issued,coins,20\n")
    assert cli.main(["check", str(p)]) == 2
    assert "given twice" in capsys.readouterr().err
    code = _scripts() + "console.log('ok')"
    assert "given twice" in PAGE.read_text()


def test_a_reserve_below_the_coins_says_so_and_gets_no_fix_below_par():
    s = P.Setup(coins=1000.0, holdings=[P.Holding("C", "cash", 985.0)], run="three", deadline=1)
    r = P.test(s, threads=2)
    rep = P.report(s, r)
    assert P.WORDS["below_par"].strip() in rep["sentence"]
    assert r.fixes and all(P.changed(s, f["fix"], f["x"]).ratio >= 1 for f in r.fixes)
