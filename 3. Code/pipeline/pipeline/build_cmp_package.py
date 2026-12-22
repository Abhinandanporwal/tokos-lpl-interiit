"""BUILD the Param package that tests comparison_engine_V2 (its embedded retirement engine replaced by retirement_engine_V5) against  (as shipped).  Submits nothing.

    python pipeline/build_cmp_package.py --git-dir REPO --inputs loop/cmp_work --out loop/param_pkg/lpl_pkg_cmp.tar --names LPL_cmp_hm:hm,LPL_cmp_cpu:cpu --nodes 2 --tag r1

Three arms (each = the four sibling folders of the comparison bundle, which find each other by relative path):
  v1     the comparison-engine bundle exactly as shipped (scrubbed copy, commit 873f5cc): retirement engine with tax engine v2-latest and path generator 
  v2on   the same bundle with retirement_engine/ replaced by retirement_engine_V5 (tax engine, path generator, the Social Security subtraction on)
  v2off  v2on with the  default `state_social_security` switched to off in a TEST-ONLY copy (never committed): isolates the swap from the Social Security fix
Tasks: the comparison engine's unit tests (v1, v2on) and, for each client of selection.json and each arm, `tools/run_client.py` (CI + advisor model + the optimiser's PI with its plan, 100 paths, last age 95), 12 worker processes each.
The jobs of both partitions share one claims folder, so together they work through ONE task list (each result is written into the out folder of the job that ran it; collect both)."""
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
V1_SRC = "873f5cc"
V5_SRC = "7b6cdb9:retirement_engine_V5"
FOLDERS = ("backtest_engine", "comparison_engine", "retirement_engine", "transition_engine")
SBATCH = r"""#!/bin/bash
#SBATCH --job-name=__NAME__
#SBATCH -A nsmext
#SBATCH --partition=__PART__
#SBATCH --nodes=__NODES__
#SBATCH --ntasks-per-node=48
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  tasks: $SLURM_NTASKS  nodes: $SLURM_NNODES"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python --version
cd "$W/job/taxsuite"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT"
CL="$W/claims___TAG__"; mkdir -p "$CL"
srun bash -c 'python cmd_worker.py --tasks tasks.json --base "'"$PWD"'" --out "'"$OUT"'" --claims "'"$CL"'" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__'
echo "end: $(date)"; ls "$OUT" | wc -l
"""


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--inputs", required=True, help="folder with inputs/ and selection.json (loop/cmp_work)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_cmp_hm:hm,LPL_cmp_cpu:cpu")
    ap.add_argument("--nodes", type=int, default=2)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6600)
    ap.add_argument("--tag", default="cmp_r1")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--v1-src", default=V1_SRC, help="tree-ish of the bundle the arms are built from (default: the 1.0.0 scrubbed copy)")
    ap.add_argument("--arms", default="v1,v2on,v2off", help="names of the three arms: shipped, new retirement engine on, new retirement engine with the Social Security switch off")
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    A_SHIPPED, A_ON, A_OFF = a.arms.split(",")
    base = tree_entries(a.git_dir, a.v1_src)
    v1 = [(p, x, s) for p, x, s in base if p.split("/")[0] in FOLDERS]
    v5 = tree_entries(a.git_dir, V5_SRC)
    blobs = dict(read_blobs(a.git_dir, {s for _, _, s in v1} | {s for _, _, s in v5}))
    v2on = [(p, x, s) for p, x, s in v1 if not p.startswith("retirement_engine/")] + [("retirement_engine/" + p, x, s) for p, x, s in v5]
    # test-only copy: the  default switched off
    key = "retirement_engine/config/settings.json"
    old_sha = next(s for p, _, s in v2on if p == key)
    raw = blobs[old_sha].decode("utf-8")
    target = '"state_social_security": "subtract",'
    if raw.count(target) != 1:
        raise SystemExit("settings.json: default of state_social_security not found exactly once")
    new = raw.replace(target, '"state_social_security": "off",').encode("utf-8")
    new_sha = gitsha(new)
    blobs[new_sha] = new
    v2off = [(p, x, new_sha if p == key else s) for p, x, s in v2on]
    trees = {A_SHIPPED: [[p, s, x] for p, x, s in v1], A_ON: [[p, s, x] for p, x, s in v2on], A_OFF: [[p, s, x] for p, x, s in v2off]}
    sel = json.loads((Path(a.inputs) / "selection.json").read_text(encoding="utf-8"))
    inputs = Path(a.inputs) / "inputs"

    def client_task(cid, arm, has_plan):
        args = ["python", "-B", "tools/run_client.py", "--persona", "{BASE}/inputs/%s.persona.json" % cid, "--ci", "{BASE}/inputs/%s.ci.json" % cid, "--pi", "{BASE}/inputs/%s.pi.json" % cid]
        if has_plan:
            args += ["--plan", "{BASE}/inputs/%s.plan.json" % cid]
        args += ["--advisor-model", "--paths", "100", "--last-age", "95", "--workers", str(a.workers), "--out", "{OUT}/%s_%s" % (cid, arm)]
        return {"id": "cmp_%s_%s" % (cid, arm), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", "comparison_engine", "--out", "{OUT}/unused_%s_%s.json" % (cid, arm),
                                                                   "--exec-json", json.dumps(args)], "timeout": 6000}
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    for arm in (A_SHIPPED, A_ON):
        for sub, tag in (("comparison_engine", "unit"), ("backtest_engine", "btunit")):
            tasks.append({"id": "%s_%s" % (tag, arm), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", sub, "--out", "{OUT}/unused_%s_%s.json" % (tag, arm),
                                                                  "--exec-json", json.dumps(["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])], "timeout": 1800})
    for arm in ():
        tasks.append({"id": "unit_%s" % arm, "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", "comparison_engine", "--out", "{OUT}/unused_unit_%s.json" % arm,
                                                                 "--exec-json", json.dumps(["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])], "timeout": 900})
    for arm in (A_SHIPPED, A_ON, A_OFF):          # the slow arm (the shipped one) first, so that it starts early
        for s in sel:
            tasks.append(client_task(s["client"], arm, s["has_plan"]))
    stage = Path(tempfile.mkdtemp(prefix="cmppkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "cmp-check").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("__NAME__", name).replace("__PART__", part).replace("__NODES__", str(a.nodes)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds)).replace("__TAG__", a.tag)
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, "taxsuite/blobs/" + sha, data)
        for f in sorted(inputs.iterdir()):
            add_bytes(tf, "taxsuite/inputs/" + f.name, f.read_bytes())
        add_bytes(tf, "taxsuite/trees.json", json.dumps(trees).encode())
        add_bytes(tf, "taxsuite/tasks.json", json.dumps(tasks, indent=1).encode())
        for f in ("cmd_worker.py", "tax_suite_task.py", "tax_suite_runner.py"):
            tf.add(str(ROOT / "pipeline" / f), arcname="taxsuite/" + f)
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
    print("package %s %.0f MB, %d tasks (%d clients x 3 arms + 2 unit-test tasks), %d unique blobs; trees: v1 %d, v2on %d, v2off %d files" % (
        out, out.stat().st_size / 1e6, len(tasks), len(sel), len(blobs), len(v1), len(v2on), len(v2off)))


if __name__ == "__main__":
    main()
