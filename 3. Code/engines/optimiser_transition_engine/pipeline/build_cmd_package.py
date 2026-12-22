"""BUILD Param packages for the generic command runner (D-053).  Submits nothing.

    python pipeline/build_cmd_package.py data --tree-src TREE_DIR --clients CLIENTS_DIR --out loop/param_pkg/lpl_pkg_cmddata.tar
    python pipeline/build_cmd_package.py run --tree v2=DIR --tree v3=DIR --tasks tasks.json --name LPL_cmd --partition hm --nodes 2 --out loop/param_pkg/lpl_pkg_cmdrun.tar [--wall 01:00:00]

`data` = the big shared data, uploaded ONCE: ASSET_DATA_V2, TAX_DATA_STANDARD (without its 650 MB `archive` folder, which no code reads), TAX_DATA_FINAL, the 100 clients.
`run`  = the code trees (annual_tax, tests, tools, examples, Persona, CI_PI, docs: no data folders, no stress or outputs), the task list, the worker and the sbatch script; the data folders are linked into every tree on the compute node.
Everything is under `cmdpkg/`, so it does not overwrite the files of the other Param jobs."""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOT = """#!/bin/bash
set -euo pipefail
W=${LPL_WORK:-/scratch/$USER/LPL_work}
cd "$W/job"
echo "== verify package"; sha256sum -c SHA256SUMS --quiet && echo "package checksums OK"
source "$W/env/bin/activate"
python -c "import numpy,scipy,jsonschema; print('venv OK')"
ls cmdpkg/shared 2>/dev/null | tr '\\n' ' '; echo
echo "STAGE ONLY: nothing submitted"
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
echo "host: $(hostname)  start: $(date)  nodes: $SLURM_JOB_NUM_NODES  tasks: $SLURM_NTASKS"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1
cd "$W/job/cmdpkg"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
# per node: a private copy of the code trees and the small data (the tests write into their tree); ASSET_DATA_V2 stays on the shared disk
srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash -c 'D=/tmp/LPL_cmd_'$SLURM_JOB_ID'; rm -rf $D; mkdir -p $D && cp -r trees/. $D/ && cp -r shared/TAX_DATA_STANDARD shared/TAX_DATA_FINAL shared/CLIENTS_100 $D/ && for t in $D/*/; do case "$t" in *TAX_DATA*|*CLIENTS_100*) ;; *) ln -s $D/TAX_DATA_STANDARD $t/TAX_DATA_STANDARD; ln -s $D/TAX_DATA_FINAL $t/TAX_DATA_FINAL; ln -s '"$W"'/job/cmdpkg/shared/ASSET_DATA_V2 $t/ASSET_DATA_V2;; esac; done; echo "$(hostname) staged"' | sort | uniq -c | head -3
srun bash -c 'D=/tmp/LPL_cmd_'$SLURM_JOB_ID'; python cmd_worker.py --tasks tasks.json --base $D --out "'"$OUT"'" --claims "'"$OUT"'/claims" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__'
echo "end: $(date)"; ls "$OUT" | wc -l
srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash -c 'rm -rf /tmp/LPL_cmd_'$SLURM_JOB_ID' 2>/dev/null || true'
"""
SKIP = {"__pycache__", "outputs", "stress", ".pytest_cache", "TAX_DATA_STANDARD", "TAX_DATA_FINAL", "ASSET_DATA_V2", ".git"}


def add_tree(tf, src: Path, arc: str, skip=SKIP, skip_top=()):
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in skip for part in rel.parts) or (rel.parts and rel.parts[0] in skip_top):
            continue
        if p.is_file():
            ti = tf.gettarinfo(str(p), arcname=f"{arc}/{rel.as_posix()}")
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            ti.mode = 0o755 if p.suffix in (".sh", ".sbatch") else 0o644
            with open(p, "rb") as fh:
                tf.addfile(ti, fh)


def add_bytes(tf, arc, data: bytes, mode=0o644):
    import io
    ti = tarfile.TarInfo(arc)
    ti.size = len(data)
    ti.mode = mode
    tf.addfile(ti, io.BytesIO(data))


def finish(out, build):
    """build(tf, sums) adds files; SHA256SUMS of everything is appended"""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="cmdpkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        build(tf)
    sums = []
    with tarfile.open(inner) as tf:
        for m in tf.getmembers():
            if m.isfile():
                sums.append(hashlib.sha256(tf.extractfile(m).read()).hexdigest() + "  " + m.name)
    with tarfile.open(out, "w") as o:
        with tarfile.open(inner) as tf:
            for m in tf.getmembers():
                o.addfile(m, tf.extractfile(m) if m.isfile() else None)
        add_bytes(o, "SHA256SUMS", ("\n".join(sums) + "\n").encode())
    shutil.rmtree(stage, ignore_errors=True)
    print(f"package {out} {out.stat().st_size/1e6:.0f} MB ({len(sums)} files)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="what", required=True)
    d = sub.add_parser("data")
    d.add_argument("--tree-src", required=True)
    d.add_argument("--clients", required=True)
    d.add_argument("--out", required=True)
    r = sub.add_parser("run")
    r.add_argument("--tree", action="append", required=True, help="NAME=DIR")
    r.add_argument("--tasks", required=True)
    r.add_argument("--name", default="LPL_cmd")
    r.add_argument("--partition", default="cpu")
    r.add_argument("--nodes", type=int, default=2)
    r.add_argument("--pernode", type=int, default=48)
    r.add_argument("--wall", default="01:00:00")
    r.add_argument("--seconds", type=int, default=3300)
    r.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.what == "data":
        src, cl = Path(a.tree_src), Path(a.clients)

        def build(tf):
            add_bytes(tf, "param/bootstrap.sh", BOOT.encode(), 0o755)
            add_tree(tf, src / "ASSET_DATA_V2", "cmdpkg/shared/ASSET_DATA_V2", skip={"__pycache__"})
            add_tree(tf, src / "TAX_DATA_STANDARD", "cmdpkg/shared/TAX_DATA_STANDARD", skip={"archive", "__pycache__"})
            add_tree(tf, src / "TAX_DATA_FINAL", "cmdpkg/shared/TAX_DATA_FINAL", skip={"__pycache__"})
            for f in ("all_personas.json", "all_ci.json"):
                tf.add(str(cl / f), arcname=f"cmdpkg/shared/CLIENTS_100/{f}")
        finish(a.out, build)
    else:
        trees = [x.split("=", 1) for x in a.tree]

        def build(tf):
            add_bytes(tf, "param/bootstrap.sh", BOOT.encode(), 0o755)
            sb = SBATCH.replace("__NAME__", a.name).replace("__PART__", a.partition).replace("__NODES__", str(a.nodes)).replace("__PERNODE__", str(a.pernode)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
            add_bytes(tf, f"param/{a.name}.sbatch", sb.encode(), 0o755)
            for name, dirp in trees:
                add_tree(tf, Path(dirp), f"cmdpkg/trees/{name}")
            tf.add(str(Path(a.tasks)), arcname="cmdpkg/tasks.json")
            tf.add(str(ROOT / "pipeline" / "cmd_worker.py"), arcname="cmdpkg/cmd_worker.py")
        finish(a.out, build)


if __name__ == "__main__":
    main()
