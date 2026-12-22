"""Benchmark target-date: 100% in the buyable target-date fund whose vintage (a 20xx year in its name) is closest to the
retirement year, tracked with lambda = 0.1. v4.3 allocators.build_targets."""
from __future__ import annotations

import re

from ..config import get
from ._common import buyable_funds, sleeves, track

NAME = "benchmark_target_date"
KIND = "benchmark"
NEEDS = "a buyable target-date fund with a vintage year in its name"


def applies(ctx):
    return True, ""


def build(ctx, deps) -> list:
    core = deps.core
    hh = core.intake.household
    sl = sleeves(core.screen)
    uni = core.screen.universe.set_index("instrument")
    ret_year = int(str(hh.get("dob_primary") or "1970")[:4]) + int(hh["retirement_age_primary"])
    tdf = []
    for t in buyable_funds(core.prob, core.screen):
        if sl.get(t) != "target_date":
            continue
        name = str(uni.loc[t, "name"]) if (t in uni.index and "name" in uni.columns) else ""
        y = re.search(r"(20[2-7]\d)", name)
        if y:
            tdf.append((abs(int(y.group(1)) - ret_year), t, int(y.group(1))))
    if not tdf:
        return deps.skip("target-date benchmark skipped: no buyable target-date fund with a vintage year in the shortlist")
    _, t, y = min(tdf)
    out, notes = track(core, deps.ci_eval, NAME, KIND, "Benchmark target-date", {"by": "instrument", "w": {t: 1.0}},
                       [float(get(ctx.config, f"strategies.{NAME}.lam"))],
                       flags=[f"target-date fund {t} ({y}) for retirement year {ret_year}"], finisher=deps.finisher,
                       allocator="TDF")
    deps.notes += notes
    return out
