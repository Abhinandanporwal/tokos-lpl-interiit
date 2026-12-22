"""LOCAL ROUND on this laptop (the cluster is off limits since the user's pause of 17 Nov ~17:02).

    _venv\\Scripts\\python.exe pipeline\\run_local_round.py --label L1 --clients subset20|all100|CL001,CL002 --workers 4 [--strategies a,b] [--seconds 6000]

Starts N worker processes (pipeline/cluster_worker.py, the same code as on the cluster), waits, collects rows into reports/rounds/<label>/{rows.jsonl,summary.json}, deletes the work files.
Memory: one optimiser process is about 1.15 GB, the transition child up to ~2 GB more at its peak -> at most 4 workers on a 16 GB machine that also runs other things.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = ROOT.parent
DATA = Path(__import__("os").environ["LPL_DATAROOT"]) if __import__("os").environ.get("LPL_DATAROOT") else PROJECT / "INTEGRATION_2026-11-17" / "data" / "unzipped"      # D-042: LPL_DATAROOT points at a versioned data copy (for example the one truncated at Oct 2024)
CL = PROJECT / "CLIENTS_100_2026-11-16"


def pick_subset(n=20):
    """a spread of clients: for every (risk direction x filing status) one client, then the extremes of wealth / holdings / accounts"""
    import pandas as pd
    df = pd.read_csv(CL / "clients_overview.csv")
    chosen = []
    for _, g in df.groupby(["risk_direction", "filing_status"]):
        g = g.sort_values("holdings")
        chosen.append(g.iloc[len(g) // 2]["client"])
    for col in ("investable_wealth", "holdings", "accounts", "age_primary", "max_tolerable_loss"):
        s = df.sort_values(col)
        for cid in (s.iloc[0]["client"], s.iloc[-1]["client"]):
            if cid not in chosen:
                chosen.append(cid)
    for cid in df["client"]:
        if len(chosen) >= n:
            break
        if cid not in chosen:
            chosen.append(cid)
    return chosen[:n]


def client_ids(spec):
    if spec.startswith("@"):
        return [c["id"] for c in json.load(open(spec[1:], encoding="utf-8"))]
    if spec == "all100":
        return [f"CL{n:03d}" for n in range(1, 101)]
    if spec.startswith("subset"):
        return pick_subset(int(spec[6:] or 20))
    return spec.split(",")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--clients", default="subset20")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seconds", type=int, default=6000)
    ap.add_argument("--strategies", default="")
    ap.add_argument("--config", default="")
    ap.add_argument("--synth", default="")
    ap.add_argument("--tax-model", default="old", choices=["old", "transition", "both"])
    ap.add_argument("--feedback", default="off", choices=["off", "on"])
    ap.add_argument("--resume", action="store_true", help="keep the run folder of this label and solve only the clients without a row yet")
    a = ap.parse_args(argv)
    ids = client_ids(a.clients)
    run = ROOT / "loop" / f"_local_{a.label}"
    if run.exists() and not a.resume:
        shutil.rmtree(run)
    run.mkdir(parents=True, exist_ok=True)
    if a.clients.startswith("@"):
        lst = [{"id": c["id"], "persona": c["persona_path"], "ci": c["ci_path"]} for c in json.load(open(a.clients[1:], encoding="utf-8"))]
    else:
        lst = [{"id": i, "persona": str(CL / "personas" / f"{i}.json"), "ci": str(CL / "ci" / f"{i}_ci.json")} for i in ids]
    json.dump(lst, open(run / "list.json", "w", encoding="utf-8"))
    n = min(a.workers, len(ids))
    print(f"{len(ids)} clients on {n} local workers: {','.join(ids)}", flush=True)
    py = sys.executable
    procs = []
    t0 = time.time()
    for k in range(n):
        cmd = [py, str(HERE / "cluster_worker.py"), "--line", str(k), "--lines", str(n), "--seconds", str(a.seconds), "--clients", str(run / "list.json"),
               "--out", str(run / "out"), "--dataroot", str(DATA), "--work", str(run / "work")]
        if a.strategies:
            cmd += ["--strategies", a.strategies]
        if a.config:
            cmd += ["--config", a.config]
        if a.synth:
            cmd += ["--synth", a.synth]
        cmd += ["--tax-model", a.tax_model, "--feedback", a.feedback]
        log = open(run / f"log_{k}.txt", "w", encoding="utf-8")
        procs.append((subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT)), log))
        time.sleep(20)                                                      # stagger: the market-data step is the memory/disk peak
    for p, log in procs:
        p.wait()
        log.close()
    rows, heads, errs = [], [], {}
    for f in sorted((run / "out").glob("rows_*.jsonl")):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                try:
                    r = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                (heads if r.get("kind") == "worker" else rows).append(r)
    for k, (p, _) in enumerate(procs):
        if p.returncode != 0:
            errs[k] = {"exit": p.returncode, "tail": (run / f"log_{k}.txt").read_text(errors="replace")[-1800:]}
    rep = ROOT / "reports" / "rounds" / a.label
    rep.mkdir(parents=True, exist_ok=True)
    with open(rep / "rows.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")
    cl = [r for r in rows if r.get("kind") == "client"]
    summ = {"label": a.label, "where": "local", "workers": n, "wall_s": round(time.time() - t0), "clients_rows": len(cl), "ok": sum(1 for r in cl if r.get("ok")),
            "failed": [r["client"] for r in cl if not r.get("ok")], "errors": {r["client"]: r.get("errors") for r in cl if r.get("errors")}, "worker_failures": errs,
            "client_ids": ids, "strategies": a.strategies or "all", "total_s": sorted(round(r.get("stages", {}).get("total_s", 0)) for r in cl)}
    (rep / "summary.json").write_text(json.dumps(summ, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: summ[k] for k in ("label", "workers", "wall_s", "clients_rows", "ok", "failed", "worker_failures")}, indent=1)[:2500])
    shutil.rmtree(run, ignore_errors=True)                                  # the user: keep the reports, delete the run files
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
