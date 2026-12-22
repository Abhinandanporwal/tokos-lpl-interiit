"""ROUTE REPORT (D-051): the minimum-cost way to switch, for the dashboard, for the BEST PI ONLY (the user, 20 Nov: not for every PI, that would cost latency).

The pipeline already prices every candidate PI with the cheap `summary` detail and prices only the chosen one once more with `detail: full` (integrated.py, `row["best_plan"]` = plan + ledger + flags).  So this report adds NO pricing call: it reads that stored plan
and the CI and turns it into steps a person can read: which lots to sell in which account (with the gain and the holding period), what to buy where, where the tax is paid from, the cost by category, and why it is the cheapest plan found (the solver's own statistics).

    from route_report import route_report
    rep = route_report(ci, row)            # row = one pipeline result row with best_plan; returns a JSON-ready dict
    python pipeline/route_report.py ROWS.jsonl --client CL060 [--clients-dir DIR]

Optional `alternative_routes(ci, persona, pi,...)` prices a FEW named variants (annuity kept versus surrendered) for the best PI only; it is never run by default."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CL = ROOT.parent / "CLIENTS_100_2026-11-16"


def _lot_index(ci: dict) -> dict:
    idx = {}
    for acc in ci.get("accounts", []):
        for h in acc.get("holdings", []):
            for lot in h.get("lots") or []:
                idx[lot.get("lot_id")] = {"account_id": acc.get("account_id"), "account_type": acc.get("account_type"), "tax_bucket": acc.get("tax_bucket"), "holding_id": h.get("holding_id"),
                                          "ticker": h.get("ticker") or h.get("symbol") or h.get("data_domain") or h.get("holding_id"), "holding_id": h.get("holding_id"), "exposure_class": h.get("exposure_class"), "lot": lot}
    return idx


def route_report(ci: dict, row: dict) -> dict:
    bp = (row or {}).get("best_plan") or {}
    plan, ledger = bp.get("plan"), bp.get("ledger") or []
    choice = (row or {}).get("choice") or {}
    if not plan:
        return {"status": "no_plan", "reason": "keep the CI: nothing is traded" if choice.get("best") == "CI (keep)" else "no priced plan stored for this client", "choice": choice.get("best")}
    lots = _lot_index(ci)
    cats: dict = {}
    for e in ledger:
        cats[e.get("category")] = round(cats.get(e.get("category"), 0.0) + float(e.get("amount_usd") or 0.0), 2)
    steps_sell = []
    for lot_id, dollars in sorted((plan.get("sells") or {}).items()):
        m = lots.get(lot_id) or {}
        lot = m.get("lot") or {}
        mv, basis = lot.get("market_value"), lot.get("basis_total")
        share = (dollars / mv) if mv else None
        gain = (dollars - (basis or 0.0) * share) if (share is not None and basis is not None) else None
        related = [e for e in ledger if str(e.get("scope", "")).endswith("/" + str(lot_id)) or e.get("scope") == lot_id]
        steps_sell.append({"lot_id": lot_id, "account": m.get("account_id"), "account_type": m.get("account_type"), "tax_bucket": m.get("tax_bucket"), "holding": m.get("ticker"), "holding_id": m.get("holding_id"), "asset_class": m.get("exposure_class"),
                           "dollars": round(dollars, 2), "share_of_lot": None if share is None else round(share, 4), "realised_gain_estimate": None if gain is None else round(gain, 2), "gain_note": "tax-deferred or tax-free account: no gain is taxed on the sale" if m.get("tax_bucket") in ("tax_deferred", "tax_free") else None,
                           "acquired": lot.get("acquisition_date"), "cost_items": [{"category": e.get("category"), "usd": e.get("amount_usd"), "rule": e.get("rule_id"), "basis": e.get("basis")} for e in related]})
    steps_buy = [{"account": k.split("/")[0], "holding": k.split("/", 1)[1] if "/" in k else k, "dollars": round(v, 2)} for k, v in sorted((plan.get("buys") or {}).items())]
    stats = plan.get("solver_stats") or {}
    cats = {k: v for k, v in cats.items() if v}                       # a zero line (for example a flag row) is not a cost
    total = round(sum(cats.values()), 2)
    return {"status": "ok", "choice": choice.get("best"), "basis": "2026 law, today's costs, one action per transaction on the valuation date (transition engine)",
            "total_cost_usd": total, "cost_by_category_usd": cats,
            "sell": steps_sell, "buy": steps_buy, "annuity_exit": plan.get("annuity_exit") or {}, "tax_paid_from": plan.get("funding") or {}, "fee_paid_from": plan.get("fee_paid_from") or {},
            "why_minimum": {"method": "mixed-integer program over lots and accounts (HiGHS) minimising tax + trading costs + fees for the chosen target weights", "solver_calls": stats.get("milp_calls"),
                            "time_limit_hits": stats.get("time_limit_hits"), "polished": plan.get("polished"),
                            "reading": "the cheapest plan found for THESE target weights" + ("; a solve hit its time limit, so the plan can differ by about a dollar between runs" if stats.get("time_limit_hits") else "; no time limit was hit")},
            "assumptions_and_flags": [str(f)[:200] for f in (bp.get("flags") or [])][:12],
            "note": "negative cost = tax saving from selling losses, not free money; the extra yearly Medicare premium from the move income (IRMAA) is reported separately by the transition engine"}


def alternative_routes(ci: dict, persona: dict, pi: dict, variants=("keep", "surrender_all")) -> list:
    """Prices the best PI under a few named annuity branches (the engine's `annuity` option) and returns their total costs.  Best PI only, never by default (each call is about 1 to 12 seconds)."""
    sys.path[:0] = [str(ROOT / "engines" / "transition" / "src")]
    from transition.gateway import price, describe
    d = describe({"ci": ci})
    if not (d.get("surrenderable_annuities") or []):
        return [{"variant": "keep", "note": "the client holds no surrenderable annuity: one route only"}]
    out = []
    for v in variants:
        ans = price({"request_id": "alt-" + v, "ci": ci, "persona": persona, "pi": pi, "options": {"mode": "exact", "detail": "summary", "annuity": v}})
        res = ((ans.get("results") or [{}])[0].get("result") or {}).get("summary") or {}
        out.append({"variant": v, "grand_total_cost": res.get("grand_total_cost"), "value_incl_kept_annuities": res.get("value_incl_kept_annuities"), "note": "compare on value_incl_kept_annuities, not on cost alone"})
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("--client", required=True)
    ap.add_argument("--clients-dir", default="")
    a = ap.parse_args()
    row = None
    for line in open(a.rows, encoding="utf-8"):
        try:
            r = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        if r.get("kind") == "client" and r["client"].rsplit("__", 1)[0] == a.client and r.get("best_plan"):
            row = r
            break
    if row is None:
        raise SystemExit("no row with a best_plan for " + a.client)
    ci = json.load(open((CL / "ci" / f"{a.client}_ci.json") if a.client.startswith("CL") else Path(a.clients_dir) / "c" / f"{a.client}.json", encoding="utf-8"))
    print(json.dumps(route_report(ci, row), indent=1)[:5000])
