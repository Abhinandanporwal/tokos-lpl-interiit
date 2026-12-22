"""FEEDBACK of the transition engine's exact Day-0 cost into the choice (D-032, 19 Nov 2026): an outer round with a NO-WORSE guarantee.

Round 0 is the pipeline as it was: the optimiser proposes PIs (and the risk-rule blends), the transition engine prices every one exactly, the scoring rule picks the best (advantage over keeping the CI after H years, net of the exact Day-0 cost).
The optimiser chose those PIs WITHOUT knowing what the move costs. Round 1 lets the exact cost steer the search:
  1. the best `K` priced PIs (by advantage, whatever their sign) are the PARENTS;
  2. for each parent, SHRUNK books  book(t) = CI + t (PI - CI)  at t in TS are built (positions, sells and buys scale by t; they stay inside every account's budget and must still pass the client's own risk rule): a smaller step costs less in tax,
     spreads and ticket fees but gives up part of the return: exactly the trade-off the exact cost decides;
  3. the shrunk books are written as PIs, priced by the transition engine (exact), and ADDED to the scoring set.
EVERY EARLIER CANDIDATE STAYS in the set, so the new best advantage is never below the old one (the scoring takes a maximum over a superset): `row['feedback']['no_worse']` is checked on every client and a violation is a failure.
The reported Day-0 cost is always the transition engine's priced figure (one owner); the optimiser's own cost of a shrunk book is a scaled estimate used only to describe it. This is a search over the step size with exact costs, not a re-solve of the optimiser's
MILP with product-level cost coefficients (which would need the transition engine's lot-level prices inside the optimiser's LP: not built)."""
from __future__ import annotations

import copy
import json
import time
from dataclasses import replace
from pathlib import Path

import scoring

TS = (0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 0.7, 0.85)          # D-040: hub experiment (401 paired clients): adding 0.05..0.6 never made a client worse, made 147 better, and 34 winners sat on the new smallest step 0.05, so 0.01 and 0.02 are added too
import os as _os
if _os.environ.get("LPL_FB_TS"):                                          # D-040 experiment: more step sizes (the old ones stay in the set, so the round can only improve)
    TS = tuple(sorted({round(float(x), 4) for x in _os.environ["LPL_FB_TS"].split(",") if x.strip()} | set(TS)))
K = 3
NAME = "feedback_shrink"


def _entry(r, opt_dir: Path, docs: list):
    e = {"label": r["label"], "strategy": r["strategy"], "kind": r["kind"], "r_net": float(r["exp_return_1y_nominal_net"]), "cvar": float(r["cvar95_loss_1y_nominal_net"]),
         "feasible": bool(r["feasible"]), "risk_note": str(r["risk_rule_note"])[:120], "opt_tax": float(r["transition_tax_usd_nominal"]), "opt_cost": float(r["transition_cost_usd_nominal"]),
         "placement": str(r["placement_status"]), "roundtrip_ok": bool(r["roundtrip_ok"]), "opt_flags": str(r["flags"])[:200] if str(r["flags"]) != "nan" else "", "round": 1}
    f = r["file"]
    if isinstance(f, str) and f.endswith(".json") and (opt_dir / f).exists():
        docs.append(json.loads((opt_dir / f).read_text(encoding="utf-8")))
        e["_i"] = len(docs) - 1
    else:
        e["status"], e["cost"], e["trusted"] = "no_pi_file", None, False
    return e


def _t_min(ctx, ci_pos, c, blend, iters=8):
    """smallest step t whose blend CI + t (parent - CI) passes the client's risk rule, by bisection (None when the parent itself fails): a client whose CI is already outside its loss limit has t_min > 0, so the shrunk books are
    placed between that boundary and the parent instead of all failing the rule"""
    from optengine.core.risk_rule import mark
    ok = lambda t: mark(ctx, blend._blend_positions(ci_pos, c.positions, t), ci_pos)["feasible"]
    if not ok(1.0):
        return None
    if ok(0.05):
        return 0.0
    lo, hi = 0.05, 1.0
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    return hi


def _shrink(eng, ctx, core, ci_pos, c, t, blend):
    """the book at step t towards the parent c, as a candidate (None when it fails the client's own risk rule)"""
    from optengine.contracts import Recipe
    from optengine.core.risk_rule import mark
    pos = blend._blend_positions(ci_pos, c.positions, t)
    if not mark(ctx, pos, ci_pos)["feasible"]:
        return None
    trading = blend._trading_only(c.solver.get("pot_costs"), t)
    cost_t = t * max(0.0, c.cost - blend._trading_only(c.solver.get("pot_costs"), t)[1])
    import lotaware
    tx_t, sells_t = lotaware.partial_tax(core, c, t) if blend.LOT_AWARE else (t * c.tax, {k: v * t for k, v in c.sells.items()})
    ev = core.evaluate("blend", pos, tx_t, cost_t)
    label = f"Shrink {t:.0%} of {c.label}"
    ev = dict(ev, portfolio=label)
    ev["break_even_years"] = float("inf")
    ev["turnover"] = t * (sum(c.sells.values()) + sum(c.buys.values()))
    cand = replace(c, label=label, strategy=NAME, kind="optimizer", positions=pos, sells=sells_t, buys={k: v * t for k, v in c.buys.items()}, tax=tx_t, cost=cost_t,
                   cash_for_taxes_used=t * c.cash_for_taxes_used, metrics=ev, recipe=Recipe(mode="direct", extra={"shrink_parent": c.label, "shrink_t": round(t, 4)}),
                   solver={**c.solver, "pot_costs": trading[0], "closed_accounts": [], "settlement": None, "info": {**(c.solver.get("info") or {}), "shrink_t": round(t, 4)}},
                   flags=tuple(c.flags) + (f"step {t:.0%} of '{c.label}' (feedback round: chosen by the transition engine's exact cost)",), parent=None)
    return blend._fix_cost(core, ctx, cand)


