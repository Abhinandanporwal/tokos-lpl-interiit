"""Build the dashboard data: generate cases ( /  generator), price every PI with the engine, append rows, stop when the coverage target is met or the seed budget is spent.

    python dashboard/build.py [--target 12] [--max-seeds 600] [--batch 24] [--workers 8] [--out results/dashboard] [--fresh]

Resumable: seeds already in rows.jsonl are skipped (use --fresh to start over). One seed = one persona + CI + its generator PIs + the retention-matrix PIs built on that CI.
Nothing about the engine changes during a run; failures are rows with status != ok and are shown as found."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ENGINE)
sys.path.insert(0, os.path.join(ENGINE, "tests"))
sys.path.insert(0, os.path.join(ENGINE, "src"))

V21_START, V20_START = 20000, 40000


def seed_jobs(done, n, ratio_v21=3):
    """the next n (version, seed) jobs not done yet: three  cases to one  case; answers vary by seed (edge ages, states, filing statuses, wealth, account types) for 70% of seeds"""
    import random
    import run_generated as rg
    jobs, i = [], 0
    while len(jobs) < n:
        ver = "2.0" if i % (ratio_v21 + 1) == ratio_v21 else "2.1"
        k = i - i // (ratio_v21 + 1)                                       # index within its own version
        seed = (V20_START + (i // (ratio_v21 + 1))) if ver == "2.0" else (V21_START + k)
        i += 1
        if (ver, seed) in done:
            continue
        ans = rg.answers_for(seed) if random.Random(seed * 31 + 5).random() < 0.7 else {}
        jobs.append({"seed": seed, "version": ver, "n_pi": 4, "stress": True, "answers": ans, "matrix": True})
    return jobs


def fingerprint():
    h = hashlib.sha256()
    for f in sorted(os.listdir(os.path.join(ENGINE, "src", "transition"))):
        if f.endswith(".py"):
            h.update(open(os.path.join(ENGINE, "src", "transition", f), "rb").read())
    return h.hexdigest()[:12]


def _norm(path):
    try:
        return open(path, "rb").read().replace(bytes([13, 10]), bytes([10]))
    except OSError:
        return b""


def git_head():
    """the last commit of the local clone, marked when the engine files in the working tree differ from it"""
    head = _git_head()
    clone = os.path.join(ENGINE, "..", "_git_clone", "transition_engine", "src", "transition")
    if head and os.path.isdir(clone):
        for f in sorted(os.listdir(os.path.join(ENGINE, "src", "transition"))):
            if f.endswith(".py") and _norm(os.path.join(ENGINE, "src", "transition", f)) != _norm(os.path.join(clone, f)):
                return head + " + uncommitted changes"
    return head


def _git_head():
    for d in (os.path.join(ENGINE, "..", "_git_clone"), ENGINE):
        try:
            return subprocess.run(["git", "-C", d, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip() or None
        except Exception:
            pass
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=12)
    ap.add_argument("--max-seeds", type=int, default=600)
    ap.add_argument("--batch", type=int, default=24)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=os.path.join(ENGINE, "results", "dashboard"))
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    from dashboard import coverage
    os.makedirs(os.path.join(a.out, "cases"), exist_ok=True)
    rows_path = os.path.join(a.out, "rows.jsonl")
    if a.fresh and os.path.exists(rows_path):
        os.remove(rows_path)
    rows, done = [], set()
    if os.path.exists(rows_path):
        by_id = {}
        for line in open(rows_path, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:                                              # a line cut short by an interrupted run
                continue
            by_id[r["row_id"]] = r
        rows = list(by_id.values())
        done = {("2.1" if r["generator"] == "v2.1" else "2.0", r["seed"]) for r in rows}
        with open(rows_path, "w", encoding="utf-8") as f:                   # rewrite without duplicates / damaged lines
            for r in rows:
                f.write(json.dumps(r, default=str) + chr(10))
    t0 = time.time()
    errors = []
    while len(done) < a.max_seeds:
        jobs = seed_jobs(done, min(a.batch, a.max_seeds - len(done)))
        from concurrent.futures.process import BrokenProcessPool
        price_seed = __import__("dashboard.runner", fromlist=["price_seed"]).price_seed
        workers = a.workers
        while True:
            try:
                with ProcessPoolExecutor(max_workers=workers) as ex:
                    results = list(ex.map(price_seed, jobs, chunksize=1))
                break
            except (BrokenProcessPool, MemoryError) as e:                  # a worker died (memory pressure): redo the batch with fewer workers
                if workers == 1:
                    raise
                workers = max(1, workers // 2)
                print("worker pool failed (%s): retrying the batch with %d worker(s)" % (type(e).__name__, workers), flush=True)
        with open(rows_path, "a", encoding="utf-8") as f:
            for job, res in zip(jobs, results):
                done.add((job["version"], job["seed"]))
                if res.get("error"):
                    errors.append({"seed": job["seed"], "version": job["version"], "error": res["error"]})
                    continue
                for r in res["rows"]:
                    f.write(json.dumps(r, default=str) + "\n")
                    rows.append(r)
                if res.get("case"):
                    with open(os.path.join(a.out, "cases", "%s-%d.json" % (res["source"], res["seed"])), "w", encoding="utf-8") as cf:
                        json.dump(res["case"], cf, default=str)
        cov = coverage.build(rows, a.target)
        print("seeds %d | rows %d | priced %d | empty cells %d | thin cells %d | %.0fs" % (len(done), len(rows), cov["n_priced"], len(cov["empty_cells"]), len(cov["thin_cells"]), time.time() - t0), flush=True)
        if not cov["empty_cells"] and not cov["thin_cells"]:
            print("coverage target met")
            break
    cov = coverage.build(rows, a.target)
    from transition.model import Config
    import dataclasses
    meta = {"built_at": time.strftime("%Y-%m-%d %H:%M:%S"), "engine_fingerprint": fingerprint(), "git_head": git_head(), "generators": ["V2.1 (14 Nov 2026)", "V2.0"], "config": {k: v for k, v in dataclasses.asdict(Config()).items() if isinstance(v, (int, float, str, bool, type(None)))},
            "n_seeds": len(done), "n_rows": len(rows), "target_per_cell": a.target, "generator_errors": errors[:20], "note": "rows come from generated synthetic clients; costs are the engine's, not advice"}
    json.dump(meta, open(os.path.join(a.out, "meta.json"), "w", encoding="utf-8"), indent=1)
    json.dump(cov, open(os.path.join(a.out, "coverage.json"), "w", encoding="utf-8"), indent=1)
    print("done: %d seeds, %d rows, %d generator errors, %.0fs" % (len(done), len(rows), len(errors), time.time() - t0))


if __name__ == "__main__":
    main()
