"""NEW STRATEGY "blend_to_risk" (D-008, mine): the largest step from the CI towards a better book that still passes the client's OWN risk rule.

Why: the optimiser marks a PI `feasible` with the D1 risk rule (weekly volatility not wholly above the CI's for "same", wholly below for "less", worst weekly fall within the loss limit). Its strategies do not
optimise against that rule, so the better-returning books often fail it by a small margin while the books that pass it are far too defensive (probe L0: only books with half the CI's return passed).
A blend  book(t) = CI + t * (PI - CI)  (positions, sells, buys all scale by t: still a valid trade list, still inside every account's budget) moves along the straight line between the CI and a
parent PI; volatility along that line is convex in t, so the passing t form an interval and a grid + local refinement finds its best end. Tax and cost are scaled by t as an approximation (the
transition engine prices the written PI exactly, and the score uses that figure only).

    add_blends(eng, ctx, run, years=10) -> RunResult with one more StrategyResult ("blend_to_risk", up to MAX_KEEP candidates)
"""
from __future__ import annotations

import os
import time
from dataclasses import replace

import pandas as pd

from optengine.contracts import Recipe, RunResult, StrategyResult
from optengine.core.risk_rule import mark
import lotaware

LOT_AWARE = os.environ.get("LPL_LOTAWARE", "0") == "1"                     # D-041: the tax of a partial move from lot-by-lot sales (lowest gain first); 0 = the old t x tax

NAME = "blend_to_risk"
MAX_KEEP = 3
GRID = [round(0.05 * k, 2) for k in range(1, 20)]
REFINE = 4                                                                  # bisection steps between the best passing t and the next failing grid point


def _blend_positions(ci: pd.Series, par: pd.Series, t: float) -> pd.Series:
    idx = ci.index.union(par.index)
    a, b = ci.reindex(idx, fill_value=0.0).astype(float), par.reindex(idx, fill_value=0.0).astype(float)
    out = a + t * (b - a)
    return out[out.abs() > 1e-9]


def _trading_only(pc, t):
    """pot_costs {pot: {"lp": trading cost, "actual": trading + closure fees}} -> the blend's: t x the trading part (actual = lp), and the total closure fee removed"""
    if not isinstance(pc, dict):
        return pc, 0.0
    out, fee = {}, 0.0
    for k, v in pc.items():
        if isinstance(v, dict) and "lp" in v:
            fee += float(v.get("actual", v["lp"])) - float(v["lp"])
            out[k] = {"lp": float(v["lp"]) * t, "actual": float(v["lp"]) * t}
        else:
            out[k] = v
    return out, fee


def _fix_cost(core, ctx, cand):
    """the one-off cost is not linear in the step (a ticket fee is paid per holding sold, whatever its size): let the PI writer's own wealth check tell the exact figure and correct the candidate's cost"""
    import re
    from optengine.core.placement import place
    from optengine.output import pi_writer
    from optengine.steps.s7_output_validation import book_of
    for _ in range(3):
        try:
            pi_writer.build(ctx, cand, place(core, book_of(cand)), "blendtest")
            return cand
        except pi_writer.PIWriteError as e:
            if getattr(e, "status", "") != "wealth_check_failed":
                return cand
            m = re.search(r"difference ([+-][\d,\.]+)", str(e))
            if not m:
                return cand
            new_cost = cand.cost - float(m.group(1).replace(",", ""))
            ev = dict(cand.metrics, transition_cost=new_cost, one_time_total=cand.tax + new_cost)
            cand = replace(cand, cost=new_cost, metrics=ev)
    return cand


def _proxy_adv(v0, onetime, r_pi, r_ci, years):
    if v0 <= onetime:
        return float("-inf")
    return (v0 - onetime) * (1 + r_pi) ** years - v0 * (1 + r_ci) ** years


