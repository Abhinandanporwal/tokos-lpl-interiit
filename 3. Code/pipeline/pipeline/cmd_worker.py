"""GENERIC COMMAND WORKER for Param (D-053): runs shell-free command tasks in parallel, one worker per core, tasks claimed with atomic `mkdir`.  Used to run test suites, golden corpora and stress runs of an engine tree
without using the laptop.

    python cmd_worker.py --tasks tasks.json --base BASE_DIR --out OUT_DIR --claims CLAIMS_DIR --line K --lines N [--seconds S]

A task = {"id": str, "cwd": path relative to BASE_DIR, "cmd": [argv...], "env": {..}, "timeout": seconds}.  In `cmd` and `env` values the text {OUT} is replaced by OUT_DIR and {BASE} by BASE_DIR.
Result per task: OUT_DIR/<id>.json = {id, rc, seconds, stdout, stderr} (stdout/stderr kept whole up to 3 MB, else the last 3 MB)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
try:
    import resource                      # Linux only (Param); on Windows the CPU figure is simply absent
except ImportError:
    resource = None
import sys
import time
from pathlib import Path

KEEP = 3_000_000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--claims", required=True)
    ap.add_argument("--line", type=int, default=0)
    ap.add_argument("--lines", type=int, default=1)
    ap.add_argument("--seconds", type=int, default=6000)
    a = ap.parse_args()
    tasks = json.load(open(a.tasks, encoding="utf-8"))
    out, claims, base = Path(a.out), Path(a.claims), Path(a.base)
    out.mkdir(parents=True, exist_ok=True)
    claims.mkdir(parents=True, exist_ok=True)
    t_end = time.time() + a.seconds
    if any(t.get("est_s") for t in tasks):         # 24 Nov 2026: longest estimated task first, every line takes the next unclaimed one (the tail of one long task no longer idles the other cores)
        order = sorted(tasks, key=lambda t: -(t.get("est_s") or 0))
    else:
        start = (len(tasks) * a.line) // max(a.lines, 1)
        order = tasks[start:] + tasks[:start]
    done = 0

    def sub(s):
        return s.replace("{OUT}", str(out)).replace("{BASE}", str(base))
    for t in order:
        if time.time() > t_end:
            break
        try:
            os.mkdir(claims / t["id"].replace("/", "_"))
        except FileExistsError:
            continue
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **{k: sub(v) for k, v in (t.get("env") or {}).items()})
        t0 = time.time()
        r0 = resource.getrusage(resource.RUSAGE_CHILDREN) if resource else None
        try:
            p = subprocess.run([sub(x) for x in t["cmd"]], cwd=str(base / t.get("cwd", ".")), env=env, capture_output=True, text=True, errors="replace", timeout=t.get("timeout", 3000))
            rc, so, se = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired as e:
            rc, so, se = -9, (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), "TIMEOUT"
        except Exception as e:  # noqa: BLE001
            rc, so, se = -1, "", repr(e)
        rec = {"id": t["id"], "rc": rc, "seconds": round(time.time() - t0, 1), "stdout": so[-KEEP:], "stderr": se[-KEEP:]}
        if resource:                     # 24 Nov 2026: measured CPU time of the task (user+system, all its processes) and the largest process memory, to see how much of an allocation is really used
            r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
            rec["cpu_s"] = round((r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime), 1)
            rec["maxrss_mb"] = round(r1.ru_maxrss / 1024.0, 0)
        (out / (t["id"].replace("/", "_") + ".json")).write_text(json.dumps(rec), encoding="utf-8")
        done += 1
    print(f"line {a.line}: {done} tasks done", flush=True)


if __name__ == "__main__":
    main()
