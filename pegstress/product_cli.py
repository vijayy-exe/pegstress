"""`pegstress check`, `pegstress report` and `pegstress init`.

They print or write what the page shows, from the same pegstress/product.py rules and
the same report data, so the numbers match the page.
"""

from __future__ import annotations

import html
import math
import json
import sys
from datetime import date
from pathlib import Path

from pegstress import product as P

TEMPLATE_YAML = """\
# A reserve for `pegstress check`. Amounts are in money, in the same unit as
# coins_issued. Kinds: cash, repo, bills, notes, frozen.
#   cash    Cash at banks: paid out the same day.
#   repo    Overnight loans: back the next business day.
#   bills   Treasury bills: sold at almost no loss, cash the next business day.
#   notes   Two year notes: may sell at about a 2% loss.
#   frozen  Deposit at a bank that fails: locked for 60 days in this test.
name: My reserve
as_of: ""
coins_issued: 1000000000
holdings:
  - {name: Cash at banks, kind: cash, amount: 200000000}
  - {name: Treasury bills, kind: bills, amount: 800000000}
# The run: march2023 (like USDC in March 2023), twice, or three.
run: twice
# Business days to pay: 5 (MAS, 15 Aug 2023), 2 (US OCC, 23 Oct 2026), 1 (HKMA, Aug 2025).
deadline_business_days: 2
"""

TEMPLATE_CSV = """\
name,kind,amount
Cash at banks,cash,200000000
Treasury bills,bills,800000000
Coins issued,coins,1000000000
"""


def init(path: str, csv: bool, example: str | None) -> int:
    p = Path(path)
    if p.exists():
        raise P.InputError(f"{p} already exists. Pick another name, or delete it first.")
    if example:
        ids = [e["id"] for e in P.EXAMPLES]
        if example not in ids:
            raise P.InputError(f"Unknown example {example!r}. Use one of: {', '.join(ids)}.")
        s = P.example(example)
        if csv:
            text = "name,kind,amount\n" + "".join(f"{h.name},{h.kind},{h.amount:.2f}\n" for h in s.holdings)
            text += f"Coins issued,coins,{s.coins:.2f}\n"
        else:
            rows = "".join(f"  - {{name: {json.dumps(h.name)}, kind: {h.kind}, amount: {h.amount:.2f}}}\n"
                           for h in s.holdings)
            text = (f"name: {json.dumps(s.name)}\nas_of: {json.dumps(s.as_of)}\n"
                    f"source: {json.dumps(s.source)}\ncoins_issued: {s.coins:.2f}\n"
                    f"holdings:\n{rows}run: {P.DEFAULT['run']}\n"
                    f"deadline_business_days: {P.DEFAULT['deadline']}\n")
    else:
        text = TEMPLATE_CSV if csv else TEMPLATE_YAML
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    print(f"Wrote {p}. Edit the amounts, then run: pegstress check {p}")
    return 0


def _result(args):
    s = P.load_setup(args.reserve, run=args.run, deadline=args.deadline, scale=args.size)
    return s, P.test(s, threads=args.threads)


def check(args) -> int:
    s, r = _result(args)
    rep = P.report(s, r)
    if args.json:
        print(json.dumps({"setup": {"coins": s.coins, "holdings": [h.__dict__ for h in s.holdings],
                                    "run": s.run, "scale": s.scale, "deadline": s.deadline},
                          "result": r.as_dict(), "report": rep}, indent=1, default=float))
        return 0
    w = print
    w(rep["title"])
    w(f"  {rep['total']}")
    w(f"  Source: {rep['source']}")
    w(f"  Run: {rep['run']}.")
    w(f"  Deadline: {rep['deadline']}.")
    w("")
    w(f"Verdict: {rep['verdict']}")
    w(f"  {rep['sentence']}")
    w("")
    w(f"What breaks first: {rep['cause']}")
    w("")
    w("Changes that pass:")
    if rep["fixes"]:
        for i, (line, cost) in enumerate(rep["fixes"], 1):
            f = r.fixes[i - 1]
            w(f"  {i}. {line} {cost}")
            w(f"     In the test, {P.pct(f['central'])} of runs miss, {P.pct(f['averaged'])} on average.")
    else:
        w(f"  {rep['fix_note']}")
    if rep["tried"]:
        w(f"  {rep['tried']}")
    w("")
    w(f"How sure: {rep['averaged']} Matters most here: {rep['matters']}.")
    w("")
    w(rep["disclaimer"])
    return 0


