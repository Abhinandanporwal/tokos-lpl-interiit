"""BUILD + SUBMIT a cluster round of the integrated pipeline, collect the REPORT, delete the run files.

    python pipeline/run_cluster.py --label r1 --clients CL001,CL002,...|all100|@file.json --lines 100 --seconds 3000 [--strategies a,b] [--config JSON] --yes

Rules kept here: lines <= 900 (cluster_run.py enforces the hub-wide ceiling of 900 against the 1,000-core limit); the job folder and the raw output are DELETED after the report is written
(reports/rounds/<label>/ keeps: summary.json, rows.jsonl (compact rows, best PIs inside), and a short REPORT.md).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = ROOT.parent
CT = PROJECT / "INTEGRATION_2026-11-17" / "cluster_tools"
sys.path.insert(0, str(CT))
import cluster_run  # noqa: E402

WHEELS = ROOT / "loop" / "wheels_cp314"
DATA_SRC = PROJECT / "INTEGRATION_2026-11-17" / "data" / "unzipped"
DATA_LIST = ROOT / "loop" / "dataroot_files.txt"
ENTRY = '''"""job entry: path to the bundled libraries, unpack the data once per machine, then the worker"""
import os, runpy, sys, tarfile, time
root = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(root, 'site')]
os.chdir(root)
if not os.path.isdir(os.path.join(root, 'dataroot')) and os.path.exists(os.path.join(root, 'dataroot.tar.xz')):
    import shutil
    t = time.time()
    tmp = os.path.join(root, 'unpack_%d' % os.getpid())                      # several lines of one machine share this folder: unpack privately, then rename atomically
    with tarfile.open(os.path.join(root, 'dataroot.tar.xz'), 'r:xz') as tf:
        tf.extractall(tmp)
    try:
        os.rename(os.path.join(tmp, 'dataroot'), os.path.join(root, 'dataroot'))
    except OSError:
        pass                                                                 # another line was faster: use its copy
    shutil.rmtree(tmp, ignore_errors=True)
    print('data unpacked in %.0f s' % (time.time() - t), flush=True)
sys.argv = ['cluster_worker.py'] + sys.argv[1:]
runpy.run_path(os.path.join(root, 'pipeline', 'cluster_worker.py'), run_name='__main__')
'''


def client_list(spec: str):
    base = PROJECT / "CLIENTS_100_2026-11-16"
    if spec == "all100":
        ids = [f"CL{n:03d}" for n in range(1, 101)]
        return [{"id": i, "persona": f"clients/{i}.json", "ci": f"clients/{i}_ci.json", "src": (base / "personas" / f"{i}.json", base / "ci" / f"{i}_ci.json")} for i in ids]
    if spec.startswith("@"):
        lst = json.load(open(spec[1:], encoding="utf-8"))
        out = []
        for c in lst:
            out.append({"id": c["id"], "persona": f"clients/{c['id']}.json", "ci": f"clients/{c['id']}_ci.json", "src": (Path(c["persona_path"]), Path(c["ci_path"]))})
        return out
    ids = spec.split(",")
    return [{"id": i, "persona": f"clients/{i}.json", "ci": f"clients/{i}_ci.json", "src": (base / "personas" / f"{i}.json", base / "ci" / f"{i}_ci.json")} for i in ids]


def build(job: Path, clients):
    if job.exists():
        shutil.rmtree(job)
    job.mkdir(parents=True)
    ign = shutil.ignore_patterns("__pycache__", "*.pyc", "results", "tests", "examples", "dashboard", "_audit", "docs", "stress")
    shutil.copytree(ROOT / "engines" / "optimiser" / "optengine", job / "engines" / "optimiser" / "optengine", ignore=ign)
    shutil.copytree(ROOT / "engines" / "transition" / "src", job / "engines" / "transition" / "src", ignore=ign)
    shutil.copytree(ROOT / "engines" / "transition" / "reference", job / "engines" / "transition" / "reference", ignore=ign)
    shutil.copytree(HERE, job / "pipeline", ignore=ign)
    (job / "site").mkdir()
    for w in sorted(WHEELS.glob("*.whl")):
        if w.name.lower().startswith("scs-"):                                  # D-007: scs (43 MB packed) is only the optimiser's last-resort solver; the hub allows 100 MB per job
            continue
        with zipfile.ZipFile(w) as z:
            for m in z.namelist():
                parts = m.split("/")
                if any(p in ("tests", "test") for p in parts[1:-1]) or m.endswith(".pyi"):          # NOT "testing": numpy.testing is imported by scipy (found by round p1)
                    continue
                z.extract(m, job / "site")
    import tarfile
    with tarfile.open(job / "dataroot.tar.xz", "w:xz", preset=9) as tf:             # lossless (byte-identical on extraction): xz packs the CSV files about twice as small as zip
        for rel in DATA_LIST.read_text(encoding="utf-8").split("\n"):
            rel = rel.strip()
            if rel:
                tf.add(DATA_SRC / rel, arcname="dataroot/" + rel)
    (job / "clients").mkdir()
    for c in clients:
        shutil.copy2(c["src"][0], job / c["persona"])
        shutil.copy2(c["src"][1], job / c["ci"])
    json.dump([{k: v for k, v in c.items() if k != "src"} for c in clients], open(job / "clients" / "list.json", "w", encoding="utf-8"))
    (job / "cluster_entry.py").write_text(ENTRY, encoding="utf-8")
    return sum(p.stat().st_size for p in job.rglob("*") if p.is_file()) / 1e6


def collect(out: Path, label: str, rep: Path):
    rows, heads, errs = [], [], []
    for f in sorted(out.glob("job-*/*/out/rows_*.jsonl")):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                try:
                    r = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                (heads if r.get("kind") == "worker" else rows).append(r)
    res = json.loads((out / "results.json").read_text(encoding="utf-8")) if (out / "results.json").exists() else {"lines": []}
    nonzero = [(l["index"], l["exit"]) for l in res["lines"] if str(l["exit"]) != "0"]
    stderr_tail = {}
    for l in res["lines"]:
        if str(l["exit"]) != "0":
            p = out / f"job-{res.get('job')}" / str(l["index"]) / "stderr.txt"
            if p.exists():
                stderr_tail[l["index"]] = p.read_text(errors="replace")[-1800:]
    rep.mkdir(parents=True, exist_ok=True)
    with open(rep / "rows.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")
    cl = [r for r in rows if r.get("kind") == "client"]
    summ = {"label": label, "job": res.get("job"), "lines": len(res["lines"]), "nonzero_exit": nonzero, "stderr_tails": stderr_tail, "workers": len(heads), "clients_rows": len(cl),
            "ok": sum(1 for r in cl if r.get("ok")), "failed": [r["client"] for r in cl if not r.get("ok")], "skipped_time": [r.get("client") for r in rows if r.get("kind") == "skipped_time"],
            "errors": {r["client"]: r.get("errors") for r in cl if r.get("errors")}, "worker_data_s": sorted(h.get("data_s", 0) for h in heads)[-3:] if heads else [],
            "pythons": sorted({h.get("py") for h in heads}), "total_s": sorted(round(r.get("stages", {}).get("total_s", 0)) for r in cl)}
    (rep / "summary.json").write_text(json.dumps(summ, indent=1, default=str), encoding="utf-8")
    return summ


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--clients", default="all100")
    ap.add_argument("--lines", type=int, default=100)
    ap.add_argument("--seconds", type=int, default=3000)
    ap.add_argument("--strategies", default="")
    ap.add_argument("--config", default="")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    clients = client_list(a.clients)
    lines = min(a.lines, len(clients))
    job, out = ROOT / "loop" / f"_job_{a.label}", ROOT / "loop" / f"_out_{a.label}"
    size = build(job, clients)
    print("job folder %.0f MB, %d clients on %d lines" % (size, len(clients), lines), flush=True)
    cmds = ["python3 cluster_entry.py --line %d --lines %d --seconds %d --clients clients/list.json%s%s" % (i, lines, a.seconds, (" --strategies " + a.strategies) if a.strategies else "", (" --config '" + a.config + "'") if a.config else "") for i in range(lines)]
    timeout = a.seconds + 900
    res = cluster_run.run(job, cmds, "integrated-" + a.label, "my own optimisation and pricing run for the lab cluster; not a bot or a market", timeout, out, yes=a.yes)
    if not res:
        return 0
    rep = ROOT / "reports" / "rounds" / a.label
    summ = collect(out, a.label, rep)
    print(json.dumps({k: summ[k] for k in ("label", "lines", "nonzero_exit", "clients_rows", "ok", "failed", "skipped_time")}, indent=1)[:2500])
    shutil.rmtree(job, ignore_errors=True)                                     # the user: keep the reports, delete the run files
    shutil.rmtree(out, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
