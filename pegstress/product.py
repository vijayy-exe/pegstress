"""The product test: a verdict, what breaks first, and changes that pass.

This file is the one place the verdict rules live. scripts/explorer_data.py copies
RULES, KINDS, RUNS, DEADLINES and the yields into the page, and the page runs the same
steps in the same order on the same draws, so the page, `pegstress check` and
`pegstress report` give the same numbers. tests/test_product.py checks that.

A reserve here is a list of holdings, each a kind and an amount, against a number of
coins issued. Holdings of the same kind are merged: two rows of bills are one market.
"""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import yaml

from . import _core as core
from . import answer as A

ROOT = Path(__file__).resolve().parents[1]
YIELDS_FILE = ROOT / "data" / "external" / "yields_2026-12-22.json"

# Fixed on 24 Dec 2026 before any result; see docs/decisions.md.
RULES = {
    "serious": 0.01,        # a serious miss leaves over 1% of coins unpaid past the deadline
    "pays_max": 0.005,      # chance at or below this: pays on time
    "close_max": 0.01,      # chance at or below this, above pays_max: close to the limit
    "central_paths": 4000,
    "draws": 24,
    "draw_paths": 500,
    "draw_seed": 20261224,
    "horizon_days": 30,
}

# kind: label, what the page says about it, haircut, business days to settle, price
# impact, asset class. From examples/reserves; notes and the failed bank deposit are
# assumptions stated there.
KINDS = {
    "cash": ("Cash at banks", "paid out the same day", 0.0, 0, 0.0, "bank_deposit"),
    "repo": ("Overnight loans", "back the next business day", 0.0, 1, 0.0, "cash"),
    "bills": ("Treasury bills", "sold at almost no loss, cash the next business day",
              0.0001, 1, 0.0016, "mas_bill"),
    "notes": ("Two year notes", "may sell at about a 2% loss", 0.02, 1, 0.0048, "sgs"),
    "frozen": ("Deposit at a bank that fails", "locked for 60 days in this test",
               0.99, 60, 0.0, "bank_deposit"),
}
ORDER = ["bills", "cash", "repo", "notes", "frozen"]  # bucket order, as the page

RUNS = {
    # The shares are the mean total asked for over 4,000 runs at the calibrated inputs;
    # tests/test_product.py checks them.
    "march2023": (1.0, "Like USDC in March 2023",
                  "on average about 40% of coins asked back over 30 days"),
    "twice": (2.0, "Twice as bad",
              "on average about 80% of coins asked back over 30 days; 1 run in 10 asks for every coin"),
    "three": (3.0, "Three times as bad", "every coin asked back within 30 days in most runs"),
}
DEADLINES = {
    5: "MAS stablecoin framework, 15 Aug 2023",
    2: "US OCC rule, 23 Oct 2026",
    1: "HKMA guideline, Aug 2025",
}

# What each of the eight uncertain inputs is called on the page, in draw order.
INPUTS = ["how much one request sets off others", "how fast requests come",
          "how long a burst lasts", "which sizes of request turn up",
          "what selling bills costs", "how much a big sale moves the price",
          "how long a sale keeps prices down", "which day the run starts"]

VERDICTS = {"pays": "Pays on time in this test", "close": "Close to the limit",
            "misses": "Misses the deadline in this test",
            "depends": "Depends on assumptions"}

CAUSES = {
    "locked": "Money is locked in the failed bank deposit past the deadline.",
    "settle": "Assets were sold in time, but the cash arrived after the deadline.",
    "loss": "Selling in a hurry lost enough to leave coins unpaid.",
    "few": "More was asked for than the reserve could raise in time.",
}

# Sizes of change tried for each fix, as a share of coins issued.
LADDER = [0.01, 0.02, 0.03, 0.05, 0.075, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80,
          0.90, 1.00]
# fix: what it moves from and to (None: added to the reserve), and how it is said.
FIXES = [
    ("bills_to_cash", "bills", "cash", "Move {x} from bills to cash."),
    ("add_cash", None, "cash", "Add {x} of cash to the reserve."),
    ("notes_to_bills", "notes", "bills", "Move {x} from two year notes to bills."),
    ("frozen_to_cash", "frozen", "cash", "Move {x} from the failing bank to other banks."),
    ("bills_to_repo", "bills", "repo", "Move {x} from bills to overnight loans."),
]
# Yield each kind earns, in percent a year: the FRED series, or None for zero. Cash at
# banks and the failed deposit are assumed to earn nothing; that is an assumption.
YIELD_OF = {"cash": None, "repo": "SOFR", "bills": "DTB3", "notes": "DGS2", "frozen": None}


