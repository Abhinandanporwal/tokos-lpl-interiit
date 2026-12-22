"""Re-price saved dashboard rows with the CURRENT engine, each in its own process with a timeout, and compare with the stored cost:   python tools/check_rows.py [N=100] [WORKERS=3] [TIMEOUT=120]

A row that hangs or crashes the solver is reported (`TIMEOUT` / `DIED`) instead of blocking the run. Reports: the rows whose cost moved, no-tax states separately (they should not move beyond solver
noise), the state-tax shift in taxed states, and any row that did not return."""
import collections
import json
import os
import random
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
NOTAX = ("TX", "FL", "NV", "WY", "SD", "TN", "AK", "WA", "NH")
ONE = """
import json, sys, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, %r); sys.path.insert(0, %r)
from transition.engine import prepare, cost
from transition.model import Config
rid = sys.argv[1]
case = json.load(open(sys.argv[2], encoding="utf-8"))
pi = [p for p in case["pis"] if p["row_id"] == rid][0]
prep = prepare(case["ci"], case["persona"], pi["moves"], Config())
r = cost(prep, pi["weights"], bands=False)
cats = {}
for k, v in (r.get("by_category") or {}).items(): cats[k] = cats.get(k, 0.0) + v
for x in (r.get("moves") or {}).get("ledger", []): cats[x["category"]] = cats.get(x["category"], 0.0) + x["amount_usd"]
print(json.dumps({"status": r["status"], "grand": r.get("grand_total_cost"), "tax_state": cats.get("tax_state", 0.0), "seconds": r.get("seconds")}))
""" % (os.path.join(ENGINE, "src"), ENGINE)


def run(row, timeout):
    case = os.path.join(ENGINE, "results", "dashboard", "cases", row["case_id"] + ".json")
    t = time.time()
    try:
        p = subprocess.run([sys.executable, "-c", ONE, row["row_id"], case], capture_output=True, text=True, timeout=timeout)
        lines = [l for l in p.stdout.splitlines() if l.startswith("{")]
        if p.returncode != 0 or not lines:
            return row, {"died": p.returncode, "stderr": p.stderr[-200:]}, time.time() - t
        return row, json.loads(lines[-1]), time.time() - t
    except subprocess.TimeoutExpired:
        return row, {"timeout": timeout}, time.time() - t


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    timeout = int(sys.argv[3]) if len(sys.argv) > 3 else 120
    rows = [json.loads(l) for l in open(os.path.join(ENGINE, "results", "dashboard", "rows.jsonl"), encoding="utf-8")]
    ok = [r for r in rows if r["status"] == "ok" and r.get("priced_faithfully") and not r.get("n_surrenderable_annuities") and r["secs"] < 600]
    random.Random(5).shuffle(ok)
    sample = [r for r in ok if r["ci_features"].get("state") in NOTAX][: n // 4] + [r for r in ok if r["ci_features"].get("state") not in NOTAX][: n - n // 4]
    out, bad = [], []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for row, res, dt in ex.map(lambda r: run(r, timeout), sample):
            if "status" not in res or res["status"] != "ok":
                bad.append((row["row_id"], res))
                print("NOT RETURNED", row["row_id"], res, "%.0fs" % dt, flush=True)
                continue
            out.append((row["ci_features"].get("state"), row["grand_total_cost"], res["grand"], row["categories"].get("tax_state", 0.0), res["tax_state"], row["row_id"], dt))
    print("re-priced %d of %d in %.0f s; not returned: %d" % (len(out), len(sample), time.time() - t0, len(bad)))
    nt = [o for o in out if o[0] in NOTAX]
    if nt:
        d = [abs(o[2] - o[1]) for o in nt]
        print("no-tax states: %d rows, |new - stored| median $%.2f, max $%.2f (lot search and solver noise can move a few dollars)" % (len(nt), statistics.median(d), max(d)))
    tx = [o for o in out if o[0] not in NOTAX]
    if tx:
        sh = [o[4] - o[3] for o in tx]
        print("taxed states: %d rows; state tax change: median %+.2f, mean %+.2f, min %+.2f, max %+.2f" % (len(tx), statistics.median(sh), statistics.mean(sh), min(sh), max(sh)))
        by = collections.defaultdict(list)
        for o in tx:
            by[o[0]].append(o[4] - o[3])
        print("largest mean shifts by state:", {k: round(statistics.mean(v), 1) for k, v in sorted(by.items(), key=lambda kv: -abs(statistics.mean(kv[1])))[:8]})
        gr = [o[2] - o[1] for o in tx]
        print("grand cost change: median %+.2f, total %+.0f" % (statistics.median(gr), sum(gr)))
    print("slowest row: %.1f s" % max((o[6] for o in out), default=0))


if __name__ == "__main__":
    main()
