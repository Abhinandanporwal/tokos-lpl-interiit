"""Speed of one call, measured in ONE quiet process over the seeded cases (not inside the 16-worker pool, whose per-call seconds include core contention).
Usage: python tests/profile_speed.py [N=300] [FAST]   -> prints median / p90 / max of prepare (with and without intake validation) and of cost (bands off, record off and on).
Not a unit test (the name does not match `unittest discover`)."""
import os, random, statistics, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src")); sys.path.insert(0, HERE)
import gen
from transition.engine import prepare, cost
from transition.model import Config

def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    fast = "FAST" in sys.argv[2:]
    T = prepare()
    rows = []
    for seed in range(1000, 1000 + n):
        ci, pi, persona = gen.random_case(seed)
        rg = random.Random(seed * 13 + 5)
        pi = gen.random_pi(rg, ci, n=rg.choice([1, 2, 3, 5, 8, 12, 15, 20]))
        moves = []
        for a in ci["accounts"]:
            for h in a["holdings"]:
                if h["product_type"] == "fixed_annuity" and (a["account_facts"]["annuity"] or {}).get("annuitised") is False and a["scope"] == "in_scope":
                    moves.append({"type": "annuity_exchange", "holding_id": h["holding_id"], "product": "GUARDIAN_FTA", "guarantee_years": 5})
            if a["account_type"] == "plan_401k_traditional" and a["account_facts"]["retirement"].get("separation_date"):
                moves.append({"type": "rollover", "account_id": a["account_id"]})
        t0 = time.perf_counter(); pn = prepare(ci, persona, moves, Config(milp=not fast, validate_intake=False), tables=T); t1 = time.perf_counter()
        prep = prepare(ci, persona, moves, Config(milp=not fast), tables=T); t2 = time.perf_counter()
        r = cost(prep, pi, bands=False, record=False); t3 = time.perf_counter()
        r2 = cost(prep, pi, bands=False, record=True); t4 = time.perf_counter()
        rows.append({"ok": r["status"] == "ok", "prep_no_intake": t1 - t0, "prep": t2 - t1, "cost": t3 - t2, "cost_rec": t4 - t3})
    ok = [r for r in rows if r["ok"]]
    print("mode: %s | %d seeds, %d solved" % ("FAST" if fast else "exact", len(rows), len(ok)))
    for k in ("prep_no_intake", "prep", "cost", "cost_rec"):
        xs = [r[k] for r in ok]
        print("%-15s median %.1f ms | p90 %.0f ms | max %.2f s" % (k, 1000 * statistics.median(xs), 1000 * q(xs, 0.9), max(xs)))
    tot = [r["prep"] + r["cost_rec"] for r in ok]
    print("prepare + cost(record=True): median %.1f ms | p90 %.0f ms | max %.2f s" % (1000 * statistics.median(tot), 1000 * q(tot, 0.9), max(tot)))