# Examples the page starts from. Amounts for the two public ones are from the reports
# cited, as listed in docs/predictions.md; the other two are made up and say so.
EXAMPLES = [
    {"id": "usdc2023", "name": "USDC, 31 Jan 2023, with the Silicon Valley Bank deposit frozen",
     "short": "USDC, 31 Jan 2023", "as_of": "2023-01-31", "made_up": False,
     "source": 'Circle, USDC reserve report for January 2023, examined by Deloitte & Touche LLP, dated 2 Mar 2023, https://6778953.fs1.hubspotusercontent-na1.net/hubfs/6778953/USDCAttestationReports/2023%20USDC_Circle%20Examination%20Report%20January%202023.pdf ; 3.3 billion at SVB per Circle, 12 Mar 2023, https://www.circle.com/pressroom/3-3-billion-of-usdc-reserve-risk-removed-dollar-de-peg-closes .' + " Treated as frozen for the whole run, which is harsher than what happened: it was released on 13 Mar 2023.",
     "coins": 42_288_053_870,
     "holdings": [["Circle Reserve Fund", "bills", 33_662_183_796],
                  ["Cash at other banks", "cash", 5_373_550_278],
                  ["Cash at Silicon Valley Bank", "frozen", 3_300_000_000]]},
    {"id": "busd2022", "name": "BUSD, 30 Dec 2022", "short": "BUSD, 30 Dec 2022",
     "as_of": "2022-12-30", "made_up": False,
     "source": 'Withum (auditor name not confirmed from the archived text), examination of Paxos BUSD as of 30 Dec 2022, dated 25 Jan 2023, captured 9 Feb 2023, http://web.archive.org/web/20230209233119id_/https://paxos.com/wp-content/uploads/2023/01/BUSD-December-Report-Fully-Executed.pdf' + " Reverse repos are treated as overnight loans.",
     "coins": 16_715_680_443.70,
     "holdings": [["US Treasury bills", "bills", 3_888_435_500],
                  ["Reverse repurchase agreements", "repo", 12_576_600_064],
                  ["Cash", "cash", 582_836_893]]},
    {"id": "bills80", "name": "80% bills, 20% cash (made up)", "short": "80% bills, 20% cash",
     "as_of": "", "made_up": True, "source": "Made up, to try a plain mix.",
     "coins": 1_000_000_000,
     "holdings": [["Treasury bills", "bills", 800_000_000], ["Cash at banks", "cash", 200_000_000]]},
    {"id": "notes40", "name": "40% two year notes (made up)", "short": "40% two year notes",
     "as_of": "", "made_up": True,
     "source": "Made up. The 2% loss on a quick sale of two year notes is an assumption.",
     "coins": 1_000_000_000,
     "holdings": [["Cash at banks", "cash", 200_000_000], ["Treasury bills", "bills", 400_000_000],
                  ["Two year notes", "notes", 400_000_000]]},
]
DEFAULT = {"example": "usdc2023", "run": "twice", "deadline": 2}

# Fix kinds as named when none of a kind passes.
FIX_NAMES = {"bills_to_cash": "cash instead of bills", "add_cash": "more cash",
             "notes_to_bills": "bills instead of notes",
             "frozen_to_cash": "less with the failing bank",
             "bills_to_repo": "overnight loans instead of bills"}

