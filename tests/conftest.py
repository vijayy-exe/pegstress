"""Shared test settings.

Hypothesis draws the same examples on every run, because the project treats any
nondeterminism as a bug. A test's own settings still choose how many examples.
"""

from hypothesis import settings

settings.register_profile("pegstress", derandomize=True)
settings.load_profile("pegstress")
