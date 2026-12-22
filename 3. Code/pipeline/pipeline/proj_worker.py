"""PROJECTION WORKER (D-052): runs path-chunk tasks of the retirement projection, many workers in parallel (Param: one per core).  A task = (client, chunk): generate `n`  paths (seed = base seed + chunk, same paths for the CI and the PI),
project the CI and the PI with the merged retirement engine, store the per-path vectors.  Chunks of one client are independent blocks of paths; `proj_aggregate.py` joins them.

    python proj_worker.py --engine ENGINE_DIR --data DATA_DIR --tasks tasks.json --out OUT_DIR --claims CLAIMS_DIR --line K --lines N [--seconds S]
DATA_DIR holds <client>.persona.json (0.12.0), <client>.ci.json, <client>.pi.json.  Claims are atomic `mkdir`s, so any number of workers can share the task list."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--claims", required=True)
    ap.add_argument("--line", type=int, default=0)
    ap.add_argument("--lines", type=int, default=1)
    ap.add_argument("--seconds", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=11)
    import gen_fast as GF                    # opt-in  generator options (all off by default: the call below is then exactly the one made before); one task per core: leave them off in a campaign
    GF.add_arguments(ap)
    a = ap.parse_args()
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(a.engine), str(here)]
    import retirement
    from retirement import path_generator as G
    import pi_metrics as M
    tasks = json.load(open(a.tasks, encoding="utf-8"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    claims = Path(a.claims)
    claims.mkdir(parents=True, exist_ok=True)
    data = Path(a.data)
    t_end = time.time() + a.seconds
    start = (len(tasks) * a.line) // max(a.lines, 1)
    order = tasks[start:] + tasks[:start]
    cache = {}
    done = fail = 0
    with open(out / f"rows_{a.line}.jsonl", "a", encoding="utf-8") as f:
        for t in order:
            if time.time() > t_end:
                break
            tid = f"{t['client']}_{t['chunk']}"
            try:
                os.mkdir(claims / tid)
            except FileExistsError:
                continue
            rec = {"client": t["client"], "chunk": t["chunk"], "n": t["n"]}
            t0 = time.time()
            try:
                c = t["client"]
                if c not in cache:
                    cache.clear()
                    cache[c] = tuple(json.load(open(data / f"{c}.{k}.json", encoding="utf-8")) for k in ("persona", "ci", "pi"))
                persona, ci, pi = cache[c]
                scen = GF.scenario_set(G, ci, persona, 100, t["n"], a.seed + int(t["chunk"]), **GF.from_args(a))
                for name, port in (("ci", ci), ("pi", pi)):
                    r = retirement.project(persona, port, {"last_age": 100}, scenario_set=scen)
                    if r.get("status") != "ok":
                        raise RuntimeError(f"{name}: {r.get('status')} {str(r.get('reason') or r.get('problems') or r.get('missing'))[:160]}")
                    v = M.vectors(r["path"])
                    rec["depletion_" + name], rec["wealth_" + name], rec["short_" + name], rec["need_" + name] = v["depletion_age"], v["wealth_T"], v["short"], v["need"]
                rec["ok"] = True
                done += 1
            except Exception as e:  # noqa: BLE001
                rec["ok"] = False
                rec["error"] = repr(e)[:300]
                fail += 1
            rec["seconds"] = round(time.time() - t0, 1)
            f.write(json.dumps(rec) + "\n")
            f.flush()
    print(f"line {a.line}: {done} tasks done, {fail} failed", flush=True)


if __name__ == "__main__":
    main()