# Sentences the page, `pegstress check` and the report share.
WORDS = {
    "no_miss": "No test run missed by more than 1% of coins. Shown is the hardest of {n} runs.",
    "no_miss_late": ("No test run missed by more than 1% of coins. In the hardest of {n} runs, "
                     "shown here, {late} of coins was paid late."),
    "no_miss_unpaid": ("No test run missed by more than 1% of coins. In the hardest of {n} runs, "
                       "shown here, {late} of coins was still unpaid at the end."),
    "below_par": " The reserve is less than the coins issued, so it cannot pay every coin if all are asked back.",
    "depends_tail": " At some settings of {decides}, runs do miss.",
    "settle_one_day": " With one business day, only cash on hand can pay a request made at a weekend.",
    "nothing": "Nothing to fix in this test.",
    "no_fix": "No change we tried passes, up to {most} moved or added.",
    "tried": "These did not pass at any size up to {most}: {names}.",
    "cost_none": "No interest given up, if the banks pay the same.",
    "cost_move": "About {x} a year in lost interest, at yields of {date}.",
    "cost_add": "About {x} a year: what that cash would earn in bills, at yields of {date}.",
    "matters_none": "none of the uncertain inputs changes the verdict",
    "source_none": "Entered by you.",
}


def example(eid: str, run: str | None = None, deadline: int | None = None) -> "Setup":
    e = next(x for x in EXAMPLES if x["id"] == eid)
    return Setup(coins=float(e["coins"]), holdings=[Holding(n, k, float(a)) for n, k, a in e["holdings"]],
                 run=run or DEFAULT["run"], deadline=deadline or DEFAULT["deadline"],
                 name=e["name"], as_of=e["as_of"], source=e["source"])


class InputError(ValueError):
    """A problem with the reserve someone typed, said so they can fix it."""


def yields() -> dict:
    return json.loads(YIELDS_FILE.read_text())


def _yield(kind: str, y: dict) -> float:
    k = YIELD_OF[kind]
    return 0.0 if k is None else y["series"][k]["percent"] / 100.0


# ---------------------------------------------------------------- the reserve

@dataclass
class Holding:
    name: str
    kind: str
    amount: float


@dataclass
class Setup:
    """A reserve and the test to run on it."""
    coins: float
    holdings: list
    run: str = "twice"
    deadline: int = 2
    scale: float | None = None        # a custom run size; overrides `run` when set
    name: str = "My reserve"
    as_of: str = ""
    source: str = ""

    @property
    def run_scale(self) -> float:
        return float(self.scale) if self.scale is not None else RUNS[self.run][0]

    @property
    def total(self) -> float:
        return sum(h.amount for h in self.holdings)

    @property
    def ratio(self) -> float:
        return self.total / self.coins

    def by_kind(self) -> dict:
        out = {k: 0.0 for k in ORDER}
        for h in self.holdings:
            out[h.kind] += h.amount
        return out

    def mix(self) -> dict:
        """Share of the reserve in each kind, as the page's model.make takes it."""
        t, k = self.total, self.by_kind()
        return {kind: k[kind] / t for kind in ORDER if k[kind] > 0}


def _num(v, what: str) -> float:
    if isinstance(v, bool):
        raise InputError(f"{what} must be a number, not {v!r}.")
    if isinstance(v, str):
        t = v.strip().replace(",", "").replace("_", "").replace(" ", "").lstrip("$")
        mult = 1.0
        if t[-1:].lower() in ("k", "m", "b") and t[:-1]:
            mult = {"k": 1e3, "m": 1e6, "b": 1e9}[t[-1].lower()]
            t = t[:-1]
        try:
            v = float(t) * mult
        except ValueError:
            raise InputError(f"{what} must be a number, found {v!r}. "
                             f"Write it like 1500000 or 1.5m.") from None
    if not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError(f"{what} must be a number, found {v!r}.")
    return float(v)


def kind_of(text: str) -> str:
    """Read a kind from a word someone might type in a spreadsheet."""
    t = str(text).strip().lower()
    if t in KINDS:
        return t
    words = {"cash": "cash", "cash at banks": "cash", "deposit": "cash", "deposits": "cash",
             "bank deposits": "cash", "bank": "cash", "repo": "repo",
             "reverse repo": "repo", "overnight loans": "repo", "overnight": "repo",
             "bill": "bills", "t-bills": "bills", "tbills": "bills", "t bills": "bills",
             "treasury bills": "bills", "treasuries": "bills", "note": "notes",
             "two year notes": "notes", "2y": "notes", "frozen": "frozen", "failed": "frozen",
             "failed bank": "frozen", "deposit at a bank that fails": "frozen"}
    if t in words:
        return words[t]
    raise InputError(f"'{text}' is not a kind this test knows. Use one of: "
                     + ", ".join(f"{k} ({KINDS[k][0].lower()})" for k in ORDER) + ".")


