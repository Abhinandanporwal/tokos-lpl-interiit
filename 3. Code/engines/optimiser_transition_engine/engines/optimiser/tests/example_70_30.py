"""The worked example of docs/HOW_TO_ADD_A_STRATEGY.md: a 70 % equity / 30 % bond benchmark, tracked like the 60/40 one.
It lives in tests/ (not in optengine/strategies/) so the registry keeps its 11 strategies; test_strategies runs it."""
from optengine.strategies._common import BOND_ORDER, EQUITY_ORDER, available_sleeves, track

NAME, KIND = "example_70_30", "benchmark"
NEEDS = "a buyable US equity sleeve and a buyable US bond sleeve"


def applies(ctx):
    return True, ""


def build(ctx, deps):
    have = available_sleeves(deps.core)
    eq = next((s for s in EQUITY_ORDER if s in have), None)
    bd = next((s for s in BOND_ORDER if s in have), None)
    if not (eq and bd):
        return deps.skip("70/30 skipped: no buyable equity or bond sleeve")
    out, notes = track(deps.core, deps.ci_eval, NAME, KIND, "Example 70/30", {"by": "sleeve", "w": {eq: 0.7, bd: 0.3}}, [0.1],
                       finisher=deps.finisher)
    deps.notes += notes
    return out
