"""Run the optimiser-interface cases (tests/gateway_cases.py) and write results/dashboard/gateway_cases.json for the dashboard's Testing tab.
    python tools/run_gateway_cases.py [--only ID,ID] [--skip-slow]
Exit code 0 = every case passed."""
import json
import os
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def main():
    import gateway_cases as GC
    from transition import gateway
    only = None
    if "--only" in sys.argv:
        only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
    skip_slow = "--skip-slow" in sys.argv
    cases = [c for c in GC.REGISTRY if (not only or c.id in only) and not (skip_slow and "slow" in c.tags)]
    t0 = time.time()
    rows = []
    for c in cases:
        r = GC.run_case(c)
        rows.append(r)
        print("%-7s %-4s %-60s %5.1fs %s" % (r["id"], "ok" if r["ok"] else "FAIL", r["title"][:60], r["seconds"], "" if r["ok"] else [x["text"] for x in r["checks"] if not x["ok"]][:2]), flush=True)
    out = {"built_at": time.strftime("%Y-%m-%d %H:%M:%S"), "api_version": gateway.API_VERSION, "n_cases": len(rows), "n_ok": sum(1 for r in rows if r["ok"]), "seconds": round(time.time() - t0, 1),
           "groups": sorted({r["group"] for r in rows}), "cases": rows, "codes": gateway.CODES}
    if not only:
        d = os.path.join(ENGINE, "results", "dashboard")
        os.makedirs(d, exist_ok=True)
        json.dump(out, open(os.path.join(d, "gateway_cases.json"), "w", encoding="utf-8"), indent=1)
    print("\n%d of %d cases pass (%.0f s)" % (out["n_ok"], out["n_cases"], out["seconds"]))
    sys.exit(0 if out["n_ok"] == out["n_cases"] else 1)


if __name__ == "__main__":
    main()