def check_setup(s: Setup) -> Setup:
    if not s.coins > 0:
        raise InputError("Coins issued must be above zero.")
    if not s.holdings:
        raise InputError("The reserve has no holdings. Add at least one row.")
    for i, h in enumerate(s.holdings, 1):
        if h.kind not in KINDS:
            raise InputError(f"Row {i}: unknown kind {h.kind!r}.")
        if h.amount < 0:
            raise InputError(f"Row {i} ({h.name}): the amount is below zero.")
    if not s.total > 0:
        raise InputError("The reserve adds up to zero. Enter at least one amount.")
    if s.ratio > 10:
        raise InputError(f"The reserve is {s.ratio:.0f} times the coins issued. "
                         "Check that both are in the same units.")
    if s.run not in RUNS:
        raise InputError(f"Unknown run {s.run!r}. Use one of: {', '.join(RUNS)}.")
    if s.scale is not None and not 0.5 <= s.scale <= 5:
        raise InputError("A custom run size must be between 0.5 and 5 times March 2023.")
    if isinstance(s.deadline, bool) or s.deadline != int(s.deadline) or not 1 <= s.deadline <= 10:
        raise InputError(f"The deadline must be a whole number of business days from 1 to 10, "
                         f"not {s.deadline!r}. The named rules use 1, 2 or 5.")
    s.deadline = int(s.deadline)
    return s


def setup_from_dict(raw, where: str = "reserve file") -> Setup:
    if not isinstance(raw, dict):
        raise InputError(f"{where}: expected coins_issued and a list of holdings.")
    known = {"name", "as_of", "source", "coins_issued", "currency", "holdings", "run",
             "deadline_business_days", "run_size"}
    extra = set(raw) - known
    if extra:
        raise InputError(f"{where}: unknown keys {sorted(extra)}. Allowed: {sorted(known)}.")
    if "coins_issued" not in raw:
        raise InputError(f"{where}: add coins_issued, the number of coins in circulation.")
    rows = raw.get("holdings")
    if not isinstance(rows, list) or not rows:
        raise InputError(f"{where}: add holdings, a list of rows with name, kind and amount.")
    hs = []
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict) or "kind" not in r or "amount" not in r:
            raise InputError(f"{where}: holding {i} needs a kind and an amount.")
        hs.append(Holding(str(r.get("name", r["kind"])), kind_of(r["kind"]),
                          _num(r["amount"], f"holding {i} amount")))
    s = Setup(coins=_num(raw["coins_issued"], "coins_issued"), holdings=hs,
              run=str(raw.get("run", DEFAULT["run"])),
              deadline=_num(raw.get("deadline_business_days", DEFAULT["deadline"]), "deadline_business_days"),
              scale=None if raw.get("run_size") is None else _num(raw["run_size"], "run_size"),
              name=str(raw.get("name", "My reserve")), as_of=str(raw.get("as_of", "")),
              source=str(raw.get("source", "")))
    return check_setup(s)


def rows_from_text(text: str) -> tuple:
    """Rows pasted from a spreadsheet or read from a CSV: name, kind, amount, with an
    optional row whose kind is 'coins' giving the coins issued. Commas or tabs."""
    delim = "\t" if "\t" in text else ","
    holdings, coins, coins_line = [], None, None
    for n, cells in enumerate(csv.reader(io.StringIO(text), delimiter=delim), 1):
        cells = [c.strip() for c in cells]
        if not any(cells) or cells[0].startswith("#"):
            continue
        if len(cells) < 3:
            raise InputError(f"Line {n}: expected name, kind and amount, found {len(cells)} "
                             "cells.")
        if n == 1 and cells[2].lower() in ("amount", "value"):
            continue  # a header row
        if cells[1].lower() in ("coins", "coins issued", "coins_issued"):
            if coins is not None:
                raise InputError(f"Line {n}: coins issued is given twice, on lines {coins_line} "
                                 f"and {n}. Keep one.")
            coins, coins_line = _num(cells[2], f"line {n} coins issued"), n
            continue
        holdings.append(Holding(cells[0] or cells[1], kind_of(cells[1]),
                                _num(cells[2], f"line {n} amount")))
    return holdings, coins


