"""A1 options when NO grid book meets the client's risk limit: the strategy must return an empty option list, not stop with
`KeyError: 'expected_after_tax_return'` (an empty boolean list used as a column selector dropped every column; the three strategies that
depend on A1 then failed as well).
Run: python tests/test_a1_no_survivor.py"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import run_tests  # noqa: E402
from optengine.strategies import a1_cvar_options as A  # noqa: E402

CI = {"expected_after_tax_gain_1y": 1.0, "CVaR95_pct": 0.2}
CFG = {"dedupe_l1_share": 0.01}


def sol(meets):
    ev = {"meets_risk_limit": meets, "expected_after_tax_return": 0.05, "CVaR95_pct": 0.3, "one_time_total": 10.0, "expected_after_tax_gain_1y": 5.0, "transition_tax": 0.0}
    return {"eval": ev, "gamma": 1, "m": 1, "positions": pd.Series({"A": 1.0}), "sells": {}, "buys": {}}


def test_no_book_meets_the_limit():
    out = A.pareto_options([sol(False), sol(False)], CI, CFG, None, 5)
    assert len(out) == 0 and "label" in out.columns


def test_a_book_that_meets_the_limit_is_still_offered():
    out = A.pareto_options([sol(True)], CI, CFG, None, 5)
    assert list(out.label) == ["Growth"]


if __name__ == "__main__":
    run_tests({"test_no_book_meets_the_limit": test_no_book_meets_the_limit, "test_a_book_that_meets_the_limit_is_still_offered": test_a_book_that_meets_the_limit_is_still_offered})
