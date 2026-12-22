"""Strategy registry. One file per strategy (PROMPT section 3); each module defines:

    NAME: str                 registry name (= file name)
    KIND: str                 optimizer | benchmark | allocator | plan | goals_dp
    NEEDS: str                one line: what the strategy needs (shown by list_strategies)
    applies(ctx) -> (bool, reason)
    build(ctx, deps) -> list[Candidate]     (deps: strategies/_common.Deps)

A module only defines targets / objectives / variants; core/solver.py builds and prices every book.
How to add a strategy: docs/HOW_TO_ADD_A_STRATEGY.md.
"""
from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType

KINDS = {"optimizer", "benchmark", "allocator", "plan", "goals_dp"}
# Planned strategies in run_all order; round 1c adds A8, A9, and A10 to the A7 overlay.
# A1 first (its grid is shared), plans and A6 after the options they build on.
PLANNED = ("a1_cvar_options", "a7_risk_matched", "a8_fee_swap", "a9_location", "a10_inplan", "benchmark_60_40", "benchmark_target_date", "benchmark_equal_weight", "a3_hrp", "a3_erc",
           "a5_glide_path", "a4_tips_floor", "staged_half_split", "staged_transition", "a6_goals_dp")
# (phase 4: v4.3's order, which its de-duplication pass sees: 60/40, target-date, 1/N; the half split before the staged plan)


class StrategyError(TypeError):
    pass


def _check(m: ModuleType) -> ModuleType:
    for attr in ("NAME", "KIND", "NEEDS", "applies", "build"):
        if not hasattr(m, attr):
            raise StrategyError(f"strategy module {m.__name__} lacks {attr}")
    if m.KIND not in KINDS:
        raise StrategyError(f"{m.NAME}: KIND {m.KIND!r} not in {sorted(KINDS)}")
    if m.NAME != m.__name__.rsplit(".", 1)[-1]:
        raise StrategyError(f"{m.__name__}: NAME must equal the file name")
    return m


def registry() -> dict[str, ModuleType]:
    """Built strategy modules by name, in PLANNED order (unplanned extras last)."""
    found = {}
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        m = _check(importlib.import_module(f"{__name__}.{info.name}"))
        found[m.NAME] = m
    order = [n for n in PLANNED if n in found] + sorted(n for n in found if n not in PLANNED)
    return {n: found[n] for n in order}


def list_strategies() -> list[dict]:
    reg = registry()
    rows = [{"name": n, "kind": m.KIND, "needs": m.NEEDS, "built": True} for n, m in reg.items()]
    rows += [{"name": n, "kind": None, "needs": None, "built": False} for n in PLANNED if n not in reg]
    return rows


def get(name: str) -> ModuleType:
    reg = registry()
    if name not in reg:
        raise KeyError(f"unknown strategy {name!r}" + (" (planned, not built yet)" if name in PLANNED else "")
                       + f"; built: {', '.join(reg) or 'none'}")
    return reg[name]
