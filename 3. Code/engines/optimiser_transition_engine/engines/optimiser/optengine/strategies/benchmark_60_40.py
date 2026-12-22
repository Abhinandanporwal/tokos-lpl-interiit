"""Benchmark 60/40: the first buyable broad US equity sleeve 60%, the first buyable US bond sleeve 40%, tracked with
lambda = 0.1 (almost no cost weight: a full move to the target). v4.3 allocators.build_targets."""
from __future__ import annotations

from ..config import get
from ._common import BOND_ORDER, EQUITY_ORDER, available_sleeves, track

NAME = "benchmark_60_40"
KIND = "benchmark"
NEEDS = "a buyable US equity sleeve and a buyable US bond sleeve"


def applies(ctx):
    return True, ""


def build(ctx, deps) -> list:
    avail = available_sleeves(deps.core)
    eq = next((s for s in EQUITY_ORDER if s in avail), None)
    bd = next((s for s in BOND_ORDER if s in avail), None)
    if not (eq and bd):
        return deps.skip("60/40 benchmark skipped: " + ("the persona's screens leave no buyable US equity sleeve" if not eq
                                                        else "no buyable US bond sleeve"))
    fl = [] if (eq, bd) == ("us_total_market", "us_aggregate") else [f"60/40 uses sleeves {eq} / {bd}"]
    out, notes = track(deps.core, deps.ci_eval, NAME, KIND, "Benchmark 60/40", {"by": "sleeve", "w": {eq: 0.6, bd: 0.4}},
                       [float(get(ctx.config, f"strategies.{NAME}.lam"))], flags=fl, finisher=deps.finisher, allocator="60/40")
    deps.notes += notes
    return out
