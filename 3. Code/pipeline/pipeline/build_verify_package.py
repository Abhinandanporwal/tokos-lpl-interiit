"""BUILD the Param package that verifies the tax-engine swap in the projection engine (RE-157).  Submits nothing.

    python pipeline/build_verify_package.py --new TREE:retirement_engine --old e1efb6f:retirement_engine --git-dir REPO_OR_WORKTREE --out loop/param_pkg/lpl_pkg_verify.tar --name LPL_v3proj [--partition hm] [--wall 01:30:00]

`--new` / `--old` are git tree-ishes of the projection engine folder (the swapped one and the one before the swap).  The files are read with `git cat-file`, so they are exactly the committed bytes (LF line ends).
`git archive` is NOT used: it applies the checkout line-end conversion and made CRLF copies on Windows, which broke two tests that expect the committed LF bytes.
Tasks (run by cmd_worker.py, one per core): the whole retirement test suite on the new tree and on the old tree (baseline), the v3 policy tests, the A/B equality runs (v3 defaults vs both v3 switches off, same scenario set,
5 cases x 2 seeds), the cache-poisoning check, and the same projections on the OLD tree (for the explained-differences table).  Everything is under `verifypkg/`, so no other Param job's files are overwritten."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASES = ["case_1_single_retiree", "case_2_working_couple", "case_3_early_retired_couple_with_annuity", "case_5_rich_single_concentrated_stocks", "case_7_early_retired_couple_crypto_gold_529_annuity"]
SEEDS = [20261120, 7]
OFF = {"ANNUAL_TAX_POLICY_CACHE": "0", "ANNUAL_TAX_POLICY_INDEX": "0"}
NUL, TAB, NL = bytes([0]), bytes([9]), bytes([10])
BOOT = """#!/bin/bash
set -euo pipefail
W=${LPL_WORK:-/scratch/$USER/LPL_work}
cd "$W/job"
echo "== verify package"; sha256sum -c SHA256SUMS --quiet && echo "package checksums OK"
source "$W/env/bin/activate"
python -c "import numpy,scipy,jsonschema; print('venv OK')"
python --version
echo "STAGE ONLY: nothing submitted"
"""
SBATCH = r"""#!/bin/bash
#SBATCH --job-name=__NAME__
#SBATCH -A nsmext
#SBATCH --partition=__PART__
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=__PERNODE__
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  tasks: $SLURM_NTASKS"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1
python --version
cd "$W/job/verifypkg"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
D=/tmp/LPL_verify_$SLURM_JOB_ID; rm -rf $D; mkdir -p $D && cp -r trees/. $D/ && cp verify_case.py $D/ && echo "staged at $D on $(hostname)"
srun bash -c 'python cmd_worker.py --tasks tasks.json --base '$D' --out "'"$OUT"'" --claims "'"$OUT"'/claims" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__'
echo "end: $(date)"; ls "$OUT" | wc -l
rm -rf $D 2>/dev/null || true
"""


def git_files(git_dir: str, treeish: str):
    """(path, executable?, raw committed bytes) of every file under a git tree-ish, read with `git cat-file` (no line-end conversion)."""
    ls = subprocess.run(["git", "-C", git_dir, "ls-tree", "-r", "-z", treeish], capture_output=True, check=True).stdout
    entries = []
    for rec in ls.split(NUL):
        if not rec:
            continue
        meta, path = rec.split(TAB, 1)
        mode, typ, sha = meta.split(b" ")
        if typ == b"blob":
            entries.append((path.decode("utf-8"), mode == b"100755", sha.decode()))
    proc = subprocess.run(["git", "-C", git_dir, "cat-file", "--batch"], input=(NL.decode().join(e[2] for e in entries) + NL.decode()).encode(), capture_output=True, check=True)
    buf, pos, out = proc.stdout, 0, []
    for path, exe, sha in entries:
        nl = buf.index(NL, pos)
        head = buf[pos:nl].split(b" ")
        assert head[0].decode() == sha and head[1] == b"blob", (path, head)
        size = int(head[2])
        out.append((path, exe, buf[nl + 1:nl + 1 + size]))
        pos = nl + 1 + size + 1
    return out


def add_bytes(tf, arc, data: bytes, mode=0o644):
    ti = tarfile.TarInfo(arc)
    ti.size = len(data)
    ti.mode = mode
    tf.addfile(ti, io.BytesIO(data))


def tasks(with_v1=False, with_v4=False):
    unit = ["python", "-B", "-m", "unittest", "discover", "-s", "tests"]
    t = [{"id": "suite_retirement_new", "cwd": "new", "cmd": unit, "timeout": 3300},
         {"id": "suite_retirement_old", "cwd": "old", "cmd": unit, "timeout": 3300},
         {"id": "suite_policy_v3_new", "cwd": "new/tax_engine", "cmd": ["python", "-B", "-m", "unittest", "tests.test_policy_v3", "-v"], "timeout": 1800}]
    if with_v1:
        t.append({"id": "suite_retirement_v1", "cwd": "v1", "cmd": unit, "timeout": 3300})
    if with_v4:
        t.append({"id": "suite_retirement_v4", "cwd": "v4", "cmd": unit, "timeout": 3300})
        for c in CASES:
            n = c.split("_")[1]
            for s_ in SEEDS:
                t.append({"id": "v4_c%s_s%d" % (n, s_), "cwd": "v4", "cmd": ["python", "-B", "{BASE}/verify_case.py", "--engine", "{BASE}/v4", "--case", c, "--paths", "5", "--seed", str(s_),
                                                                              "--rows", "{OUT}/rows_v4_c%s_s%d.json" % (n, s_)], "timeout": 3000})
    for c in CASES:
        n = c.split("_")[1]
        for s in SEEDS:
            base = ["python", "-B", "{BASE}/verify_case.py", "--engine", "{BASE}/new", "--case", c, "--paths", "5", "--seed", str(s)]
            t.append({"id": "eqA_c%s_s%d" % (n, s), "cwd": "new", "cmd": base + ["--rows", "{OUT}/rows_eqA_c%s_s%d.json" % (n, s)], "timeout": 3000})
            t.append({"id": "eqB_c%s_s%d" % (n, s), "cwd": "new", "cmd": base + ["--rows", "{OUT}/rows_eqB_c%s_s%d.json" % (n, s)], "env": OFF, "timeout": 3000})
    for n in ("1", "5"):
        c = [x for x in CASES if x.startswith("case_%s_" % n)][0]
        t.append({"id": "poison_c%s" % n, "cwd": "new", "cmd": ["python", "-B", "{BASE}/verify_case.py", "--engine", "{BASE}/new", "--case", c, "--paths", "3", "--mode", "poison"], "timeout": 3000})
    for n in ("1", "2", "3", "5", "7"):
        c = [x for x in CASES if x.startswith("case_%s_" % n)][0]
        t.append({"id": "old_c%s_s%d" % (n, SEEDS[0]), "cwd": "old", "cmd": ["python", "-B", "{BASE}/verify_case.py", "--engine", "{BASE}/old", "--case", c, "--paths", "5", "--seed", str(SEEDS[0]),
                                                                       "--rows", "{OUT}/rows_old_c%s_s%d.json" % (n, SEEDS[0])], "timeout": 3000})
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", required=True)
    ap.add_argument("--old", required=True)
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--v1", help="optional git tree-ish of the V1 engine folder (its suite is run as a baseline)")
    ap.add_argument("--v4", help="optional git tree-ish of the V4 engine folder (V3 plus the path generator V3): its suite, and the same projections as V3 for an identity check")
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="LPL_v3proj")
    ap.add_argument("--partition", default="hm")
    ap.add_argument("--pernode", type=int, default=32)
    ap.add_argument("--wall", default="01:30:00")
    ap.add_argument("--seconds", type=int, default=4800)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="verifypkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.encode(), 0o755)
        sb = SBATCH.replace("__NAME__", a.name).replace("__PART__", a.partition).replace("__PERNODE__", str(a.pernode)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
        add_bytes(tf, "param/%s.sbatch" % a.name, sb.encode(), 0o755)
        for label, treeish in [("new", a.new), ("old", a.old)] + ([("v1", a.v1)] if a.v1 else []) + ([("v4", a.v4)] if a.v4 else []):
            for path, exe, data in git_files(a.git_dir, treeish):
                add_bytes(tf, "verifypkg/trees/%s/%s" % (label, path), data, 0o755 if exe else 0o644)
        add_bytes(tf, "verifypkg/tasks.json", json.dumps(tasks(bool(a.v1), bool(a.v4)), indent=1).encode())
        tf.add(str(ROOT / "pipeline" / "cmd_worker.py"), arcname="verifypkg/cmd_worker.py")
        tf.add(str(ROOT / "pipeline" / "verify_case.py"), arcname="verifypkg/verify_case.py")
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
    print("package %s %.0f MB (%d files), %d tasks" % (out, out.stat().st_size / 1e6, len(sums), len(tasks(bool(a.v1), bool(a.v4)))))


if __name__ == "__main__":
    main()
