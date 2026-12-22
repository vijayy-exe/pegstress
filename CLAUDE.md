# CLAUDE.md

Standing instructions for work in this repository. Read README.md first.
The original plan is in docs/history and is superseded.

## What this project is not

It is not a compliance tool and it does not assess any real issuer. It models
a regulatory consultation draft that is not law. Nothing in this repository,
including code comments, commit messages, the README and any generated report,
may state or imply that MAS has approved, endorsed or certified it.

The Singapore Open Data Licence permits reuse with attribution and forbids
implying MAS endorsement. Attribute any MAS or data.gov.sg data where it is
used and where it is displayed.

## Accuracy rules

- Every number in any document must be traceable to code output, a cited
  source or a stated assumption. Never fill a gap with a plausible figure.
- Date every claim about regulation, and name the document it came from.
- If prior art overlaps part of this work, cite it in the README rather than
  working around it quietly.
- Never write first, only, novel or state of the art. Close prior
  art exists, including a tool with Hawkes redemptions. See the README.
- Prose claims about results belong in bench/study.py next to an assertion, so
  they cannot outlive their numbers. Do not edit generated documents by hand.
- Before timing the core, check that the call timed does not build Python objects.
- Where something is unverified, write that it is unverified.

## Writing style for docs, README and reports

Plain and compact. No marketing language. No em dashes and no hyphenated
compounds in prose. Short sentences. State the limits of the model in the
README rather than burying them.

## Engineering rules

- No new third party dependency without asking first. The approved set is in
  docs/history/PROJECT_SPEC.md.
- Every invariant listed in the spec gets a property test, not just an
  example test.
- Fixed seed runs must be reproducible. Any nondeterminism is a bug.
- The numpy reference implementation in `pegstress/reference.py` must stay in
  step with the C++ core. If core behaviour changes, update the reference and
  re run the agreement test in the same commit. The browser engine in
  `explorer/index.html` must stay in step too, and `tests/test_explorer.py`
  compares it with the core path by path.
- Benchmarks state the hardware they ran on.
- Keep finance assumptions out of the C++ core. The core takes parameters and
  runs paths. Defaults live in YAML.

## Commits

One logical change per commit. Present tense subject line under 72
characters. If a commit changes a modelling assumption, say which and why in
the body.

## When stuck

If a modelling choice is genuinely ambiguous, write the options and the
tradeoff into `docs/decisions.md` with a date and pick the simpler one. Do not
silently invent a convention.
