"""Hunt for solver misses on FRESH seeded structure cases (tests/catalogue.py: structure_case), outside the catalogue's own 120 seeds.
    python tools/hunt_misses.py [N=300] [START=1000] [OUT=results/hunt_misses.json]

For each seed: price with the DEFAULT engine, then (a) price 12-13 alternative feasible plans the same way (a cheaper one is a miss), (b) re-solve in maximum-accuracy mode (a cheaper answer is a miss of the
default), (c) audit the maximum-accuracy answer too, (d) count 'round trips' (a product both sold and bought) and tiny trades that pay a fixed charge. Reports the counts: that, not a claim of
optimality, is the evidence about misses."""
import json
import os
import random
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), ENGINE, os.path.join(ENGINE, "tests")):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(ENGINE, "results", "hunt_misses.json")
    import catalogue as C
    from dashboard import live, runner
    from transition.engine import cost, prepare
    from transition.model import Config, max_accuracy
    from transition.verify import verify
    T = runner.tables()
    rows, t0 = [], time.time()
    for k in range(n):
        seed = start + k
        row = {"seed": seed}
        try:
            s = C.structure_case(seed)
            prep = prepare(s.ci, s.persona, s.moves, Config(), tables=T)
            if prep.error:
                row["status"] = "refused"
                rows.append(row)
                continue
            t1 = time.time()
            r = cost(prep, s.weights, bands=False)
            row["seconds"] = round(time.time() - t1, 2)
            row["status"] = r["status"]
            if r["status"] != "ok":
                rows.append(row)
                continue
            row["cost"] = round(r["grand_total_cost"], 2)
            o = live.oracle(prep, s.weights, r, random.Random(seed), k=12)
            row["alt_tried"], row["alt_beaten"], row["alt_gap"] = o["tried"], o["beaten"], o["worst_gap"]
            v = verify(prep, s.weights, r)
            row["verified"] = v["ok"]
            sells = {(k_.split("L")[0]): 1 for k_ in (r["plan"].get("sells") or {})}
            sold_products = {l: 1 for l in ()}
            buys = [c for c, usd in (r["plan"].get("buys") or {}).items() if usd > 0.005]
            bought_products = {c.split("/", 1)[1] for c in buys}
            from transition.model import with_pi
            P = with_pi(prep.state, s.weights)
            lots = {l.lid: l for l in P.lots}
            sold_products = {lots[k_].sym for k_ in (r["plan"].get("sells") or {}) if k_ in lots}
            row["round_trip_products"] = sorted(sold_products & bought_products)
            row["tiny_trades"] = sum(1 for k_, usd in (r["plan"].get("sells") or {}).items() if usd < 500) + sum(1 for c, usd in (r["plan"].get("buys") or {}).items() if 0.005 < usd < 500)
            t2 = time.time()
            r2 = cost(prepare(s.ci, s.persona, s.moves, max_accuracy(), tables=T), s.weights, bands=False)
            row["max_seconds"] = round(time.time() - t2, 2)
            if r2["status"] == "ok":
                row["max_cost"] = round(r2["grand_total_cost"], 2)
                row["default_gap"] = round(r["grand_total_cost"] - r2["grand_total_cost"], 2)
                o2 = live.oracle(prepare(s.ci, s.persona, s.moves, max_accuracy(), tables=T), s.weights, r2, random.Random(seed + 1), k=12)
                row["max_alt_beaten"], row["max_alt_gap"] = o2["beaten"], o2["worst_gap"]
        except Exception as e:
            row["error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
        rows.append(row)
        if (k + 1) % 25 == 0:
            print("%d/%d, %.0f s" % (k + 1, n, time.time() - t0), flush=True)
            json.dump(rows, open(out, "w"))
    json.dump(rows, open(out, "w"))
    ok = [r for r in rows if r.get("status") == "ok"]
    print("seeds %d..%d: %d priced, %d refused, %d errors" % (start, start + n - 1, len(ok), sum(1 for r in rows if r.get("status") == "refused"), sum(1 for r in rows if "error" in r)))
    print("default answer beaten by a feasible alternative plan: %d (largest $%.2f)" % (sum(1 for r in ok if r.get("alt_beaten")), max([r.get("alt_gap", 0) for r in ok] or [0])))
    print("default answer dearer than the maximum-accuracy answer by > $0.50: %d (largest $%.2f, total $%.2f)" % (sum(1 for r in ok if (r.get("default_gap") or 0) > 0.5), max([r.get("default_gap") or 0 for r in ok] or [0]), sum(max(r.get("default_gap") or 0, 0) for r in ok)))
    print("MAXIMUM-ACCURACY answer beaten by a feasible alternative: %d" % sum(1 for r in ok if r.get("max_alt_beaten")))
    print("plans with a product both sold and bought: %d; plans with a trade under $500: %d; verification failures: %d" % (sum(1 for r in ok if r.get("round_trip_products")), sum(1 for r in ok if r.get("tiny_trades")), sum(1 for r in ok if r.get("verified") is False)))
    print("mean seconds default %.2f, maximum accuracy %.2f" % (sum(r.get("seconds", 0) for r in ok) / max(len(ok), 1), sum(r.get("max_seconds", 0) for r in ok) / max(len(ok), 1)))


if __name__ == "__main__":
    main()
