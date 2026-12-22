"""BUILD the Param package for the path-chunked projection (D-052).  Submits nothing.

    python pipeline/build_proj_package.py ROWS.jsonl --out loop/param_pkg/lpl_pkg_proj.tar --name LPL_proj --partition hm --nodes 41 --paths 2250 --chunk 45 [--limit N] [--wall 02:00:00]

Package = projpkg/{engine (merged retirement engine + tax engine, trimmed), pipeline (worker, metrics, gates), data (persona 0.12.0 + CI + chosen PI per client), tasks.json} + param/bootstrap.sh + param/<name>.sbatch.
Everything is under `projpkg/` so that uploading it does not overwrite the files of the optimiser jobs (pipeline/, clients/, engines/)."""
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
STAGE_ENGINE = ROOT / "loop" / "proj_pkg_stage" / "engine"

BOOTSTRAP = r'''#!/bin/bash
set -euo pipefail
W=${LPL_WORK:-/scratch/$USER/LPL_work}
cd "$W/job"
echo "== verify package"; sha256sum -c SHA256SUMS --quiet && echo "package checksums OK"
source "$W/env/bin/activate"
python -c "import numpy,scipy,jsonschema; print('venv OK (numpy, scipy, jsonschema)')"
cd projpkg && PYTHONPATH="$PWD/engine:$PWD/pipeline" python -c "import retirement, pi_metrics, gates; from retirement import path_generator; print('projection engine import OK')"
echo "== idle nodes (read-only)"; sinfo -h -p cpu -o "cpu idle=%D" -t idle; sinfo -h -p hm -o "hm idle=%D" -t idle
echo "STAGE ONLY: nothing submitted"
'''

SBATCH = r'''#!/bin/bash
#SBATCH --job-name=__NAME__
#SBATCH -A nsmext
#SBATCH --partition=__PART__
#SBATCH --nodes=__NODES__
#SBATCH --ntasks-per-node=48
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  nodes: $SLURM_JOB_NUM_NODES  tasks: $SLURM_NTASKS"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1
cd "$W/job/projpkg"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
# one copy of the engine and data per NODE in /tmp (the policy tables are read by every worker of the node)
srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash -c 'rm -rf /tmp/LPL_pj_'$SLURM_JOB_ID' && mkdir -p /tmp/LPL_pj_'$SLURM_JOB_ID' && cp -r engine pipeline data tasks.json /tmp/LPL_pj_'$SLURM_JOB_ID' && echo "$(hostname) copied"' | sort | uniq -c | head -3
srun bash -c 'D=/tmp/LPL_pj_'$SLURM_JOB_ID'; python $D/pipeline/proj_worker.py --engine $D/engine --data $D/data --tasks $D/tasks.json --out "'"$OUT"'" --claims "'"$OUT"'/claims" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__ --seed __SEED__'
echo "end: $(date)"; ls "$OUT" | head -3; ls "$OUT/claims" | wc -l
srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash -c 'rm -rf /tmp/LPL_pj_'$SLURM_JOB_ID' 2>/dev/null || true'
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="?", default="")
    ap.add_argument("--src", action="append", default=[], help="PREFIX=rows.jsonl (repeatable): several windows in one job; client ids become PREFIX_CLxxx")
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="LPL_proj")
    ap.add_argument("--partition", default="cpu")
    ap.add_argument("--nodes", type=int, default=2)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6600)
    ap.add_argument("--paths", type=int, default=2250)
    ap.add_argument("--chunk", type=int, default=45)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    import e2e_eval as E
    srcs = [x.split("=", 1) for x in a.src] or [("", a.rows)]
    rows = {}
    for prefix, path in srcs:
        got = {}
        for line in open(path, encoding="utf-8"):
            try:
                r = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if r.get("kind") == "client" and r.get("ok") and r.get("best_pi") and r["client"].startswith("CL") and r["client"].endswith("__C"):
                got.setdefault(r["client"].rsplit("__", 1)[0], r)
        for cid, r in got.items():
            rows[(prefix + "_" + cid) if prefix else cid] = r
    ids = sorted(rows)[: a.limit or None]
    stage = Path(tempfile.mkdtemp(prefix="projpkg_"))
    pk = stage / "projpkg"
    (pk / "data").mkdir(parents=True)
    (pk / "pipeline").mkdir()
    for f in ("proj_worker.py", "pi_metrics.py", "gates.py", "gen_fast.py"):      # proj_worker.py imports gen_fast (opt-in  generator options, all off by default)
        shutil.copy2(ROOT / "pipeline" / f, pk / "pipeline" / f)
    shutil.copytree(STAGE_ENGINE, pk / "engine", ignore=shutil.ignore_patterns("__pycache__"))
    for cid in ids:
        ci, persona = E.load_client(cid.split("_", 1)[1] if (a.src and "_" in cid) else cid, "")
        json.dump(E.to_0120(persona), open(pk / "data" / f"{cid}.persona.json", "w", encoding="utf-8"))
        json.dump(ci, open(pk / "data" / f"{cid}.ci.json", "w", encoding="utf-8"))
        json.dump(rows[cid]["best_pi"], open(pk / "data" / f"{cid}.pi.json", "w", encoding="utf-8"))
    n_chunks = -(-a.paths // a.chunk)
    tasks = [{"client": c, "chunk": k, "n": a.chunk} for k in range(n_chunks) for c in ids]          # chunk-major: an early stop leaves every client with some paths
    json.dump(tasks, open(pk / "tasks.json", "w"))
    (stage / "param").mkdir()
    (stage / "param" / "bootstrap.sh").write_text(BOOTSTRAP, encoding="utf-8", newline="\n")
    sb = SBATCH.replace("__NAME__", a.name).replace("__PART__", a.partition).replace("__NODES__", str(a.nodes)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds)).replace("__SEED__", str(a.seed))
    (stage / "param" / f"{a.name}.sbatch").write_text(sb, encoding="utf-8", newline="\n")
    sums = []
    for p in sorted(stage.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS":
            rel = p.relative_to(stage).as_posix()
            sums.append(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + rel)
    (stage / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w") as tf:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                ti = tf.gettarinfo(str(p), arcname=p.relative_to(stage).as_posix())
                ti.mode = 0o755 if p.suffix in (".sh", ".sbatch") else 0o644
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = ""
                with open(p, "rb") as fh:
                    tf.addfile(ti, fh)
    shutil.rmtree(stage, ignore_errors=True)
    print(f"package {out} {out.stat().st_size/1e6:.0f} MB: {len(ids)} clients x {n_chunks} chunks of {a.chunk} paths = {len(tasks)} tasks; {a.nodes} nodes on {a.partition}; script param/{a.name}.sbatch")


if __name__ == "__main__":
    main()