def load_setup(path, run=None, deadline=None, scale=None) -> Setup:
    p = Path(path)
    if not p.exists():
        raise InputError(f"{p}: no such file. Create one with: pegstress init {p}")
    text = p.read_text()
    if p.suffix.lower() in (".csv", ".tsv", ".txt"):
        holdings, coins = rows_from_text(text)
        if coins is None:
            raise InputError(f"{p}: add a row 'Coins issued,coins,<number>'.")
        s = Setup(coins=coins, holdings=holdings, name=p.stem)
    else:
        try:
            raw = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise InputError(f"{p}: not valid YAML. {str(e).splitlines()[0]}") from None
        s = setup_from_dict(raw, str(p))
    if run is not None:
        s.run = run
    if deadline is not None:
        s.deadline = deadline
    if scale is not None:
        s.scale = scale
    return check_setup(s)


# ---------------------------------------------------------------- the generator

class Mulberry:
    """mulberry32, as the page writes it with Math.imul, so both draw the same numbers."""

    def __init__(self, seed: int):
        self.a = seed & 0xFFFFFFFF

    def uniform(self) -> float:
        self.a = (self.a + 0x6D2B79F5) & 0xFFFFFFFF
        t = self.a
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0


def draw_points(sizes) -> list:
    """The draws of the uncertain inputs: eight numbers each, then a resample of the
    request sizes, in the order the page takes them."""
    r = Mulberry(RULES["draw_seed"])
    out, n = [], len(sizes)
    for _ in range(RULES["draws"]):
        u = [r.uniform() for _ in range(8)]
        idx = [min(n - 1, math.floor(r.uniform() * n)) for _ in range(n)]
        out.append((u, idx))
    return out


# ---------------------------------------------------------------- the engine

def _scenario(s: Setup, u=None, idx=None, override=None):
    """The scenario the page's model.make builds, for the core. `override` replaces
    a kind's (haircut, lag, impact), for the counterfactual reruns."""
    mix = s.mix()
    buckets = []
    for k in ORDER:
        if k not in mix:
            continue
        _, _, h, lag, imp, cls = KINDS[k]
        if override and k in override:
            h, lag, imp = override[k]
        buckets.append({"name": k, "class": cls, "weight": mix[k], "haircut": h,
                        "lag_days": lag, "impact_k": imp})
    reserve = A.Reserve(name=s.name, source=s.source, as_of=s.as_of, buckets=buckets)
    base = A.scenario_for(reserve, s.run_scale, s.deadline)
    uu = list(u) if u is not None else [-1.0] * 8
    uu[3] = -1.0  # sizes are resampled below, the page's way
    sc = A.draw(base, np.array(uu), s.run_scale)
    if idx is not None:
        sizes = base.size_samples
        sc = replace(sc, size_samples=tuple(sizes[i] for i in idx))
    return replace(sc, min_reserve_ratio=s.ratio)


def _chance(sc, paths: int, threads: int = 0) -> tuple:
    out = core.run_paths_arrays(sc.to_core(paths=paths, threads=threads))
    peak = np.asarray(out["peak_overdue"]) / sc.circulation
    return float(np.mean(peak > RULES["serious"])), out


def band(p: float) -> str:
    if p <= RULES["pays_max"]:
        return "pays"
    if p <= RULES["close_max"]:
        return "close"
    return "misses"


@dataclass
class Result:
    verdict: str
    central: float
    averaged: float
    draws: list
    decides: str | None        # the input named when the verdict depends on assumptions
    matters: str | None        # the input whose draws move the chance most, always
    shortfall: float | None    # typical peak shortfall of the runs that missed, share of coins
    first_day: float | None    # typical first missed day of those runs
    path: int                  # the run shown day by day
    cause: str | None
    days: list = field(default_factory=list)
    fixes: list = field(default_factory=list)
    checked: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _decides(us, ps, size_stat) -> str | None:
    ps = np.asarray(ps, float)
    if ps.std() == 0:
        return None
    best, name = -1.0, None
    for i in range(8):
        x = np.asarray([size_stat[j] if i == 3 else us[j][i] for j in range(len(us))])
        if x.std() == 0:
            continue
        c = abs(float(np.corrcoef(x, ps)[0, 1]))
        if c > best + 1e-12:
            best, name = c, INPUTS[i]
    return name


