"""CLUSTER WORKER: one process, one core. Loads the optimiser's market data ONCE, then solves its share of the clients (client i of N with i % lines == line) until the time budget ends.
Each client: optimiser -> PIs -> transition engine (child process) -> score. Writes one JSON row per client to out/rows_<line>.jsonl; every working file of a client is deleted at once.

    python3 cluster_entry.py --line 0 --lines 100 --seconds 3000 --clients clients/list.json [--strategies a,b] [--skip-done]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
import time
import traceback
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "engines" / "optimiser"), str(ROOT / "engines" / "transition" / "src")]


class _ClientCap(BaseException):
    """raised by the SIGALRM handler: the client ran longer than --client-cap (a BaseException so that no `except Exception` inside the engines swallows it)"""


def _on_alarm(signum, frame):
    raise _ClientCap()


def _cpu():
    try:
        import resource
        a, b = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
        return a.ru_utime + a.ru_stime + b.ru_utime + b.ru_stime
    except Exception:  # noqa: BLE001
        return time.process_time()


def main(argv=None):
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _on_alarm)
    ap = argparse.ArgumentParser()
    ap.add_argument("--line", type=int, required=True)
    ap.add_argument("--lines", type=int, required=True)
    ap.add_argument("--seconds", type=int, default=3000)
    ap.add_argument("--clients", default="clients/list.json")
    ap.add_argument("--strategies", default="")
    ap.add_argument("--out", default="out")
    ap.add_argument("--config", default="")
    ap.add_argument("--dataroot", default="dataroot")                         # local rounds pass the absolute data folder; client paths in the list may also be absolute
    ap.add_argument("--work", default="work")
    ap.add_argument("--tax-model", default="old", choices=["old", "transition", "both"], help="D-032: the switch-year tax: M4 (old) or the transition engine taxmodel")
    ap.add_argument("--feedback", default="off", choices=["off", "on"], help="D-032: the exact-cost shrink round with the no-worse guarantee")
    ap.add_argument("--claims", default="", help="D-037: a folder shared by all workers; a worker takes a client only by creating <claims>/<id> (atomic mkdir). Own share first (i %% lines), then the clients of workers that are slower or missing")
    ap.add_argument("--skip", default="", help="D-041: a JSON list of entry ids that are already solved (an earlier job): they are not solved again")
    ap.add_argument("--est", default="", help="LOOP 25 Nov: json {client entry id: estimated seconds}; with --claims every worker takes the next unclaimed client of the list ordered by LONGEST FIRST (cores are then sized to the work: pipeline/build_param_package.py --durations)")
    ap.add_argument("--client-cap", type=int, default=0, help="D-037: seconds; a client that runs longer is stopped (SIGALRM, Linux) and written as a time-cap row, so one straggler cannot hold the whole job open")
    ap.add_argument("--synth", default="", help='JSON override of optimiser synthetic values for a SENSITIVITY test, e.g. {"market_risk_premium":0.04,"bl_views":{"us_real_earnings_growth":0.0}}')
    a = ap.parse_args(argv)
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rows_f = out / f"rows_{a.line}.jsonl"
    t_start = time.time()
    import optengine as oe
    import integrated
    lst = json.load(open(ROOT / a.clients, encoding="utf-8"))               # [{"id":..., "persona": relpath, "ci": relpath},...]
    if a.skip and (ROOT / a.skip).exists():
        skip_ids = set(json.load(open(ROOT / a.skip, encoding="utf-8")))
        lst = [c for c in lst if c["id"] not in skip_ids]
    mine = [c for k, c in enumerate(lst) if k % a.lines == a.line]
    if a.claims:                                                             # D-037: dynamic sharing: my own share first, then everybody else's clients from a line-dependent start (so the thieves do not all queue on the same one)
        n_all = len(lst)
        off = (a.line * 7919) % max(1, n_all)
        rest = [lst[(off + j) % n_all] for j in range(n_all) if ((off + j) % n_all) % a.lines != a.line]
        mine = mine + rest
        claims_dir = ROOT / a.claims if not Path(a.claims).is_absolute() else Path(a.claims)
        claims_dir.mkdir(parents=True, exist_ok=True)
        claimed = set(os.listdir(claims_dir))
    if a.est and a.claims and (ROOT / a.est).exists():
        est = json.load(open(ROOT / a.est, encoding="utf-8"))
        worst = max(est.values()) if est else 0.0
        mine = sorted(lst, key=lambda c: -float(est.get(c["id"], worst)))    # unknown clients count as the longest known: they start first
        claims_dir = ROOT / a.claims if not Path(a.claims).is_absolute() else Path(a.claims)
        claims_dir.mkdir(parents=True, exist_ok=True)
        claimed = set(os.listdir(claims_dir))
    cfg = json.loads(a.config) if a.config else None
    if not cfg and os.environ.get("LPL_ASSET_WINDOW_END"):                    # D-043: the holdout test builds PIs on data cut at Oct 2024: the market-data window end comes from the environment (no JSON inside the sbatch quoting)
        cfg = {"market_data.asset_window_end": os.environ["LPL_ASSET_WINDOW_END"]}
    eng = oe.Engine(str(ROOT / a.dataroot), config=cfg)                      # absolute path wins in pathlib joins
    t_data = time.time()
    md = eng.market_data()
    if a.synth:                                                              # sensitivity test: the engine's own assumptions varied, never a data file
        for k, v in json.loads(a.synth).items():
            cur = md.synthetic["main"][k]["value"]
            if isinstance(cur, dict) and isinstance(v, dict):
                cur.update(v)
            else:
                md.synthetic["main"][k]["value"] = v
    head = {"kind": "worker", "line": a.line, "n_clients": len(mine), "data_s": round(time.time() - t_data, 1), "py": sys.version.split()[0]}
    with open(rows_f, "a", encoding="utf-8") as f:
        f.write(json.dumps(head) + "\n")
    strategies = [s for s in a.strategies.split(",") if s] or None
    done = set()                                                             # resume: clients already written to this line's rows file are not solved again
    if rows_f.exists():
        for ln in rows_f.read_text(encoding="utf-8").splitlines():
            try:
                r0 = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if r0.get("kind") == "client":
                done.add(r0.get("client"))
    for c in mine:
        if c["id"] in done:
            continue
        if time.time() - t_start > a.seconds:
            if a.claims:
                break                                                         # unclaimed clients stay free for the workers that are still going (and show up as missing, never as a failure)
            with open(rows_f, "a", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "skipped_time", "client": c["id"]}) + "\n")
            continue
        if a.claims:
            if c["id"] in claimed:                                        # the snapshot of the claims folder (one listdir, not one stat per client: 7,000 workers scanning 12,000 clients on the shared disk)
                continue
            try:
                os.mkdir(claims_dir / c["id"])
            except FileExistsError:
                claimed.add(c["id"])
                continue
            claimed = set(os.listdir(claims_dir))                         # refreshed after every successful claim
        work = ROOT / a.work / f"{a.line}_{c['id']}"
        t_client = time.time()
        cpu0 = _cpu()
        if a.client_cap and hasattr(signal, "SIGALRM"):
            signal.setitimer(signal.ITIMER_REAL, a.client_cap)
        try:
            persona = json.load(open(ROOT / c["persona"], encoding="utf-8"))
            ci = json.load(open(ROOT / c["ci"], encoding="utf-8"))
            tm_ = c.get("tax_model") or a.tax_model
            if tm_ == "both":                                                 # D-038: best of the two tax models, judged by the exact pricing
                row = integrated.solve_client_both(eng, persona, ci, work, c["id"], strategies=strategies)
            else:
                row = integrated.solve_client(eng, persona, ci, work, c["id"], strategies=strategies, tax_model=tm_, feedback=(c.get("feedback", a.feedback == "on")))
        except _ClientCap:
            row = {"client": c["id"], "ok": False, "errors": ["client time cap: stopped after %d s" % a.client_cap], "time_cap": True, "stages": {"total_s": round(time.time() - t_client, 1)}}
        except Exception as e:  # noqa: BLE001
            row = {"client": c["id"], "ok": False, "errors": ["worker: " + repr(e)[:300]], "trace": traceback.format_exc()[-1500:]}
        finally:
            if a.client_cap and hasattr(signal, "SIGALRM"):
                signal.setitimer(signal.ITIMER_REAL, 0)
            shutil.rmtree(work, ignore_errors=True)                           # the user: keep the reports, delete the files of each run
        row["kind"], row["line"] = "client", a.line
        row["cpu_s"] = round(_cpu() - cpu0, 1)                                 # LOOP: CPU seconds of this client (this process + its children): the real use, for the utilisation check
        with open(rows_f, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")
        print(c["id"], row.get("ok"), row.get("stages", {}).get("total_s"), flush=True)
    print("worker done", round(time.time() - t_start), "s", flush=True)


if __name__ == "__main__":
    main()
