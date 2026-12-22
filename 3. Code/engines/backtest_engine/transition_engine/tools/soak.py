"""SOAK TEST: many fresh random clients through the live path (dashboard/live.py), every audit on, every failure recorded with its seed so it can be replayed.

    python tools/soak.py [N=200] [WORKERS=4] [START_SEED=3000000] [VERSION=mixed|2.1|2.0] [OUT=results/soak.jsonl]

Per client: generator ( /) -> up to 4 generator PIs + 1 random PI -> prepare / cost with the stage events -> audits: the evaluator's checks, an independent re-price of spread and trade
charges from the raw cost CSV, the minimum check against alternative feasible plans, FAST against exact, and a repeat. A FAILURE is any of: an exception; a status other than ok (a CI with
nothing movable is counted separately); a failed check; an independent mismatch; a feasible alternative plan cheaper than the engine's; a repeat that differs by more than $0.50; an exact call
over 30 s. Each client runs in its own subprocess (a death or a hang is recorded, not fatal); workers default to 4 (the machine has been killed for memory with more)."""
import json
import os
import random
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ENGINE)
warnings.filterwarnings("ignore")


def one(job):
    seed, version = job
    from dashboard import live
    run = live.Run("soak%d" % seed, {})
    t = time.time()
    live.execute(run, {"seed": seed, "version": version, "n_pi": 4, "audit": True, "bands": False, "mode": "exact"})
    ev = run.events
    out = {"seed": seed, "version": version, "wall": round(time.time() - t, 2), "n_events": len(ev), "failures": [], "notes": [], "pis": 0, "ok": 0, "max_pi_seconds": 0.0, "moves": {}}
    for e in ev:
        d, k, st = e["data"], e["kind"], e["stage"]
        if k == "error":
            out["failures"].append({"kind": "exception", "msg": d.get("message")})
        elif k == "result" and st == "intake":
            out["notes"].append("nothing movable / intake refused: " + str(d.get("reason"))[:80])
        elif k == "result":
            out["pis"] += 1
            for mt in d.get("move_types") or d.get("moves_applied") or []:                       # which moves the audited PIs carried (D113: the purchases are counted)
                out["moves"][mt] = out["moves"].get(mt, 0) + 1
            if d.get("status") == "ok":
                out["ok"] += 1
                out["max_pi_seconds"] = max(out["max_pi_seconds"], d.get("seconds") or 0.0)
                if (d.get("seconds") or 0) > 30:
                    out["failures"].append({"kind": "slow", "pi": e["pi"], "seconds": d["seconds"]})
                if not all(d.get("checks", {}).values()):
                    out["failures"].append({"kind": "check_failed", "pi": e["pi"], "checks": [c for c, v in d["checks"].items() if not v]})
                if d.get("time_limit_hits"):
                    out["notes"].append("time limit hit on PI %s" % e["pi"])
                if not d.get("polished"):
                    out["notes"].append("unpolished PI %s" % e["pi"])
            elif d.get("premium_limit"):                                          # an annuity premium the account cannot fund (with the other moves' tax): a legitimate 'infeasible', shown with the share that IS fundable
                out["notes"].append("premium not fundable on PI %s: %s" % (e["pi"], d["premium_limit"]))
            else:
                out["failures"].append({"kind": "not_ok", "pi": e["pi"], "status": d.get("status"), "reason": str(d.get("reason"))[:200]})
        elif k == "audit":
            if st == "verify" and not d.get("ok"):
                out["failures"].append({"kind": "verification", "pi": e["pi"], "checks": [c["id"] for c in d.get("checks", []) if not c["ok"]]})
            elif st == "independent" and not d.get("ok"):
                out["failures"].append({"kind": "independent_reprice", "pi": e["pi"], "data": d})
            elif st == "oracle":
                if d.get("beaten"):
                    out["failures"].append({"kind": "beaten_by_alternative", "pi": e["pi"], "gap": d.get("worst_gap"), "tried": d.get("tried")})
                elif d.get("inconclusive"):
                    out["notes"].append("oracle inconclusive PI %s" % e["pi"])
            elif st == "repeat" and not d.get("ok"):
                out["failures"].append({"kind": "repeat_differs", "pi": e["pi"], "first": d.get("first"), "second": d.get("second")})
            elif st == "fast" and not d.get("ok"):
                out["failures"].append({"kind": "fast_not_ok", "pi": e["pi"]})
    return out


def run_isolated(job, timeout=900):
    """one client in its OWN process: a crash, a kill for memory or a hang becomes a recorded failure with the seed, and never ends the run"""
    import subprocess
    seed, version = job
    try:
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--one", str(seed), version], capture_output=True, text=True, timeout=timeout)
        lines = [l for l in p.stdout.splitlines() if l.startswith("{")]
        if p.returncode == 0 and lines:
            return json.loads(lines[-1])
        return {"seed": seed, "version": version, "wall": 0, "n_events": 0, "pis": 0, "ok": 0, "max_pi_seconds": 0.0, "notes": [], "failures": [{"kind": "process_died", "rc": p.returncode, "stderr": p.stderr.strip()[-200:]}]}
    except subprocess.TimeoutExpired:
        return {"seed": seed, "version": version, "wall": timeout, "n_events": 0, "pis": 0, "ok": 0, "max_pi_seconds": 0.0, "notes": [], "failures": [{"kind": "timeout", "seconds": timeout}]}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--one":
        print(json.dumps(one((int(sys.argv[2]), sys.argv[3]))))
        return
    from concurrent.futures import ThreadPoolExecutor
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 3_000_000
    ver = sys.argv[4] if len(sys.argv) > 4 else "mixed"
    out = sys.argv[5] if len(sys.argv) > 5 else os.path.join(ENGINE, "results", "soak.jsonl")
    rng = random.Random(start)
    jobs = [(start + i, ("2.1" if rng.random() < 0.75 else "2.0") if ver == "mixed" else ver) for i in range(n)]
    t0 = time.time()
    done = fails = pis = ok = 0
    moves = {}
    slow = 0.0
    with open(out, "w", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=workers) as ex:
        for res in ex.map(run_isolated, jobs):
            f.write(json.dumps(res) + "\n")
            f.flush()
            done += 1
            pis += res["pis"]
            ok += res["ok"]
            for mt, c in (res.get("moves") or {}).items():
                moves[mt] = moves.get(mt, 0) + c
            slow = max(slow, res["max_pi_seconds"])
            if res["failures"]:
                fails += 1
                print("FAIL seed %d (V%s): %s" % (res["seed"], res["version"], [(x["kind"], x.get("reason") or x.get("checks") or x.get("msg") or x.get("gap")) for x in res["failures"]][:3]), flush=True)
            if done % 20 == 0:
                print("%d clients, %d PIs priced ok of %d, %d clients with a failure, slowest PI %.1f s, %.0f s" % (done, ok, pis, fails, slow, time.time() - t0), flush=True)
    print("done: %d clients, %d PIs (%d ok), %d clients with a failure, %.0f s; moves in the priced PIs: %s" % (done, pis, ok, fails, time.time() - t0, moves or "none"))


if __name__ == "__main__":
    main()