def assess(s: Setup, threads: int = 0, with_draws: bool = True):
    """The calibrated chance and, with draws, the averaged one and the verdict."""
    sc = _scenario(s)
    central, out = _chance(sc, RULES["central_paths"], threads)
    if not with_draws:
        return central, None, out, None
    base_sizes = A.scenario_for(A.Reserve("x", "", "", [{"name": "cash", "class": "cash",
                                                          "weight": 1.0, "haircut": 0.0,
                                                          "lag_days": 0, "impact_k": 0.0}]),
                                1.0, 5).size_samples
    mean0 = float(np.mean(base_sizes))
    ps, us, stat = [], [], []
    for u, idx in draw_points(base_sizes):
        p, _ = _chance(_scenario(s, u, idx), RULES["draw_paths"], threads)
        ps.append(p)
        us.append(u)
        stat.append(float(np.mean([base_sizes[i] for i in idx])) / mean0)
    return central, float(np.mean(ps)), out, (ps, us, stat)


def _cause(s: Setup, path: int) -> str:
    def missed(override):
        sc = _scenario(s, override=override)
        r = core.run_path(sc.to_core(paths=1), path)
        return r.peak_overdue / sc.circulation > RULES["serious"]
    mix = s.mix()
    if "frozen" in mix and not missed({"frozen": (0.0, 0, 0.0)}):
        return "locked"
    if not missed({k: (KINDS[k][2], 0, KINDS[k][4]) for k in mix}):
        return "settle"
    if not missed({k: (0.0, KINDS[k][3], 0.0) for k in mix}):
        return "loss"
    return "few"


def _days(s: Setup, path: int) -> list:
    sc = _scenario(s)
    t = core.run_path_traced(sc.to_core(paths=1), path)
    wd = sc.start_weekday
    out = []
    for i, r in enumerate(t.steps):
        day = i + 1
        out.append({"day": day, "weekday": (wd + day - 1) % 7, "open": (wd + day - 1) % 7 < 5,
                    "asked": r.demand_cumulative / sc.circulation,
                    "paid": r.paid_cumulative / sc.circulation,
                    "late": r.overdue / sc.circulation})
    return out


