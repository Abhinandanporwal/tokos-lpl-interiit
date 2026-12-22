"""Re-price ONE stored case with the current engine. Runs in its OWN process (the server starts it with a timeout), so a hang, a crash or an out-of-memory in the native solver cannot take the dashboard down.
    python dashboard/reprice.py DATA_DIR '{"id":..., "annuity": "keep", "mode": "exact", "moves": true, "bands": false}'   -> one JSON line: {"code": 200, "out": {...}}"""
import json
import os
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), ENGINE):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def run(data, body):
    from transition.engine import cost, prepare, surrenderable_annuities
    from transition.model import Config
    rid = body.get("id")
    case_id = rid.rsplit("-gen", 1)[0] if "-gen" in rid else rid.rsplit("-mx", 1)[0]
    path = os.path.join(data, "cases", case_id + ".json")
    if not os.path.exists(path):
        return 404, {"error": "the stored case for this row is missing"}
    case = json.load(open(path, encoding="utf-8"))
    pi = next((p for p in case.get("pis", []) if p["row_id"] == rid), None)
    if pi is None:
        return 404, {"error": "unknown id"}
    mode, ann = body.get("mode", "exact"), body.get("annuity", "keep")
    if mode not in ("exact", "fast") or ann not in ("keep", "surrender_all"):
        return 400, {"error": "mode must be exact|fast and annuity keep|surrender_all"}
    moves = pi["moves"] if body.get("moves", True) else []
    t0 = time.perf_counter()
    from transition.legacy_ci import upgrade_ci                          # a saved case is of the earlier CI schema
    prep = prepare(upgrade_ci(case["ci"]), case["persona"], moves, Config(milp=(mode == "exact")))
    if prep.error:
        return 200, {"status": "not_priced", "reason": str(prep.error.get("infeasible_reason")), "move_errors": prep.error.get("move_errors", [])}
    r = cost(prep, pi["weights"], annuity=ann, bands=bool(body.get("bands")), record=False)
    secs = time.perf_counter() - t0
    if r["status"] != "ok":
        return 200, {"status": r["status"], "reason": r.get("infeasible_reason"), "seconds": round(secs, 3)}
    pl = r["plan"]
    st = pl.get("solver_stats") or {}
    cats = {}
    for k, v in (r.get("by_category") or {}).items():
        cats[k] = cats.get(k, 0.0) + v
    for x in (r.get("moves") or {}).get("ledger", []):
        cats[x["category"]] = cats.get(x["category"], 0.0) + x["amount_usd"]
    out = {"status": "ok", "seconds": round(secs, 3), "grand_total_cost": r["grand_total_cost"], "weights_stage_cost": r["total_one_off_cost"], "moves_cost": r["moves_cost"], "cost_pct_of_base": 100 * r["cost_pct_of_base"],
           "net_value_after_costs": r["net_value_after_costs"], "categories": {k: round(v, 2) for k, v in cats.items() if abs(v) > 0.005}, "checks": {k: v for k, v in r["checks"].items() if isinstance(v, bool)},
           "flags": (r.get("flags") or [])[:60], "n_flags": len(r.get("flags") or []), "polished": bool(pl.get("polished")), "time_limit_hits": st.get("time_limit_hits", 0), "candidate": pl.get("candidate"),
           "sells": sorted(({"lot": k, "usd": v} for k, v in (pl.get("sells") or {}).items()), key=lambda x: -x["usd"])[:30], "buys": sorted(({"cell": k, "usd": v} for k, v in (pl.get("buys") or {}).items()), key=lambda x: -x["usd"])[:30],
           "tax_paid_from": {k: round(v, 2) for k, v in ((pl.get("funding") or {}).get("accounts") or {}).items() if v > 0.005}, "pretax_distribution": pl.get("pretax_distribution"),
           "annuity": ann, "mode": mode, "moves_used": [m["type"] for m in moves], "surrenderable_annuities": surrenderable_annuities(prep), "roth_order": r.get("roth_order")}
    if body.get("bands") and r.get("band_grand_range"):
        out["band"] = {"range": r["band_grand_range"], "flips": r.get("plan_flips_across_band"), "drivers": r.get("band_drivers")}
    return 200, out


if __name__ == "__main__":
    code, out = run(sys.argv[1], json.loads(sys.argv[2]))
    print(json.dumps({"code": code, "out": out}, default=str))
