# Contributing

Set up and test:

```
pip install -e ".[dev]"
python -m pytest
```

A few rules keep the results believable.

- **Three engines stay in step.** A change to the C++ core goes into
  `pegstress/reference.py` and the engine in `explorer/index.html` in the same commit.
  The tests compare all three.
- **Claims live beside assertions.** Statements about results are written by
  `bench/study.py`, which checks them. Do not edit `docs/findings.md`,
  `docs/benchmarks.md`, `docs/calibration.md` or the README table by hand.
- **Every number has a source:** code output, a citation or a stated assumption.
  Claims about regulation carry a date and a document name.
- **Finance assumptions stay out of the core.** They belong in the scenario files.
- **Fixed seeds reproduce.** Any difference is a bug.
- **Nothing may suggest that MAS or any agency endorses this tool.**

Modelling choices that could have gone another way are recorded in `docs/decisions.md`.