def feedback_round(eng, ctx, run, row: dict, workdir: Path, cid: str, persona: dict, ci: dict, price_child, summ, opt_rows, ts=TS, k=K) -> dict:
    """Adds the priced shrunk books to `row['pis']`, re-scores, returns {'candidates', 'priced', 'improved', 'no_worse', 'docs': {label: PI document}}. Never raises (the caller catches and records)."""
    import blend
    from optengine.contracts import RunResult, StrategyResult
    from optengine.steps import s7_output_validation as s7
    t0 = time.time()
    old = copy.deepcopy(row["choice"])
    old_adv = float(old.get("best_advantage") or 0.0)
    g = ctx._memo.get("a1_grid")
    core = g["core"] if g else eng._core(ctx)[0]
    ci_pos = core.ci_positions()
    by_label = {c.label: c for res in run.results for c in res.candidates}
    H = str(int(scoring.HORIZON_YEARS))
    parents = [p for p in row["pis"] if p.get("cost") is not None and p.get("status") == "ok" and p.get("trusted") and p["label"] in by_label and p.get("advantage")
               and p.get("feasible") and by_label[p["label"]].kind not in ("plan", "goals_dp", "retain")]       # only books that pass the client's own risk rule and can be shrunk
    parents.sort(key=lambda p: -p["advantage"][H])
    made, skipped = [], {}
    for p in parents[:k]:
        c = by_label[p["label"]]
        if c.kind in ("plan", "goals_dp", "retain"):
            skipped[p["label"]] = "kind " + str(c.kind)
            continue
        fails = 0
        tmin = _t_min(ctx, ci_pos, c, blend)
        if tmin is None:
            skipped[p["label"]] = "the parent itself fails the client's risk rule"
            continue
        for f in ts:
            t = tmin + (1.0 - tmin) * f                                  # between the risk boundary (0 when the CI is inside the rule) and the parent
            cand = _shrink(eng, ctx, core, ci_pos, c, t, blend)
            if cand is not None:
                made.append(cand)
            else:
                fails += 1
        if fails:
            skipped[p["label"]] = f"{fails} of {len(ts)} steps failed the client's risk rule (t_min {tmin:.3f})"
    info = {"parents": [p["label"] for p in parents[:k]], "candidates": len(made), "priced": 0, "improved": False, "no_worse": True, "docs": {}, "seconds": 0.0, "skipped": skipped,
            "n_eligible_parents": len(parents)}
    if not made:
        info["seconds"] = round(time.time() - t0, 1)
        return info
    sr = StrategyResult(NAME, "ok", reason="", candidates=tuple(made), notes=(), seconds=0.0)
    run2 = RunResult(results=tuple(run.results) + (sr,), pis=run.pis, manifest=run.manifest, baseline=run.baseline, notes=run.notes)
    run2 = eng.validate(ctx, run2)
    out_dir = workdir / "opt_fb"
    s7.write(str(out_dir), ctx, run2)
    df = opt_rows(out_dir)
    docs: list = []
    entries = [_entry(r, out_dir, docs) for _, r in df.iterrows() if r["strategy"] == NAME and isinstance(r["label"], str)]
    if docs:
        from integrated import transition_options                    # the same settings as every other pricing call of the chain (imported here: integrated imports this module)
        req = {"request_id": cid + "-fb", "ci": ci, "persona": persona, "pis": docs, "options": transition_options(bands=False)}
        ans, err, _ = price_child(req, workdir, "fb")
        results = (ans or {}).get("results") or []
        if ans is None or len(results) != len(docs):
            raise RuntimeError("feedback pricing: " + (err or "answer has %d results for %d PIs" % (len(results), len(docs))))
        for e in entries:
            if "_i" in e:
                i = e.pop("_i")
                info["docs"][e["label"]] = docs[i]
                e.update(summ(results[i]))
    info["priced"] = sum(1 for e in entries if e.get("cost") is not None)
    row["pis"] = list(row["pis"]) + entries                       # the old candidates STAY
    row["choice"] = scoring.score_client(row)
    new_adv = float(row["choice"].get("best_advantage") or 0.0)
    info["improved"] = new_adv > old_adv + 1e-6
    info["no_worse"] = new_adv >= old_adv - 1e-6
    info["old_best"], info["new_best"], info["old_advantage"], info["new_advantage"] = old.get("best"), row["choice"].get("best"), old_adv, new_adv
    info["seconds"] = round(time.time() - t0, 1)
    return info
