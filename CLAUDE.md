# CLAUDE.md

Standing instructions for work in this repository. Read PROJECT_SPEC.md for
what is being built and PREBUILD_CHECKS.md for the gates that come first.

## Before anything

Do not write code until the gates in PREBUILD_CHECKS.md have been run and
their results recorded in `docs/prebuild.md` with dates and queries. If a gate
fails, stop and say so.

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
- Never write first, only, novel or state of the art. The novelty searching
  behind this project was incomplete and GitHub was never searched.
- Where something is unverified, write that it is unverified.

## Writing style for docs, README and reports

Plain and compact. No marketing language. No em dashes and no hyphenated
compounds in prose. Short sentences. State the limits of the model in the
README rather than burying them.

## Engineering rules

- No new third party dependency without asking first. The approved set is in
  PROJECT_SPEC.md.
- Every invariant listed in the spec gets a property test, not just an
  example test.
- Fixed seed runs must be reproducible. Any nondeterminism is a bug.
- The numpy reference implementation in `pegstress/reference.py` must stay in
  step with the C++ core. If core behaviour changes, update the reference and
  re run the agreement test in the same commit.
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
