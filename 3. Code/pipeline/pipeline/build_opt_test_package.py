"""BUILD the Param package that tests the OPTIMISATION engine (and the pipeline's own tests).  Submits nothing.

    python pipeline/build_opt_test_package.py --branch-ref origin/optimization-engine --git-dir REPO --out loop/param_pkg/lpl_pkg_opttest.tar [--name LPL_opttest] [--partition hm] [--wall 01:30:00]

Two optimiser trees are tested:
  local   = this project's integrated copy (engines/optimiser with engines/transition beside it, as the optimiser expects; includes the work not pushed yet)
  branch  = folder `optimization_engine` of the pushed branch (read with git cat-file: the committed bytes)
Every test module (plain scripts with a main guard) is one task, run by cmd_worker.py; a task passes when its exit code is 0.  The five FINAL data packages are NOT in the package: the job uses the newest `dataroot_*` folder that earlier
Param jobs unpacked under job/ (the job prints which one), and stops with a clear message when there is none.  Everything is under `opttest/`, so no other job's files are overwritten."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from build_verify_package import add_bytes, git_files  # noqa: E402

OPTD = __import__("os").environ.get("LPL_OPT_DIR", "opttest")      # M-067: own folder under job/ per package
SKIP = {"__pycache__", "_backup_before_transition_tax", ".git", "_venv"}
BOOT = """#!/bin/bash
set -euo pipefail
W=${LPL_WORK:-/scratch/$USER/LPL_work}
cd "$W/job"
echo "== verify package"; sha256sum -c SHA256SUMS --quiet && echo "package checksums OK"
source "$W/env/bin/activate"
python -c "import numpy,scipy,pandas,jsonschema,cvxpy,highspy; print('venv OK incl. cvxpy, highspy')" || echo "WARNING: an optimiser dependency is missing in the venv"
python --version
ls -d "$W"/job/dataroot_*/ 2>/dev/null || echo "NO dataroot_* folder under job/"
echo "STAGE ONLY: nothing submitted"
"""
STAGE_SH = """#!/bin/bash
# per node: a private copy of the trees; the five FINAL data packages are linked next to each package the way the team's workspace layout has them (some tests ignore the data-root setting and look two folders above the package)
D=$1; DR=${2%/}
rm -rf "$D"; mkdir -p "$D"; cp -r trees/. "$D"/
for p in ASSET_DATA_FINAL COSTS_FINAL TAX_DATA_FINAL PERSONAS_FINAL CI_FINAL; do cp -r "$DR/$p" "$D/$p"; cp -al "$D/$p" "$D/local/$p"; done      # real copies (the engine refuses a link that leads outside the data root); hard links for the second place
mkdir -p "$D/CLIENTS_100_2026-11-16"; cp -r clients/. "$D/CLIENTS_100_2026-11-16/"
echo "staged on $(hostname)"
"""
SBATCH = r"""#!/bin/bash
#SBATCH --job-name=__NAME__
#SBATCH -A nsmext
#SBATCH --partition=__PART__
#SBATCH --nodes=__NODES__
#SBATCH --ntasks-per-node=__PERNODE__
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  tasks: $SLURM_NTASKS"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python --version
DR=""; if [ -d "$W/job/__OPTD__/dataroot/PERSONAS_FINAL" ]; then DR="$W/job/__OPTD__/dataroot/"; else for d in $(ls -dt "$W"/job/dataroot_*/ 2>/dev/null); do if [ -f "$d/.ready" ]; then DR=$d; break; fi; done; fi
if [ -z "$DR" ]; then echo "STOP: no READY dataroot_* folder under $W/job (the five FINAL data packages are not staged)"; exit 3; fi
echo "data root: $DR"; ls "$DR" | head
export OPTENGINE_DATA_ROOT="${DR%/}"
cd "$W/job/__OPTD__"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
D=/tmp/LPL_opttest_$SLURM_JOB_ID; srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash stage.sh "$D" "$DR"
srun bash -c 'python cmd_worker.py --tasks tasks.json --base '$D' --out "'"$OUT"'" --claims "'"$OUT"'/claims" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__'
echo "end: $(date)"; ls "$OUT" | wc -l
srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash -c 'rm -rf '$D' 2>/dev/null || true'
"""


def local_files(src: Path):
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in SKIP for part in rel.parts) or not p.is_file() or p.suffix in (".pyc", ".pdf"):
            continue
        yield rel.as_posix(), p.read_bytes()


UP_MODULES = ["test_audit_core", "test_audit_intake", "test_audit_outputs", "test_contracts", "test_phase1", "test_phase3", "test_phase4", "test_phase5", "test_steps", "test_strategies", "test_v11_data"]


def tasks(local_tests, branch_tests, pipe_tests, upgraded=False):
    t = []
    if upgraded:                       # the same modules on a temporary copy of the fixtures upgraded to the current persona schema (tools/run_test_on_upgraded_fixtures.py, D-032)
        for m in UP_MODULES:
            t.append({"id": "up_local_%s_old" % m, "cwd": "local/engines/optimiser", "cmd": ["python", "-B", "tools/run_test_on_upgraded_fixtures.py", m, "old"], "timeout": 3300})
            t.append({"id": "up_local_%s_transition" % m, "cwd": "local/engines/optimiser", "cmd": ["python", "-B", "tools/run_test_on_upgraded_fixtures.py", m, "transition"], "timeout": 3300})
            t.append({"id": "up_branch_%s_old" % m, "cwd": "branch/optimization_engine", "cmd": ["python", "-B", "tools/run_test_on_upgraded_fixtures.py", m, "old"], "timeout": 3300})
        return t
    for name in local_tests:
        t.append({"id": "opt_local_" + name, "cwd": "local/engines/optimiser", "cmd": ["python", "-B", "tests/%s.py" % name], "timeout": 3300})
    for name in branch_tests:
        t.append({"id": "opt_branch_" + name, "cwd": "branch/optimization_engine", "cmd": ["python", "-B", "tests/%s.py" % name], "timeout": 3300})
    for name in pipe_tests:
        t.append({"id": "pipeline_" + name, "cwd": "local", "cmd": ["python", "-B", "pipeline/%s.py" % name], "timeout": 1800})
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch-ref", required=True)
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="LPL_opttest")
    ap.add_argument("--partition", default="hm")
    ap.add_argument("--pernode", type=int, default=32)
    ap.add_argument("--nodes", type=int, default=1)
    ap.add_argument("--upgraded", action="store_true", help="run only the upgraded-fixture tasks")
    ap.add_argument("--dataroot-src", help="folder holding the five FINAL data packages: added to the package as opttest/dataroot (read in place on the nodes)")
    ap.add_argument("--no-branch", action="store_true", help="M-067: test only the local tree (no colleague branch tree)")
    ap.add_argument("--wall", default="01:30:00")
    ap.add_argument("--seconds", type=int, default=4800)
    a = ap.parse_args()
    eng = Path(__import__("os").environ["LPL_ENGINES"]) if __import__("os").environ.get("LPL_ENGINES") else ROOT / "engines"      # M-067: an engine version folder (optimiser/ + transition/) instead of the integrated copy
    local = {"local/engines/optimiser": dict(local_files(eng / "optimiser")), "local/engines/transition": dict(local_files(eng / "transition")), "local/pipeline": dict(local_files(ROOT / "pipeline"))}
    branch = {} if a.no_branch else {p: (data, exe) for p, exe, data in git_files(a.git_dir, a.branch_ref + ":optimization_engine")}      # paths are relative to the subtree
    runner = (eng / "optimiser" / "tools" / "run_test_on_upgraded_fixtures.py").read_text(encoding="utf-8").splitlines()
    runner = [("OPT = Path(__file__).resolve().parents[1]" if ln.startswith('OPT = Path(r"') else ln) for ln in runner]      # the local copy names a laptop folder: the package's own folder instead
    runner_b = (chr(10).join(runner) + chr(10)).encode("utf-8")
    local["local/engines/optimiser"]["tools/run_test_on_upgraded_fixtures.py"] = runner_b
    if not a.no_branch:
        branch["tools/run_test_on_upgraded_fixtures.py"] = (runner_b, False)
    local_tests = sorted(Path(n).stem for n in local["local/engines/optimiser"] if n.startswith("tests/test_") and n.endswith(".py"))
    branch_tests = sorted(Path(n).stem for n in branch if n.startswith("tests/test_") and n.endswith(".py"))
    pipe_tests = ["test_gates", "test_pi_metrics"]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="opttest_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.encode(), 0o755)
        sb = SBATCH.replace("__OPTD__", OPTD).replace("__NAME__", a.name).replace("__PART__", a.partition).replace("__PERNODE__", str(a.pernode)).replace("__NODES__", str(a.nodes)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
        add_bytes(tf, "param/%s.sbatch" % a.name, sb.encode(), 0o755)
        for prefix, files in local.items():
            for rel, data in files.items():
                add_bytes(tf, OPTD + "/trees/%s/%s" % (prefix, rel), data)
        for rel, (data, exe) in branch.items():
            add_bytes(tf, OPTD + "/trees/branch/optimization_engine/%s" % rel, data, 0o755 if exe else 0o644)
        if a.dataroot_src:
            src = Path(a.dataroot_src)
            for q in sorted(src.rglob("*")):
                if q.is_file() and "__pycache__" not in q.parts:
                    tf.add(str(q), arcname=OPTD + "/dataroot/" + q.relative_to(src).as_posix())
        add_bytes(tf, OPTD + "/stage.sh", STAGE_SH.encode(), 0o755)
        cl = ROOT.parent / "CLIENTS_100_2026-11-16"
        for q in sorted(cl.rglob("*")):
            if q.is_file() and not any(part in ("_build", "inputs", "__pycache__") for part in q.relative_to(cl).parts):
                tf.add(str(q), arcname=OPTD + "/clients/" + q.relative_to(cl).as_posix())
        add_bytes(tf, OPTD + "/tasks.json", json.dumps(tasks(local_tests, branch_tests, pipe_tests, a.upgraded), indent=1).encode())
        tf.add(str(ROOT / "pipeline" / "cmd_worker.py"), arcname=OPTD + "/cmd_worker.py")
    sums = []
    with tarfile.open(inner) as tf:
        for m in tf.getmembers():
            if m.isfile():
                sums.append(hashlib.sha256(tf.extractfile(m).read()).hexdigest() + "  " + m.name)
    with tarfile.open(out, "w") as o:
        with tarfile.open(inner) as tf:
            for m in tf.getmembers():
                o.addfile(m, tf.extractfile(m) if m.isfile() else None)
        add_bytes(o, "SHA256SUMS", (chr(10).join(sums) + chr(10)).encode())
    shutil.rmtree(stage, ignore_errors=True)
    print("package %s %.0f MB (%d files); tests: local %d, branch %d, pipeline %d" % (out, out.stat().st_size / 1e6, len(sums), len(local_tests), len(branch_tests), len(pipe_tests)))


if __name__ == "__main__":
    main()
