# Contributing

Set up and test:

```
pip install -e ".[dev]"
python -m pytest
```

The USDC event files in `data/processed` are rebuilt from public Ethereum nodes by
`scripts/usdc_events.py`; raw responses are cached in `data/cache`, which git ignores.

A few rules keep the results believable.

- **Three engines stay in step.** A change to the C++ core goes into
  `pegstress/reference.py` and the engine in `explorer/index.html` in the same commit.
  The tests compare all three.
- **Claims live beside assertions.** Statements about results are written by
  scripts that check them, and are never edited by hand:

  | script | writes |
  | --- | --- |
  | `bench/answer.py` | `docs/answer.md`, `docs/answer.json`, `docs/answer.png` |
  | `bench/replay.py` | `docs/replays.md`, `docs/replays.json` |
  | `bench/note.py` | `docs/note.md`, `docs/note_merge.png`, from the JSON above |
  | `bench/usdc_calibration.py` | `docs/data.md`, `docs/clustering.md`, `docs/calibration_v2.json` |
  | `bench/estimator_check.py` | `docs/estimator_check.md`, `docs/estimator_check.json` |
  | `bench/study.py` | `docs/findings.md`, `docs/benchmarks.md`, `docs/calibration.md` (version 1) |
  | `scripts/explorer_data.py` | the `DATA` block in `explorer/v1.html` and `explorer/index.html` |
  | `scripts/explorer_data.py --rules` | the `rules` block in `explorer/index.html`, from `pegstress/product.py` |
  | `bench/readme_example.py` | the example in `README.md`, from `pegstress check` |

  `bench/answer.py` and `bench/study.py` also write their tables into `docs/research.md`.
  The product rules live only in `pegstress/product.py`. The page mirrors that logic in
  its `product` script, and `tests/test_product.py` compares them number for number.

- **Predictions are fixed before results.** `docs/predictions.md` and
  `docs/analysis_plan.md` are not edited after the runs they govern; changes made
  after results were seen are listed in the plan as such.
- **Every number has a source:** code output, a citation or a stated assumption.
  Claims about regulation carry a date and a document name.
- **Finance assumptions stay out of the core.** They belong in the scenario files.
- **Fixed seeds reproduce.** Any difference is a bug.
- **Nothing may suggest that MAS or any agency endorses this tool.**

Modelling choices that could have gone another way are recorded in `docs/decisions.md`.
