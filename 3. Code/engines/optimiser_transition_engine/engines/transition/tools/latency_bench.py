"""LATENCY of pricing MANY weight vectors for one client: all-exact against cost_many (FAST for the grid, exact for the shortlist).   python tools/latency_bench.py [CLIENTS=16] [PIS=30] [SHORTLIST=5] [SEED0=20000] [WORKERS=0]

Clients are the saved generated cases of the dashboard (results/dashboard/cases); the PIs are random portfolios built from each client's own holdings plus new products from the cost book (no typed
product). Reports, per client and in total: seconds for all-exact, for FAST alone, for cost_many; the cheapest portfolio found by each and the cost difference. Single process, nothing else running."""
import json
import os
import random
import statistics
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ENGINE)
sys.path.insert(0, os.path.join(ENGINE, "src"))
warnings.filterwarnings("ignore")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 16
    k = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    sl = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    seed0 = int(sys.argv[4]) if len(sys.argv) > 4 else 20000
    workers = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    from dashboard import runner
    from transition.engine import cost, cost_many, prepare
    from transition.model import Config
    T = runner.tables()
    rows, done = [], 0
    for seed in range(seed0, seed0 + 400):
        path = os.path.join(ENGINE, "results", "dashboard", "cases", "v2.1-%d.json" % seed)
        if not os.path.exists(path) or done >= n:
            continue
        c = json.load(open(path, encoding="utf-8"))
        from transition.legacy_ci import upgrade_ci                       # saved cases are of the earlier CI schema
        prep = prepare(upgrade_ci(c["ci"]), c["persona"], [], Config(merge_search=os.environ.get("LPL_MERGE", "1") == "1", auto_ban=os.environ.get("LPL_AUTOBAN", "1") == "1"), tables=T)
        if prep.error:
            continue
        have = {}
        for l in prep.state.lots:
            have[l.sym] = have.get(l.sym, 0.0) + l.v
        if len(have) < 2:
            continue
        rng = random.Random(seed)
        pis = []
        for _ in range(k):
            w, _p = runner.matrix_weights(dict(have), rng, rng.random(), rng.choice(["as_is", "overweight", "underweight", "mixed"]), rng.choice([0, 1, 2, 4, 6, 10]), rng.choice([0.0, 0.05, 0.1]), runner.universe())
            pis.append({"weights": w})
        t = time.perf_counter()
        ex = [cost(prep, pi, bands=False) for pi in pis]
        t_ex = time.perf_counter() - t
        fast_prep = prepare(upgrade_ci(c["ci"]), c["persona"], [], Config(milp=False, merge_search=os.environ.get("LPL_MERGE", "1") == "1", auto_ban=os.environ.get("LPL_AUTOBAN", "1") == "1"), tables=T)
        t = time.perf_counter()
        fa = [cost(fast_prep, pi, bands=False) for pi in pis]
        t_fast = time.perf_counter() - t
        t = time.perf_counter()
        cm, st = cost_many(prep, pis, shortlist=sl)
        t_cm = time.perf_counter() - t
        t_cmw = None
        if workers:
            t = time.perf_counter()
            cmw, stw = cost_many(prep, pis, shortlist=sl, workers=workers)
            t_cmw = time.perf_counter() - t
        ok_ex = [r["grand_total_cost"] for r in ex if r["status"] == "ok"]
        if not ok_ex:
            continue
        best_exact = min(ok_ex)
        best_cm = min(r["grand_total_cost"] for r in cm if r["status"] == "ok")
        rows.append({"seed": seed, "products": statistics.median(len(pi["weights"]) for pi in pis), "t_exact": t_ex, "t_fast": t_fast, "t_cm": t_cm, "best_exact": best_exact, "best_cm": best_cm,
                     "same_best": abs(best_exact - best_cm) <= 1.0, "gap": best_cm - best_exact, "max_call_exact": max(r.get("seconds", 0.0) for r in ex), "t_cmw": t_cmw})
        done += 1
        print("client %d: %d PIs, exact %.1fs, FAST %.1fs, cost_many %.1fs%s | best %.2f vs %.2f" % (seed, k, t_ex, t_fast, t_cm, (", cost_many x%d workers %.1fs" % (workers, t_cmw)) if t_cmw else "", best_exact, best_cm), flush=True)
    if rows:
        te, tf, tc = (sum(r[x] for r in rows) for x in ("t_exact", "t_fast", "t_cm"))
        print("TOTAL %d clients x %d PIs: all exact %.1fs | FAST only %.1fs | cost_many (shortlist %d) %.1fs  -> %.1fx faster than all-exact" % (len(rows), k, te, tf, sl, tc, te / max(tc, 1e-9)))
        if workers:
            tw = sum(r["t_cmw"] for r in rows)
            print("cost_many with %d workers: %.1fs in total -> %.1fx faster than all-exact serial, %.1fx faster than serial cost_many" % (workers, tw, te / max(tw, 1e-9), tc / max(tw, 1e-9)))
        print("per PI: exact %.0f ms | FAST %.0f ms | cost_many %.0f ms; slowest single exact call %.1fs" % (1000 * te / (len(rows) * k), 1000 * tf / (len(rows) * k), 1000 * tc / (len(rows) * k), max(r["max_call_exact"] for r in rows)))
        print("the cheapest portfolio found by cost_many costs the same as the cheapest by all-exact (within $1) on %d of %d clients; largest gap $%.2f; total gap $%.2f" % (sum(r["same_best"] for r in rows), len(rows), max(r["gap"] for r in rows), sum(r["gap"] for r in rows)))


if __name__ == "__main__":
    main()