def _svg(days: list, missed: bool = True, width: int = 640, height: int = 190) -> str:
    """The day by day picture the page draws, as an SVG with explicit colours."""
    L, R, T, B, n = 44, 10, 22, 28, len(days)
    top = max([0.05] + [d["asked"] for d in days])
    ymax = (math.ceil(top * 10) / 10) or 0.1
    x = lambda i: L + (width - L - R) * i / n
    y = lambda v: T + (height - T - B) * (1 - v / ymax)
    g = ['<defs><pattern id="h" width="6" height="6" patternUnits="userSpaceOnUse" '
         'patternTransform="rotate(45)"><rect width="3" height="6" fill="#b42323"/></pattern></defs>']
    for i, d in enumerate(days):
        if not d["open"]:
            g.append(f'<rect x="{x(i):.1f}" y="{T}" width="{x(i + 1) - x(i):.1f}" '
                     f'height="{height - T - B}" fill="#e6e9f1"/>')

    def area(lo, hi, fill):
        pts = [f"M{x(0):.1f} {y(lo(days[0])):.1f}"]
        pts += [f"L{x(i + 1):.1f} {y(lo(d)):.1f}" for i, d in enumerate(days)]
        pts += [f"L{x(i + 1):.1f} {y(hi(days[i])):.1f}" for i in range(n - 1, -1, -1)]
        pts.append(f"L{x(0):.1f} {y(hi(days[0])):.1f}Z")
        return f'<path d="{"".join(pts)}" fill="{fill}"/>'
    g.append(area(lambda d: 0, lambda d: d["paid"], "#9fb4f2"))
    g.append(area(lambda d: d["paid"], lambda d: d["asked"] - d["late"], "#dfe5f6"))
    g.append(area(lambda d: d["asked"] - d["late"], lambda d: d["asked"], "url(#h)"))
    line = f"M{x(0):.1f} {y(0):.1f}" + "".join(f"L{x(i + 1):.1f} {y(d['asked']):.1f}"
                                               for i, d in enumerate(days))
    g.append(f'<path d="{line}" fill="none" stroke="#121620" stroke-width="1.5"/>')
    for k in range(5):
        v = ymax * k / 4
        g.append(f'<line x1="{L}" x2="{width - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#dfe3ec"/>'
                 f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{P.pct(v, 0)}</text>')
    for k in range(0, n + 1, 5):
        g.append(f'<text x="{x(k):.1f}" y="{height - 8}" text-anchor="middle">'
                 f'{"day 0" if k == 0 else k}</text>')
    first = next((i for i, d in enumerate(days) if d["late"] > 1e-9), None)
    if first is not None:
        right = x(first + 1) > width * 0.6
        g.append(f'<line x1="{x(first + 1):.1f}" x2="{x(first + 1):.1f}" y1="{T}" y2="{height - B}" '
                 f'stroke="#b42323" stroke-width="2" stroke-dasharray="5 3"/>'
                 f'<text x="{x(first + 1) + (-6 if right else 6):.1f}" y="{height - B - 10}" '
                 f'text-anchor="{"end" if right else "start"}" fill="#b42323" paint-order="stroke" '
                 f'stroke="#fff" stroke-width="4">'
                 f'{"first missed deadline" if missed else "first late payment"}</text>')
    return (f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="One run, day by day" '
            f'style="width:100%;height:auto;font:12px system-ui,sans-serif;fill:#4f5768">'
            + "".join(g) + "</svg>")


def render(rep: dict, days: list, made: str, missed: bool = True) -> str:
    e = html.escape
    rows = "".join(f"<tr><td>{e(h[0])}</td><td>{e(h[1])}</td><td class=n>{e(h[2])}</td>"
                   f"<td class=n>{e(h[3])}</td></tr>" for h in rep["holdings"])
    fixes = ("<ul>" + "".join(f"<li>{e(a)} {e(b)}</li>" for a, b in rep["fixes"]) + "</ul>"
             if rep["fixes"] else f"<p>{e(rep['fix_note'])}</p>")
    items = "".join(f"<li>{e(a)}</li>" for a in rep["assumptions"])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{e(rep['title'])}: pegstress report</title>
<style>body{{font:10.5px/1.35 system-ui,sans-serif;color:#121620;max-width:760px;margin:16px auto;padding:0 16px}}
h1{{font-size:18px;margin:0 0 2px}}h2{{font-size:13px;margin:8px 0 2px}}p{{margin:2px 0}}
table{{border-collapse:collapse;width:100%;font-size:10px}}td,th{{text-align:left;padding:2px 6px;border-bottom:1px solid #dfe3ec}}
.n{{text-align:right}}ul{{margin:2px 0;padding-left:18px}}.src{{font-size:9px;overflow-wrap:anywhere;color:#333}}
@page{{margin:12mm}}@media print{{body{{margin:0;padding:0}}}}</style></head><body>
<h1>{e(rep['title'])}</h1><p>{e(rep['disclaimer'])}</p>
<h2>{e(rep['verdict'])}</h2><p>{e(rep['sentence'])}</p><p>{e(rep['cause'])}</p>
{_svg(days, missed)}
<h2>Reserve</h2><p>Coins issued {e(rep['coins'])}. {e(rep['total'])}</p><p class="src">Source: {e(rep['source'])}</p>
<table><thead><tr><th>Holding</th><th>Kind</th><th class=n>Amount</th><th class=n>Share of coins</th></tr></thead><tbody>{rows}</tbody></table>
<p>Run: {e(rep['run'])}. Deadline: {e(rep['deadline'])}.</p>
<h2>Changes that pass</h2>{fixes}{f"<p>{e(rep['tried'])}</p>" if rep['tried'] else ""}
<h2>How sure</h2><p>{e(rep['averaged'])} Matters most here: {e(rep['matters'])}.</p>
<h2>Assumptions</h2><ul>{items}</ul>
<p>pegstress {e(rep['version'])}, command line, {e(made)}. https://vijayy-exe.github.io/pegstress/</p>
</body></html>
"""


def report(args) -> int:
    s, r = _result(args)
    out = Path(args.out or (Path(args.reserve).with_suffix("").name + "_report.html"))
    out.write_text(render(P.report(s, r), r.days, date.today().isoformat(), r.cause is not None))
    print(f"Wrote {out}. Open it in a browser and print, or save as PDF.")
    return 0


def add_parsers(sub) -> None:
    def common(p):
        p.add_argument("reserve", help="a reserve file: YAML from `pegstress init`, or CSV")
        p.add_argument("--run", choices=list(P.RUNS), default=None,
                       help="march2023, twice or three; overrides the file")
        p.add_argument("--deadline", type=int, default=None,
                       help="business days to pay: 5 (MAS), 2 (US OCC) or 1 (HKMA)")
        p.add_argument("--size", type=float, default=None,
                       help="a custom run size, 0.5 to 5 times March 2023")
        p.add_argument("--threads", type=int, default=0, help="worker threads, 0 for all")
    c = sub.add_parser("check", help="the verdict, what breaks first and changes that pass")
    common(c)
    c.add_argument("--json", action="store_true", help="print everything as JSON")
    r = sub.add_parser("report", help="write the one page report as HTML")
    common(r)
    r.add_argument("-o", "--out", default=None, help="where to write it")
    i = sub.add_parser("init", help="create a reserve file to edit")
    i.add_argument("path", nargs="?", default="reserve.yaml")
    i.add_argument("--csv", action="store_true", help="write a CSV template instead")
    i.add_argument("--example", default=None,
                   help="start from an example: " + ", ".join(e["id"] for e in P.EXAMPLES))


def run(args) -> int:
    if args.command == "init":
        return init(args.path, args.csv, args.example)
    if args.threads < 0:
        raise P.InputError("--threads must be 0 or more.")
    return check(args) if args.command == "check" else report(args)