def _pick(out, circulation) -> int:
    peak = np.asarray(out["peak_overdue"]) / circulation
    bad = np.flatnonzero(peak > RULES["serious"])
    if bad.size:
        order = sorted(bad.tolist(), key=lambda i: (peak[i], i))
        return int(order[len(order) // 2])
    demand = np.asarray(out["total_demand"])
    return int(np.argmax(demand))


def changed(s: Setup, fix: str, x: float):
    """The setup with fix applied at size x, a share of coins; None if it cannot."""
    key, src, dst, _ = next(f for f in FIXES if f[0] == fix)
    amt = x * s.coins
    have = s.by_kind()
    if src is not None and have[src] + 1e-9 * s.coins < amt:
        return None
    hs = [Holding(h.name, h.kind, h.amount) for h in s.holdings]
    if src is not None:
        left = amt
        for h in hs:
            if h.kind == src and left > 0:
                take = min(h.amount, left)
                h.amount -= take
                left -= take
    target = next((h for h in hs if h.kind == dst), None)
    if target is None:
        hs.append(Holding(KINDS[dst][0], dst, amt))
    else:
        target.amount += amt
    return replace(s, holdings=[h for h in hs if h.amount > 0])


def fix_cost(s: Setup, fix: str, x: float, y: dict) -> float:
    """Interest given up a year by the change, in money: the moved amount times the
    yield it leaves less the yield it goes to. Added cash is set against bills."""
    _, src, dst, _ = next(f for f in FIXES if f[0] == fix)
    amt = x * s.coins
    frm = _yield(src, y) if src is not None else _yield("bills", y)
    return amt * (frm - _yield(dst, y))


def find_fixes(s: Setup, threads: int = 0, most: int = 3) -> tuple:
    """Each fix at the smallest ladder size whose calibrated and averaged chances both
    pay. Returns the passing fixes, smallest first, and every check made."""
    y = yields()
    found, checked = [], []
    for key, src, _, text in FIXES:
        if src is not None and (s.by_kind()[src] <= 0 or s.ratio < 1 - 1e-12):
            continue
        for x in LADDER:
            t = changed(s, key, x)
            if t is None:
                break
            if t.ratio < 1 - 1e-12:
                continue  # a fix never leaves the reserve below the coins issued
            c, _, _, _ = assess(t, threads, with_draws=False)
            checked.append({"fix": key, "x": x, "central": c})
            if band(c) != "pays":
                continue
            c, a, _, _ = assess(t, threads)
            checked[-1]["averaged"] = a
            if band(a) == "pays":
                found.append({"fix": key, "x": x, "text": text, "central": c, "averaged": a,
                              "cost": fix_cost(s, key, x, y)})
                break
    found.sort(key=lambda f: (f["x"], FIXES.index(next(g for g in FIXES if g[0] == f["fix"]))))
    return found[:most], checked


def test(s: Setup, threads: int = 0, fixes: bool = True) -> Result:
    check_setup(s)
    central, averaged, out, (ps, us, stat) = assess(s, threads)
    bc, ba = band(central), band(averaged)
    verdict = bc if bc == ba else "depends"
    circ = _scenario(s).circulation
    peak = np.asarray(out["peak_overdue"]) / circ
    first = np.asarray(out["time_to_first_breach"])
    bad = peak > RULES["serious"]
    path = _pick(out, circ)
    matters = _decides(us, ps, stat) if any(band(p) != bc for p in ps) else None
    r = Result(verdict=verdict, central=central, averaged=averaged, draws=ps,
               decides=matters if verdict == "depends" else None, matters=matters,
               shortfall=float(np.median(peak[bad])) if bad.any() else None,
               first_day=float(np.median(first[bad])) if bad.any() else None,
               path=path, cause=_cause(s, path) if bad[path] else None,
               days=_days(s, path))
    if fixes and verdict != "pays":
        r.fixes, r.checked = find_fixes(s, threads)
    return r


# ---------------------------------------------------------------- words

def fixed(x: float, d: int) -> str:
    """Round half up, then print d decimals, the same way the page does, so both
    show the same digits."""
    v = math.floor(x * 10 ** d + 0.5) / 10 ** d
    return f"{v:.{d}f}"


def pct(x: float, d: int = 1) -> str:
    return fixed(100 * x, d) + "%"


def money(x: float) -> str:
    a = abs(x)
    for div, unit in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if a >= div:
            return f"{fixed(x / div, 1 if a < 10 * div else 0)} {unit}"
    return f"{int(math.floor(x + 0.5)):,}"


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def sentence(s: Setup, r: Result) -> str:
    return _sentence(s, r) + (WORDS["below_par"] if s.ratio < 1 - 1e-12 else "")


def _sentence(s: Setup, r: Result) -> str:
    n = RULES["central_paths"]
    if r.verdict == "depends":
        word = "pays" if band(r.central) == "pays" else ("is close" if band(r.central) == "close"
                                                         else "misses")
        return f"At our best estimates it {word}. It turns on {r.decides}."
    if r.verdict == "pays":
        if r.central == 0:
            return f"None of {n:,} test runs left over 1% of coins unpaid past the deadline."
        return f"{pct(r.central)} of test runs left over 1% of coins unpaid past the deadline."
    if r.verdict == "close":
        return f"{pct(r.central)} of test runs left over 1% of coins unpaid. The limit is 1 in 100."
    return (f"{pct(r.central)} of test runs left over 1% of coins unpaid. Typical shortfall "
            f"{pct(r.shortfall, 2 if r.shortfall < 0.02 else 1)} of coins, first on day "
            f"{fixed(r.first_day, 0)}.")


def fix_line(s: Setup, f: dict) -> str:
    return f["text"].format(x=money(f["x"] * s.coins))


def cost_line(f: dict, y: dict) -> str:
    if abs(f["cost"]) < 0.5 and f["fix"] != "add_cash":
        return WORDS["cost_none"]
    w = WORDS["cost_add" if f["fix"] == "add_cash" else "cost_move"]
    return w.format(x=money(f["cost"]), date=y["date"])


def cause_line(s: Setup, r: Result) -> str:
    if r.cause:
        out = CAUSES[r.cause]
        if r.cause == "settle" and s.deadline == 1:
            out += WORDS["settle_one_day"]
        return out
    late = max(d["late"] for d in r.days) if r.days else 0.0
    end = r.days[-1]["late"] if r.days else 0.0
    n = f"{RULES['central_paths']:,}"
    if end > 0.0005:
        out = WORDS["no_miss_unpaid"].format(n=n, late=pct(end))
    elif late > 0.0005:
        out = WORDS["no_miss_late"].format(n=n, late=pct(late))
    else:
        out = WORDS["no_miss"].format(n=n)
    if r.verdict == "depends":
        out += WORDS["depends_tail"].format(decides=r.decides)
    return out


def tried_line(s: Setup, r: Result) -> str:
    """The fix kinds tried where no size passed, named, or empty."""
    kinds = []
    for key, *_ in FIXES:
        rows = [c for c in r.checked if c["fix"] == key]
        if rows and not any(band(c["central"]) == "pays" and c.get("averaged") is not None
                            and band(c["averaged"]) == "pays" for c in rows):
            kinds.append(FIX_NAMES[key])
    if not kinds:
        return ""
    return WORDS["tried"].format(most=money(LADDER[-1] * s.coins), names=", ".join(kinds))


def source_line(s: Setup) -> str:
    if not s.source:
        return WORDS["source_none"]
    return (f"As of {s.as_of}. " if s.as_of else "") + s.source


ASSUMPTIONS = [
    "Requests follow the pace and sizes of USDC redemptions in March 2023, times the run size.",
    "The run lasts 30 days. Weekends are closed. There are no holidays.",
    "Cash pays the same day. Bills, overnight loans and notes pay the next business day.",
    "Selling costs are assumed: bills lose about 0.01% plus a little for size, notes about 2%.",
    "A deposit at a bank that fails is locked for 60 days and loses 99% if sold.",
    "The reserve sells only to pay requests already made, never ahead of a weekend.",
    "Yields are from FRED for {date}. Cash at banks is assumed to earn nothing.",
]
DISCLAIMER = "A test under stated assumptions. Not advice, not an assessment of an issuer."


def run_line(s: Setup) -> str:
    if s.scale is not None:
        return f"{fixed(s.scale, 1)} times the pace of USDC in March 2023"
    _, label, what = RUNS[s.run]
    return f"{label}: {what}"


def deadline_line(s: Setup) -> str:
    rule = DEADLINES.get(s.deadline)
    days = f"{s.deadline} business day" + ("" if s.deadline == 1 else "s")
    return f"{days}: {rule}" if rule else days


def report(s: Setup, r: Result) -> dict:
    """The one page report as data. The page and `pegstress report` both render this,
    so they say the same thing."""
    y = yields()
    rows = [[h.name, KINDS[h.kind][0], money(h.amount), pct(h.amount / s.coins)]
            for h in s.holdings]
    if r.verdict == "pays":
        fixes, note = [], WORDS["nothing"]
    elif r.fixes:
        fixes, note = [[fix_line(s, f), cost_line(f, y)] for f in r.fixes], ""
    else:
        fixes, note = [], WORDS["no_fix"].format(most=money(LADDER[-1] * s.coins))
    return {
        "title": s.name,
        "verdict": VERDICTS[r.verdict],
        "sentence": sentence(s, r),
        "cause": cause_line(s, r),
        "source": source_line(s),
        "coins": money(s.coins),
        "holdings": rows,
        "total": f"Reserve {money(s.total)}, which is {pct(s.ratio)} of coins issued.",
        "run": run_line(s),
        "deadline": deadline_line(s),
        "fixes": fixes,
        "fix_note": note,
        "tried": tried_line(s, r) if r.verdict != "pays" else "",
        "matters": r.matters or WORDS["matters_none"],
        "averaged": (f"Averaged over {RULES['draws']} settings of the uncertain inputs, "
                     f"{pct(r.averaged)} of runs miss. At our best estimates, {pct(r.central)}."),
        "assumptions": [a.format(date=y["date"]) for a in ASSUMPTIONS],
        "disclaimer": DISCLAIMER,
        "version": __import__("pegstress").__version__,
    }
