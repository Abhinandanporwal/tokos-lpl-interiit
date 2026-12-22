"""BUILD the Param package that tests comparison_engine_V9 against  on the same clients ( =  + retirement  files + back-test  files; arms v8, v9, v11rx0 = v9 with BT_STATE_RETIREMENT_EXCLUSION=off).  Submits nothing.

    python pipeline/build_cmp9_package.py --git-dir REPO --inputs loop/cmp_work2 --out loop/param_pkg/lpl_pkg_cmp6.tar --names LPL_cmp6_cpu:cpu --nodes 4 --tag cmp6_r1

Trees (paths relative to the bundle folder: backtest_engine/, comparison_engine/, retirement_engine/, transition_engine/):
  v4  = comparison_engine_V4 as published (a8b2ba0): retirement engine  (state Social Security subtracted in 23 exempting states), back-test 0.4.0 (: subtracted in every state)
  v5  = v4 + the  overlay in retirement_engine/ (loop/v6_work/overlay: age split, ten more states' Social Security rules, the data rows) + the  overlay in backtest_engine/ (loop/v6_work/overlay_bt: data-driven rule)
Arms of the client runs: v4, v5, v5btalways (= v5 with BT_STATE_SOCIAL_SECURITY=always: the back-test keeps the  rule, so the effect of the back-test rule can be told from the effect of the projection data and rule).
Unit tests: the comparison engine's and the back-test's suites of v4 and v5; the back-test suite runs with BT_TAX_ENGINE set to the bundle's tax engine so its tax-provider tests are not skipped."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

from build_tax_suite_package import BOOT, read_blobs, tree_entries
from build_verify_package import NL, add_bytes

ROOT = Path(__file__).resolve().parent.parent
V4_SRC = "refs/lpl-local/m072/cmp14:comparison_engine_V14"
SUITE = __import__("os").environ.get("LPL_SUITE_DIR", "taxsuite")
SBATCH = r"""#!/bin/bash
#SBATCH --job-name=__NAME__
#SBATCH -A nsmext
#SBATCH --partition=__PART__
#SBATCH --nodes=__NODES__
#SBATCH --ntasks-per-node=__PERNODE__
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  tasks: $SLURM_NTASKS  nodes: $SLURM_NNODES"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python --version
cd "$W/job/__SUITE__"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT"
CL="$W/claims___TAG__"; mkdir -p "$CL"
srun bash -c 'python cmd_worker.py --tasks tasks.json --base "'"$PWD"'" --out "'"$OUT"'" --claims "'"$CL"'" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__'
echo "end: $(date)"; ls "$OUT" | wc -l
"""


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def overlay_files(root, prefix):
    return {prefix + f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--inputs", required=True, help="folder with inputs/ and selection.json (loop/cmp_work2)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_cmp15_hm:hm")
    ap.add_argument("--nodes", type=int, default=1)
    ap.add_argument("--durations", help="json {task id: measured seconds} (pipeline/measure_durations.py); with it the cores are sized to the work and the longest tasks start first")
    ap.add_argument("--default-est", type=float, default=300.0, help="seconds assumed for a task that is not in --durations")
    ap.add_argument("--max-cores", type=int, default=96)
    ap.add_argument("--wall", default="03:00:00")
    ap.add_argument("--seconds", type=int, default=10000)
    ap.add_argument("--tag", default="cmp15_r1")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--arms", default="v14,v15,v15s2,v15p200")
    a = ap.parse_args()
    ARMS = a.arms.split(",")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    v4 = tree_entries(a.git_dir, V4_SRC)
    blobs = dict(read_blobs(a.git_dir, {s for _, _, s in v4}))
    v5 = {p: [p, s, x] for p, x, s in v4}
    ov = overlay_files(ROOT / "loop" / "work" / "overlay_cmp15", "")
    replaced, added = [], []
    for path, data in sorted(ov.items()):
        sha = gitsha(data)
        blobs[sha] = data
        (replaced if path in v5 else added).append(path)
        v5[path] = [path, sha, False]
    trees = {"v14": [[p, s, x] for p, x, s in v4], "v15": list(v5.values())}
    trees["v15s2"] = trees["v15"]
    trees["v15p200"] = trees["v15"]
    sel = json.loads((Path(a.inputs) / "selection.json").read_text(encoding="utf-8"))
    inputs = Path(a.inputs) / "inputs"

    def client_task(cid, arm, has_plan):
        args = ["python", "-B", "tools/run_client.py", "--persona", "{BASE}/inputs/%s.persona.json" % cid, "--ci", "{BASE}/inputs/%s.ci.json" % cid, "--pi", "{BASE}/inputs/%s.pi.json" % cid]
        if has_plan:
            args += ["--plan", "{BASE}/inputs/%s.plan.json" % cid]
        args += ["--advisor-model", "--paths", "200" if arm == "v15p200" else "100", "--last-age", "95", "--workers", str(a.workers), "--out", "{OUT}/%s_%s" % (cid, arm)]
        if arm == "v15s2":
            args += ["--seed", "20261121"]
        return {"id": "cmp_%s_%s" % (cid, arm), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", "comparison_engine", "--out", "{OUT}/unused_%s_%s.json" % (cid, arm),
                                                                   "--exec-json", json.dumps(args)], "timeout": 6000}

    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    for arm in [x for x in ("v14", "v15") if x in ARMS]:
        for sub, tag, cmd in (("comparison_engine", "unit", ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]),
                              ("backtest_engine", "btunit", ["env", "BT_TAX_ENGINE={ROOT}/../retirement_engine/tax_engine", "python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])):
            tasks.append({"id": "%s_%s" % (tag, arm), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", sub, "--out", "{OUT}/unused_%s_%s.json" % (tag, arm),
                                                                          "--exec-json", json.dumps(cmd)], "timeout": 5400})
    for arm in [x for x in ("v15p200", "v15", "v15s2", "v14") if x in ARMS]:          # the slow arm first, so that it starts early
        for s in sel:
            tasks.append(client_task(s["client"], arm, s["has_plan"]))
    cores_per_node = 48
    if a.durations:                                       # size the reservation to the work: cores ~ total CPU / longest task (+1), never more than the task count or --max-cores
        dur = json.loads(Path(a.durations).read_text(encoding="utf-8"))
        for t in tasks:
            t["est_s"] = float(dur.get(t["id"], a.default_est))
        total, longest = sum(t["est_s"] for t in tasks), max(t["est_s"] for t in tasks)
        cores = max(1, min(len(tasks), a.max_cores, int(-(-total // longest)) + 1))
        a.nodes = -(-cores // 48)
        cores_per_node = -(-cores // a.nodes)
        print("sized to the work: %d tasks, estimated %.0f CPU-s, longest %.0f s -> %d cores (%d node(s) x %d), estimated wall about %.0f s" % (len(tasks), total, longest, cores_per_node * a.nodes, a.nodes, cores_per_node, max(longest, total / (cores_per_node * a.nodes))))
    stage = Path(tempfile.mkdtemp(prefix="cmp15pkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "cmp15-check").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("__NAME__", name).replace("__PART__", part).replace("__NODES__", str(a.nodes)).replace("__PERNODE__", str(cores_per_node)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds)).replace("__TAG__", a.tag).replace("__SUITE__", SUITE)
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, SUITE + "/blobs/" + sha, data)
        for f in sorted(inputs.iterdir()):
            add_bytes(tf, SUITE + "/inputs/" + f.name, f.read_bytes())
        add_bytes(tf, SUITE + "/trees.json", json.dumps(trees).encode())
        add_bytes(tf, SUITE + "/tasks.json", json.dumps(tasks, indent=1).encode())
        for f in ("cmd_worker.py", "tax_suite_task.py", "tax_suite_runner.py"):
            tf.add(str(ROOT / "pipeline" / f), arcname=SUITE + "/" + f)
    sums = []
    with tarfile.open(inner) as tf:
        for m in tf.getmembers():
            if m.isfile():
                sums.append(hashlib.sha256(tf.extractfile(m).read()).hexdigest() + "  " + m.name)
    with tarfile.open(out, "w") as o:
        with tarfile.open(inner) as tf:
            for m in tf.getmembers():
                o.addfile(m, tf.extractfile(m) if m.isfile() else None)
        add_bytes(o, "SHA256SUMS", (NL.decode().join(sums) + NL.decode()).encode())
    shutil.rmtree(stage, ignore_errors=True)
    print("package %s %.0f MB, %d tasks (%d clients x 4 arms + 4 unit-test tasks); v4 %d files, v5 %d files; overlay replaced %d, added %d" % (
        out, out.stat().st_size / 1e6, len(tasks), len(sel), len(v4), len(v5), len(replaced), len(added)))
    print("replaced:", replaced)
    print("added:", added)


if __name__ == "__main__":
    main()
