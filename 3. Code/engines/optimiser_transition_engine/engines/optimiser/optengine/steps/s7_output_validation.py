"""Step 7: output validation (spec section 5, step 7; PROMPT section 5). For every final book (the CI baseline first, then
each strategy's candidates in run_all order):

1. `check_book` (the invariants; violations become flags);
2. the risk rule marks `feasible` + `risk_rule_note` (D5: marks, never drops);
3. safe placement into real accounts (D6, core/placement.py);
4. the PI record in CI schema 0.1.0 (output/pi_writer.py);
5. the round trip: the record goes back through step 1 (schema, rules.py, the intake's own checks, D9) and its positions by
   (instrument, tax pot) must equal the book's within $1 (problem P9).

De-duplication already ran in run_all (kind-aware, core/dedupe.py). `write` puts pis/, candidates.csv and the provenance
files (rule 9) in the output folder; there is no ranking and no winner.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pandas as pd

from ..contracts import PI, RunResult
from ..core.check_book import check_book
from ..core.placement import place
from ..core.risk_rule import mark
from ..output import pi_writer
from ..output.manifest import _plain

GAP_TOL = 1.0          # dollars per (instrument, tax pot) (PROMPT section 5)
# candidates.csv labels (organiser Q&A 26: net for decisions, gross when useful, nominal vs inflation-adjusted labelled).
# Every figure is NOMINAL: the market model's expected returns are nominal (Black-Litterman views add breakeven inflation
# to real growth, against the nominal bill) and the scenarios bootstrap nominal total returns; no figure is deflated.
COLUMNS = {   # metric key -> (csv column, basis, definition)
    "expected_after_tax_return": ("exp_return_1y_nominal_net", "nominal, net",
                                  "1-year expected return on the after-tax value after the transition: net of expense ratios, "
                                  "advisory fees and the taxable pot's tax drag on distributions; tax-deferred dollars at their "
                                  "after-tax value (kappa); the one-time tax and cost lower the base, they are in tax / cost"),
    "CVaR95_pct": ("cvar95_loss_1y_nominal_net", "nominal, net",
                   "mean of the worst 5% one-year losses vs after-tax wealth before the transition (so net of the one-time tax "
                   "and cost, fees and tax drag), share of that wealth; 10,000 scenarios"),
    "VaR95_pct": ("var95_loss_1y_nominal_net", "nominal, net", "95th-percentile one-year loss, same basis as CVaR95"),
    "prob_loss_gt_L": ("prob_loss_gt_L_1y_nominal_net", "nominal, net", "share of scenarios losing more than the loss limit L"),
    "meets_risk_limit": ("meets_cvar_limit_nominal_net", "nominal, net", "CVaR95 <= L on the 10,000 scenarios"),
    "turnover": ("turnover_usd_nominal", "nominal, gross", "dollars sold + dollars bought"),
    "break_even_years": ("break_even_years_nominal_net", "nominal, net",
                         "one-time tax + cost / (expected after-tax gain - the CI's), years; 0 = no one-time tax or cost; inf = the book does "
                         "not out-earn the CI, so the one-time charges are never recovered"),
}
GROSS = ("exp_return_1y_nominal_gross", "nominal, gross",
         "1-year expected return of the same book before expense ratios, advisory fees and taxes (the market model's mu), "
         "weighted like the net column (after-tax value: tax-deferred dollars at kappa), so gross >= net")
FLAT = {"tax": ("transition_tax_usd_nominal", "nominal", "exact one-time tax of the transition this year (net of loss offsets), floored at 0: a net refund is not credited "
                     "(flag 'tax refund ... not credited'; the unfloored value is `tax.tax_raw` in the _actions file)"),
        "cost": ("transition_cost_usd_nominal", "nominal", "one-time trading, exit and closure charges"),
        "cash_for_taxes_used": ("cash_for_taxes_used_usd_nominal", "nominal", "outside cash that paid part of the tax")}


def book_of(c) -> dict:
    return {"positions": c.positions, "sells": c.sells, "buys": c.buys, "tax": c.tax, "cost": c.cost,
            "cash_used": c.cash_for_taxes_used, "pot_costs": c.solver.get("pot_costs"), "settlement": c.solver.get("settlement"),
            "solver_info": c.solver.get("info"), "tax_loop_converged": c.solver.get("tax_loop_converged"),
            "tax_linear_excess": c.solver.get("tax_linear_excess"), "tax_raw": c.solver.get("tax_raw"), "closed_accounts": c.solver.get("closed_accounts") or []}


def roundtrip(rd, ctx, doc: dict, positions: pd.Series, by_account: pd.Series | None = None) -> dict:
    """Schema + rules.py + step 1 on the written record; position gaps vs the book by (instrument, tax pot) and vs the
    placed book by (instrument, real account)."""
    from . import s1_client_intake as s1
    try:
        _, _, intake = s1.run(rd, copy.deepcopy(ctx.profile.raw), copy.deepcopy(doc), ctx.data.synthetic["main"], ctx.config,
                              fdic=ctx.data.series["fdic"])
    except Exception as e:  # noqa: BLE001  (IntakeError: schema / rules / intake checks; anything else is reported too)
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:600]}", "max_gap": None, "total_gap": None}
    back = intake.lots.groupby(["instrument", "account_bucket"]).value.sum()
    book = positions.groupby(level=[0, 1]).sum()
    out = {"value_back": round(float(back.sum()), 2), "value_book": round(float(book.sum()), 2)}
    errs = []
    for key, b_, k_ in (("pot", back, book),
                        ("account", intake.lots.groupby(["instrument", "account_id"]).value.sum(), by_account)):
        if k_ is None:
            continue
        b_.index.names = k_.index.names
        gap = b_.subtract(k_, fill_value=0.0).abs()
        mx = float(gap.max()) if len(gap) else 0.0
        out[f"max_gap_{key}"] = round(mx, 4)
        if mx > GAP_TOL:
            errs.append(f"{key} gap {mx:,.2f} at {list(gap.idxmax())}")
    out["max_gap"] = max(v for k, v in out.items() if k.startswith("max_gap_"))
    return {"ok": not errs, "error": "; ".join(errs) or None, **out}


def expected_by_account(ctx, c, lineage: list) -> pd.Series:
    """What each real account should hold after the trades: CI lots - sells + the buys placed there (writer lineage)."""
    lots = ctx.book.lots
    kept = (lots.value - lots.lot_id.map(lambda l: float(c.sells.get(l, 0.0)))).clip(lower=0.0)
    s = kept.groupby([lots.instrument, lots.account_id]).sum()
    s.index.names = ["instrument", "account_id"]
    for x in lineage:
        k = (x["instrument"], x["account_id"])
        s.loc[k] = float(s.get(k, 0.0)) + float(x["dollars"])
    return s


def validate(eng, ctx, run: RunResult) -> RunResult:
    """Every final book of `run` (from Engine.run_all, or a RunResult built from single runs) -> PIs (CI baseline first)."""
    g = ctx._memo.get("a1_grid")
    core = g["core"] if g else eng._core(ctx)[0]
    ci_pos = core.ci_positions()
    rd = eng.bundle.child()
    pis = []
    cands = [run.baseline] + [c for r in run.results for c in r.candidates]
    used = set()
    for c in cands:
        lid = pi_writer.safe_name(c.label) or c.strategy
        while lid in used:                      # labels are unique within a run; guard the file names anyway
            lid += "_"
        used.add(lid)
        risk = mark(ctx, c.positions, ci_pos)
        if c.kind == "retain":
            flags, pl = [], {"accounts": {}, "annuity_to": {}, "flags": [], "feasible": True}
            doc, log, err = copy.deepcopy(ctx.book.raw_ci), {"notes": ["the CI as it is"], "synthetic": [], "unknown": [],
                                                             "lineage": [], "moved": []}, None
            status = "ok"
        else:
            flags = check_book(core, book_of(c), c.recipe.floor)
            pl = place(core, book_of(c))
            try:
                doc, log = pi_writer.build(ctx, c, pl, lid)
                err, status = None, "ok"
            except pi_writer.PIWriteError as e:
                doc, err, status = None, str(e), e.status
                log = {"notes": [], "synthetic": [], "unknown": [], "lineage": [], "moved": []}
        # a book that is not written has no round trip (ok None); its placement status and reason say why
        rt = (roundtrip(rd, ctx, doc, c.positions, expected_by_account(ctx, c, log["lineage"]))
              if doc is not None else {"ok": None, "error": None, "not_written": err})
        pis.append(PI(candidate=c, feasible=bool(risk["feasible"]), risk_rule_note=str(risk["note"]),
                      placement={**pl, "writer": log, "file_id": lid, "risk": risk, "status": status, "reason": err},
                      doc=doc, roundtrip=rt,
                      check_flags=tuple(flags)))
    return RunResult(results=run.results, pis=tuple(pis), manifest=run.manifest, baseline=run.baseline, notes=run.notes)


# ---------------------------------------------------------------- files
def _actions(p: PI, ctx) -> dict:
    c = p.candidate
    lots = ctx.book.lots.set_index("lot_id")
    sells = [{"lot_id": l, "holding_id": lots.loc[l, "holding_id"], "account_id": lots.loc[l, "account_id"],
              "instrument": lots.loc[l, "instrument"], "dollars": round(float(v), 2)} for l, v in c.sells.items() if v > 0.005]
    return _plain({
        "label": c.label, "strategy": c.strategy, "kind": c.kind, "parent": c.parent,
        "sells_by_lot": sells,
        "buys_by_pot": [{"instrument": k[0], "pot": k[1], "dollars": round(float(v), 2)} for k, v in c.buys.items() if v > 0.005],
        "buys_by_account": {a: {"pot": x["pot"], "owner": x["owner"], "proceeds": x["proceeds"], "tax": x["tax"],
                                "sale_costs": x["sale_costs"], "annuity_in": x["annuity_in"], "budget": x["budget"],
                                "buy_costs": x["buy_costs"], "buys": x["buys"]} for a, x in p.placement["accounts"].items()},
        "moved_between_accounts": p.placement["writer"]["moved"],
        "lineage": p.placement["writer"]["lineage"],
        "tax": {"exact_tax": c.tax, "tax_raw": c.solver.get("tax_raw"), "cash_for_taxes_used": c.cash_for_taxes_used, "detail": c.solver.get("tax_detail"),
                "iterations": c.solver.get("tax_iterations"), "loop_converged": c.solver.get("tax_loop_converged")},
        "cost": {"total": c.cost, "by_pot": c.solver.get("pot_costs"), "closed_accounts": c.solver.get("closed_accounts")},
        "recipe": c.recipe.__dict__, "solver": c.solver.get("info"),
        "flags": {"candidate": list(c.flags), "check_book": list(p.check_flags), "placement": p.placement["flags"],
                  "writer": p.placement["writer"]["notes"]},
        "risk_rule": p.placement["risk"], "roundtrip": p.roundtrip,
        "placement_status": p.placement["status"], "not_written_reason": p.placement["reason"],
        "wealth_check": p.placement["writer"].get("wealth_check"),
        "synthetic": p.placement["writer"]["synthetic"],
    })


def gross_return(ctx, positions: pd.Series) -> float | None:
    """The market model's mu averaged with the SAME weights as the net return (after-tax value: kappa x dollars; owner Q-O1),
    so gross >= net by construction."""
    mi = ctx.market.mi
    v = positions[positions > 0]
    w = pd.Series({k: float(mi.kappa[k[1]]) * x for k, x in v.items()})
    if w.empty or w.sum() <= 0:
        return None
    r = float(sum(x * float(mi.mu.get(t, float("nan"))) for (t, _), x in w.items()) / w.sum())
    return None if r != r else r


def legend() -> pd.DataFrame:
    return pd.DataFrame([{"column": col, "basis": b, "definition": d}
                         for col, b, d in list(COLUMNS.values()) + [GROSS] + list(FLAT.values())])


def candidates_table(run: RunResult, ctx=None) -> pd.DataFrame:
    gross = {p.candidate.label: gross_return(ctx, p.candidate.positions) for p in run.pis} if ctx is not None else {}
    rows = []
    res = {r.strategy: r for r in run.results}
    for p in run.pis:
        c = p.candidate
        r = res.get(c.strategy)
        rows.append({"strategy": c.strategy, "label": c.label, "kind": c.kind, "parent": c.parent,
                     **{col: c.metrics.get(k) for k, (col, _, _) in COLUMNS.items()}, GROSS[0]: gross.get(c.label),
                     "feasible": p.feasible, "risk_rule_note": p.risk_rule_note,
                     "risk_measured": p.placement["risk"].get("measured"), "risk_weeks": p.placement["risk"].get("weeks"),   #  (OPT-04): False = the risk screen did not run on enough history; the report must say so
                     **{col: getattr(c, k) for k, (col, _, _) in FLAT.items()},
                     "status": r.status if r else "ok", "placement_status": p.placement["status"],
                     "placement_reason": p.placement["reason"],
                     "roundtrip_ok": p.roundtrip.get("ok"), "roundtrip_max_gap": p.roundtrip.get("max_gap"),
                     "roundtrip_error": p.roundtrip.get("error"),
                     "flags": " | ".join(list(c.flags) + list(p.check_flags) + p.placement["flags"]),
                     "file": f"pis/{p.placement['file_id']}.json" if p.doc is not None else None})
    for r in run.results:                    # strategies with no candidate: one row with the status and its reason
        if not r.candidates:
            rows.append({"strategy": r.strategy, "label": None, "status": r.status, "risk_rule_note": None,
                         "flags": (r.reason or "")[:500]})
    return pd.DataFrame(rows)


def write(out_dir, ctx, run: RunResult) -> list[Path]:
    out = Path(out_dir)
    (out / "pis").mkdir(parents=True, exist_ok=True)
    files = []
    for p in run.pis:
        fid = p.placement["file_id"]
        if p.doc is not None:
            files.append(_dump(out / "pis" / f"{fid}.json", p.doc))
        files.append(_dump(out / "pis" / f"{fid}_actions.json", _actions(p, ctx)))
        if p.candidate.extras:
            files.append(_dump(out / "pis" / f"{fid}_extras.json", _plain(p.candidate.extras)))
    t = candidates_table(run, ctx)
    t.to_csv(out / "candidates.csv", index=False, encoding="utf-8")
    legend().to_csv(out / "candidates_legend.csv", index=False, encoding="utf-8")
    files += [out / "candidates.csv", out / "candidates_legend.csv"]
    syn = [{"pi": p.placement["file_id"], **s} for p in run.pis for s in p.placement["writer"]["synthetic"]]
    intake_syn = {k: v for k, v in (ctx.profile.flags or {}).items() if "synthetic" in str(k).lower()}
    files.append(_dump(out / "synthetic_used.json", _plain({"label": "SYNTHETIC", "pi_writer": syn, "intake": intake_syn,
                                                                   "strategies": [{"pi": p.placement["file_id"], "items": list(p.candidate.synthetic_used)}
                                                                                  for p in run.pis if p.candidate.synthetic_used]})))
    files.append(_dump(out / "assumptions_log.json", _plain({"pi_writer": ASSUMPTIONS,
                                                              "unknown_fields_added": {p.placement["file_id"]: p.placement["writer"]["unknown"]
                                                                                       for p in run.pis if p.placement["writer"]["unknown"]}})))
    src = pd.DataFrame(ctx.data_bundle.get("files", []), columns=["path", "sha256"])
    src.to_csv(out / "sources_log.csv", index=False, encoding="utf-8")       # relative paths only (DataBundle.rel)
    files.append(out / "sources_log.csv")
    return files


def _dump(p: Path, obj) -> Path:
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    return p


ASSUMPTIONS = [
    "Kept positions = CI lots scaled by the share the book keeps (units and basis scale with value).",
    "Buys go to real accounts by the safe placement (D6, owner rules P3); no dollar crosses owners.",
    "OQ1 (pending): buys placed in an account that cannot hold funds (bank deposit) move to the largest fund-capable account "
    "of the same owner and tax pot; flagged on the PI.",
    "Tax and cost are paid inside the portfolio (owner decision 14 Nov 2026): the record's total must change by exactly cash "
    "for taxes - tax - cost (within $1) or the PI is not written (wealth_check_failed); only then the reconciliation "
    "tolerance is set to |difference|, explained in the provenance of /wealth_reconciliation/tolerance.",
    "Round trip: positions read back through step 1 must match the book per (instrument, tax pot) and the placed book per "
    "(instrument, real account), each within $1.",
    "A buy into a held security sets that holding's purchased_within_30_days (the schema has no lot-level flag; the engine "
    "reads it as the IRC 1091 look-back for the security, so it covers the older lots too).",
    "An advisory fee paid from an account emptied by the transition is then paid from the account itself (rules.py: the "
    "paying account must exist); noted on the PI.",
    "The proposed advisory fee is not written into the record (CI_SCHEMA.md: a backend assumption).",
    "New holdings: product master (name, kind, sleeve, expense ratio, yield), last price on or before the valuation date, SEC "
    "12b-1 / front load, CostModel selling costs; employer-plan holdings leave selling costs null (generator rule).",
    "OQ3 (pending): settlement cash (CASH_SWEEP) is written as a ticker-less money-market sweep on the T-bill proxy (SYNTHETIC).",
    "OQ4 (pending): income character shares from the master's 12-month split (short gains as ordinary, muni income tax-exempt).",
    "Q-O3 (owner, 16 Nov): a new fund with no such split gets income character, qof / k1 / collectible = False and foreign tax 0 "
    "(US sleeves; unknown for international sleeves) from its sleeve (pi_writer.SLEEVE_CHARACTER), character_source "
    "'assumption', listed as SYNTHETIC in synthetic_used.json; a sleeve not in the rule (gold, silver, commodities, crypto, "
    "multi-asset, target-date) stays unknown.",
    "Q-O1 (owner, 16 Nov): the gross return is weighted like the net return (after-tax value, tax-deferred dollars at kappa).",
    "OQ5 (pending): a fund in the FinanceDatabase ETF list is an etf, else a mutual fund (money-market by the cash sleeve + name).",
    "Accounts emptied by the transition are left out of the record (the schema needs holdings).",
    "Lineage has no CI schema field: it is in each PI's _actions.json.",
]
