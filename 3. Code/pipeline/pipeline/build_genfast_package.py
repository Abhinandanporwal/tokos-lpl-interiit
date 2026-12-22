"""BUILD the Param package for option 3 (20 Nov 2026): the opt-in  generator path (pipeline/gen_fast.py) against the original call, on the retirement_engine_V4 tree.  Submits nothing.

    python pipeline/build_genfast_package.py --git-dir REPO --engine 701f261:retirement_engine_V4 --out loop/param_pkg/lpl_pkg_genfast.tar

Three jobs (sbatch scripts in the package):
  LPL_genfast_eq      one hm node, one task per check (cases x seeds: sets and projections, original vs fast; cache / bank checks)
  LPL_genfast_time_hm / LPL_genfast_time_cpu   ONE task alone on a node with all its cores asked for (a timing must not share the node): one request of 2,226 paths, lists vs arrays vs workers vs cache vs bank
Files of the engine tree are read with `git cat-file` (committed bytes)."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

from build_verify_package import NL, add_bytes, git_files

ROOT = Path(__file__).resolve().parent.parent
CASES = ["case_1_single_retiree", "case_2_working_couple", "case_3_early_retired_couple_with_annuity", "case_5_rich_single_concentrated_stocks", "case_7_early_retired_couple_crypto_gold_529_annuity"]
SEEDS = [3, 7]
BOOT = """#!/bin/bash
set -euo pipefail
W=${LPL_WORK:-/scratch/$USER/LPL_work}
cd "$W/job"
echo "== genfast package"; sha256sum -c SHA256SUMS --quiet && echo "package checksums OK"
source "$W/env/bin/activate"
python -c "import numpy, scipy, jsonschema; print('venv OK, numpy', numpy.__version__, 'scipy', scipy.__version__)"
python --version
echo "STAGE ONLY: nothing submitted"
"""
SB_EQ = r"""#!/bin/bash
#SBATCH --job-name=LPL_genfast_eq
#SBATCH -A nsmext
#SBATCH --partition=hm
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=__N__
#SBATCH --cpus-per-task=1
#SBATCH --time=01:30:00
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  tasks: $SLURM_NTASKS"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1
cd "$W/job/genfastpkg"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
D=/tmp/LPL_genfast_$SLURM_JOB_ID; rm -rf $D; mkdir -p $D && cp -r trees/. $D/ && cp gen_fast.py gen_fast_check.py test_gen_fast.py $D/ && echo "staged at $D"
srun bash -c 'python cmd_worker.py --tasks tasks_eq.json --base '$D' --out "'"$OUT"'" --claims "'"$OUT"'/claims" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds 4800'
echo "end: $(date)"; ls "$OUT" | wc -l
rm -rf $D 2>/dev/null || true
"""
SB_TIME = r"""#!/bin/bash
#SBATCH --job-name=LPL_genfast_time___PART__
#SBATCH -A nsmext
#SBATCH --partition=__PART__
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --cpus-per-task=__CPUS__
#SBATCH --time=01:30:00
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  cpus: $SLURM_CPUS_PER_TASK"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1
cd "$W/job/genfastpkg"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
D=/tmp/LPL_genfast_$SLURM_JOB_ID; rm -rf $D; mkdir -p $D && cp -r trees/. $D/ && cp gen_fast.py gen_fast_check.py $D/ && echo "staged at $D"
srun -n1 -c __CPUS__ python cmd_worker.py --tasks tasks_time.json --base $D --out "$OUT" --claims "$OUT/claims" --line 0 --lines 1 --seconds 4800
echo "end: $(date)"; ls "$OUT" | wc -l
rm -rf $D 2>/dev/null || true
"""


def py(args, tid, tmo=3000):
    return {"id": tid, "cwd": "v4", "cmd": ["python", "-B", "{BASE}/gen_fast_check.py", "--engine", "{BASE}/v4"] + args, "timeout": tmo}


def eq_tasks():
    t = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    for c in CASES:
        n = c.split("_")[1]
        for s in SEEDS:
            t.append(py(["--mode", "eq", "--case", c, "--paths", "200", "--seed", str(s), "--workers", "2", "--tax", "none"], "eq_c%s_s%d" % (n, s)))
    for n in ("1", "5"):
        c = [x for x in CASES if x.startswith("case_%s_" % n)][0]
        t.append(py(["--mode", "eq", "--case", c, "--paths", "200", "--seed", "3", "--workers", "2", "--tax", "real"], "eqreal_c%s_s3" % n, 5400))
    t.append(py(["--mode", "poison"], "poison"))
    t.append({"id": "unit_gen_fast", "cwd": ".", "cmd": ["python", "-B", "-m", "unittest", "-v", "test_gen_fast"], "timeout": 600})
    return t


def time_tasks():
    return [py(["--mode", "time", "--case", c, "--paths", "2226", "--workers", "4,8,16,32"], "time_c%s" % c.split("_")[1], 3000) for c in CASES[:3]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--engine", required=True, help="tree-ish of the retirement_engine_V4 folder")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cpus", type=int, default=40)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="genfast_"))
    inner = stage / "inner.tar"
    files = git_files(a.git_dir, a.engine)
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.encode(), 0o755)
        add_bytes(tf, "param/LPL_genfast_eq.sbatch", SB_EQ.replace("__N__", str(len(eq_tasks()))).encode(), 0o755)
        for part in ("hm", "cpu"):
            add_bytes(tf, "param/LPL_genfast_time_%s.sbatch" % part, SB_TIME.replace("__PART__", part).replace("__CPUS__", str(a.cpus)).encode(), 0o755)
        for path, exe, data in files:
            add_bytes(tf, "genfastpkg/trees/v4/" + path, data, 0o755 if exe else 0o644)
        add_bytes(tf, "genfastpkg/tasks_eq.json", json.dumps(eq_tasks(), indent=1).encode())
        add_bytes(tf, "genfastpkg/tasks_time.json", json.dumps(time_tasks(), indent=1).encode())
        for f in ("cmd_worker.py", "gen_fast.py", "gen_fast_check.py", "test_gen_fast.py"):
            tf.add(str(ROOT / "pipeline" / f), arcname="genfastpkg/" + f)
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
    print("package %s %.0f MB (%d files, %d eq tasks, %d time tasks)" % (out, out.stat().st_size / 1e6, len(sums), len(eq_tasks()), len(time_tasks())))


if __name__ == "__main__":
    main()
