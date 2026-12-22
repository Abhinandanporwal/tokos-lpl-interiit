"""Benchmark 1/N: equal weight on every buyable non-cash sleeve (DeMiguel, Garlappi & Uppal 2009), tracked with
lambda = 0.1. v4.3 allocators.build_targets."""
from __future__ import annotations

from ..config import get
from ._common import available_sleeves, track

NAME = "benchmark_equal_weight"
KIND = "benchmark"
NEEDS = "at least one buyable non-cash sleeve"


def applies(ctx):
    return True, ""


def build(ctx, deps) -> list:
    nsl = sorted(s for s in available_sleeves(deps.core) if s not in {"cash"})
    if not nsl:
        return deps.skip("1/N benchmark skipped: no buyable non-cash sleeve")
    out, notes = track(deps.core, deps.ci_eval, NAME, KIND, "Benchmark 1/N", {"by": "sleeve", "w": {s: 1.0 / len(nsl) for s in nsl}},
                       [float(get(ctx.config, f"strategies.{NAME}.lam"))], finisher=deps.finisher, allocator="1/N")
    deps.notes += notes
    return out