def add_blends(eng, ctx, run: RunResult, years: float = 10.0, max_keep: int = MAX_KEEP) -> RunResult:
    t0 = time.time()
    try:
        g = ctx._memo.get("a1_grid")
        core = g["core"] if g else eng._core(ctx)[0]
        ci_pos = core.ci_positions()
        base = run.baseline
        r_ci = float(base.metrics["expected_after_tax_return"])
        v0 = float(ci_pos.sum())
        ci_ok = bool(mark(ctx, ci_pos, ci_pos)["feasible"])
        found = []                                                          # (proxy advantage, candidate)
        notes = []
        for res in run.results:
            for c in res.candidates:
                if c.kind in ("plan", "goals_dp", "retain") or c.strategy == NAME:
                    continue
                if c.solver.get("closed_accounts"):                          # a partial step does not empty an account: no closure, no closure fee; the pot costs keep their trading part only
                    pass
                if ci_ok and mark(ctx, c.positions, ci_pos)["feasible"]:
                    continue                                                # CI passes and so does the PI: the PI itself is the end of the line (a CI that fails needs the smallest step INTO a passing book: blend with passing PIs too)
                scored = {}

                def val(t):
                    if t in scored:
                        return scored[t]
                    pos = _blend_positions(ci_pos, c.positions, t)
                    out = None
                    if mark(ctx, pos, ci_pos)["feasible"]:
                        tx_t, sells_t = lotaware.partial_tax(core, c, t) if LOT_AWARE else (t * c.tax, {k: v * t for k, v in c.sells.items()})
                        ev = core.evaluate("blend", pos, tx_t, t * max(0.0, c.cost - _trading_only(c.solver.get("pot_costs"), t)[1]))
                        out = (_proxy_adv(v0, ev["one_time_total"], float(ev["expected_after_tax_return"]), r_ci, years), pos, ev, tx_t, sells_t)
                    scored[t] = out
                    return out
                for t in GRID:
                    val(t)
                ok_t = [t for t in scored if scored[t] is not None]
                if not ok_t:
                    continue
                tb = max(ok_t, key=lambda t: scored[t][0])
                for step in (0.025, 0.0125):                                # local refinement around the best grid point
                    for t in (tb - step, tb + step):
                        if 0.0 < t < 1.0:
                            val(round(t, 4))
                    ok_t = [t for t in scored if scored[t] is not None]
                    tb = max(ok_t, key=lambda t: scored[t][0])
                lo = tb
                t = lo
                _, pos, ev, tx_t, sells_t = scored[t]
                label = f"Blend {t:.0%} of {c.label}"
                ev = dict(ev, portfolio=label)
                ev["break_even_years"] = float("inf")
                ev["turnover"] = t * (sum(c.sells.values()) + sum(c.buys.values()))
                cand = replace(c, label=label, strategy=NAME, kind="optimizer", positions=pos,
                               sells=sells_t, buys={k: v * t for k, v in c.buys.items()},
                               tax=tx_t, cost=t * max(0.0, c.cost - _trading_only(c.solver.get("pot_costs"), t)[1]), cash_for_taxes_used=t * c.cash_for_taxes_used, metrics=ev,
                               recipe=Recipe(mode="direct", extra={"blend_parent": c.label, "blend_t": round(t, 4)}),
                               solver={**c.solver, "pot_costs": _trading_only(c.solver.get("pot_costs"), t)[0], "closed_accounts": [], "settlement": None, "info": {**(c.solver.get("info") or {}), "blend_t": round(t, 4)}},
                               flags=tuple(c.flags) + (f"blend of the CI and '{c.label}' at {t:.0%}; tax and cost scaled linearly here, priced exactly by the transition engine",), parent=None)
                adv = _proxy_adv(v0, ev["one_time_total"], float(ev["expected_after_tax_return"]), r_ci, years)
                found.append((adv, cand))
        found.sort(key=lambda x: -x[0])
        pool, keep = ([c for a, c in found if a > 0] if ci_ok else [c for a, c in found]), []
        for c in pool:                                                      # near-identical blends (the same book reached from two parents) are kept once
            if all(float(c.positions.subtract(k.positions, fill_value=0).abs().sum() / max(c.positions.sum(), 1.0)) > 0.01 for k in keep):
                keep.append(c)
            if len(keep) >= max_keep:
                break
        keep = [_fix_cost(core, ctx, c) for c in keep]
        sr = StrategyResult(NAME, "ok" if keep else "skipped", reason="" if keep else "no parent PI with a passing blend", candidates=tuple(keep),
                            notes=tuple(notes), seconds=round(time.time() - t0, 2))
    except Exception as e:  # noqa: BLE001
        import traceback
        sr = StrategyResult(NAME, "failed", reason=traceback.format_exc()[-600:], seconds=round(time.time() - t0, 2))
    return RunResult(results=tuple(run.results) + (sr,), pis=run.pis, manifest=run.manifest, baseline=run.baseline, notes=run.notes)
