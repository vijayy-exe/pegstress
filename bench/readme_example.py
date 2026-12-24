"""Write the example at the top of the README from `pegstress check`, so it cannot
outlive its numbers. tests/test_product.py checks that the README still matches."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pegstress import product as P  # noqa: E402

CASE = ("usdc2023", "twice", 2)


def block(s: P.Setup, r) -> str:
    rep = P.report(s, r)
    assert r.verdict == "misses" and r.cause == "locked", "the README text below assumes this"
    assert r.fixes and all(f["central"] <= P.RULES["pays_max"] for f in r.fixes)
    lines = [
        "Take the USDC reserve of 31 Jan 2023, with its Silicon Valley Bank deposit treated "
        "as locked, and test it against a run twice as bad as March 2023 with two business "
        "days to pay.",
        "",
        "```",
        "$ pegstress init usdc.yaml --example usdc2023",
        "$ pegstress check usdc.yaml --run twice --deadline 2",
        f"Run: {rep['run']}",
        f"Deadline: {rep['deadline']}",
        f"Verdict: {rep['verdict']}",
        f"  {rep['sentence']}",
        f"What breaks first: {rep['cause']}",
        "Changes that pass:",
        *[f"  {i}. {a}" for i, (a, _) in enumerate(rep["fixes"], 1)],
        "```",
        "",
        "This is the reserve as published, under this test. It is not an assessment of Circle.",
    ]
    return "\n".join(lines)


def build() -> str:
    s = P.example(*CASE)
    return block(s, P.test(s))


def write() -> None:
    path = ROOT / "README.md"
    text = path.read_text()
    start, end = "<!-- example -->\n", "<!-- /example -->"
    head, rest = text.split(start)
    path.write_text(head + start + build() + "\n" + end + rest.split(end)[1])


if __name__ == "__main__":
    write()
