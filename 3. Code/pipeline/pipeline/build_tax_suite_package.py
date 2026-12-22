"""BUILD the Param package that tests the privacy scrub on the tax-engine branches (20 Nov, option 2): the whole unittest suite of every engine tree BEFORE and AFTER the scrub commit, compared test by test.  Submits nothing.

    python pipeline/build_tax_suite_package.py --git-dir REPO --out loop/param_pkg/lpl_pkg_taxsuite.tar

Pairs (before = the commit before the scrub / the deleted source branch head; after = the pushed head):
  p2_V1  tax_person2 annual_tax_engine      b897b4f -> 6b91057      p2_V2  annual_tax_engine_V2   56fcc06 -> 6b91057      p2_V3  annual_tax_engine_V3   04d3fa5 -> 6b91057
  p1     tax_person1 annual_tax_engine      45a7398 -> 9a68753      p3     tax_person3            5409ace -> 8a63d98      add    add-annual-tax-engine  78d6406 -> 303a2eb
Files are read with `git cat-file` (committed bytes, LF).  The research archive TAX_DATA_STANDARD/archive/ is left out of EVERY tree, before and after alike (no test and no engine code reads it; the  and  folders were
published without it).  Each file is stored once, by its git blob id (blobs/<sha1>); trees.json lists path, blob, executable bit per tree; the task script rebuilds a private copy of a tree on the node."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from build_verify_package import NL, NUL, TAB, add_bytes

ROOT = Path(__file__).resolve().parent.parent
PAIRS = [("p2_V1", "b897b4f:annual_tax_engine", "6b91057:annual_tax_engine"),
         ("p2_V2", "56fcc06:annual_tax_engine", "6b91057:annual_tax_engine_V2"),
         ("p2_V3", "04d3fa5:annual_tax_engine", "6b91057:annual_tax_engine_V3"),
         ("p1", "45a7398:annual_tax_engine", "9a68753:annual_tax_engine"),
         ("p3", "5409ace:annual_tax_engine", "8a63d98:annual_tax_engine"),
         ("add", "78d6406:annual_tax_engine", "303a2eb:annual_tax_engine")]
EXCLUDE = "TAX_DATA_STANDARD/archive/"
BOOT = """#!/bin/bash
set -euo pipefail
W=${LPL_WORK:-/scratch/$USER/LPL_work}
cd "$W/job"
echo "== tax-suite package"; sha256sum -c SHA256SUMS --quiet && echo "package checksums OK"
source "$W/env/bin/activate"
python -c "import jsonschema; print('venv OK, jsonschema', jsonschema.__version__)"
python --version
git --version || echo "NO git on this host"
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
cd "$W/job/taxsuite"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
srun bash -c 'python cmd_worker.py --tasks tasks.json --base "'"$PWD"'" --out "'"$OUT"'" --claims "'"$OUT"'/claims" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__'
echo "end: $(date)"; ls "$OUT" | wc -l
"""


def tree_entries(git_dir, treeish):
    """[(path, executable?, blob sha1)] of every blob under a tree-ish."""
    ls = subprocess.run(["git", "-C", git_dir, "ls-tree", "-r", "-z", treeish], capture_output=True, check=True).stdout
    out = []
    for rec in ls.split(NUL):
        if rec:
            meta, path = rec.split(TAB, 1)
            mode, typ, sha = meta.split(b" ")
            if typ == b"blob":
                out.append((path.decode("utf-8"), mode == b"100755", sha.decode()))
    return out


def read_blobs(git_dir, shas):
    shas = sorted(shas)
    proc = subprocess.run(["git", "-C", git_dir, "cat-file", "--batch"], input=(NL.decode().join(shas) + NL.decode()).encode(), capture_output=True, check=True)
    buf, pos = proc.stdout, 0
    for sha in shas:
        nl = buf.index(NL, pos)
        head = buf[pos:nl].split(b" ")
        assert head[0].decode() == sha and head[1] == b"blob", head
        size = int(head[2])
        yield sha, buf[nl + 1:nl + 1 + size]
        pos = nl + 1 + size + 1


def tasks():
    t = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import jsonschema;print(\"jsonschema\",jsonschema.__version__)'; git --version; nproc; free -g | head -2"], "timeout": 300}]
    for label, _, _ in PAIRS:
        for side in ("pre", "post"):
            t.append({"id": "suite_%s_%s" % (label, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "%s_%s" % (label, side),
                                                                          "--out", "{OUT}/res_%s_%s.json" % (label, side)], "timeout": 6000})
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_taxsuite_hm:hm,LPL_taxsuite_cpu:cpu", help="NAME:PARTITION,... one sbatch script per entry")
    ap.add_argument("--pernode", type=int, default=13)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6600)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    trees, meta, blobs = {}, {}, set()
    for label, pre, post in PAIRS:
        sides = {}
        for side, ish in (("pre", pre), ("post", post)):
            full = subprocess.run(["git", "-C", a.git_dir, "rev-parse", ish], capture_output=True, text=True, check=True).stdout.strip()
            ents = tree_entries(a.git_dir, ish)
            kept = [e for e in ents if not e[0].startswith(EXCLUDE)]
            trees["%s_%s" % (label, side)] = [[p, s, x] for p, x, s in kept]
            blobs.update(s for _, _, s in kept)
            sides[side] = {"treeish": ish, "tree_object": full, "files": len(kept), "left_out_archive_files": len(ents) - len(kept)}
        pre_map = {p: s for p, _, s in tree_entries(a.git_dir, pre) if not p.startswith(EXCLUDE)}
        post_map = {p: s for p, _, s in tree_entries(a.git_dir, post) if not p.startswith(EXCLUDE)}
        sides["changed"] = sorted(p for p in pre_map if p in post_map and pre_map[p] != post_map[p])
        sides["only_before"] = sorted(set(pre_map) - set(post_map))
        sides["only_after"] = sorted(set(post_map) - set(pre_map))
        meta[label] = sides
        print("%-6s files %d / %d, changed by the scrub %d, only before %d, only after %d" % (label, sides["pre"]["files"], sides["post"]["files"], len(sides["changed"]), len(sides["only_before"]), len(sides["only_after"])))
    stage = Path(tempfile.mkdtemp(prefix="taxsuite_"))
    inner = stage / "inner.tar"
    nbytes = 0
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("__NAME__", name).replace("__PART__", part).replace("__PERNODE__", str(a.pernode)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in read_blobs(a.git_dir, blobs):
            add_bytes(tf, "taxsuite/blobs/" + sha, data)
            nbytes += len(data)
        add_bytes(tf, "taxsuite/trees.json", json.dumps(trees).encode())
        add_bytes(tf, "taxsuite/tasks.json", json.dumps(tasks(), indent=1).encode())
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
    (out.with_suffix(".pairs.json")).write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("package %s %.0f MB (%d unique blobs, %.0f MB of file content, %d tasks)" % (out, out.stat().st_size / 1e6, len(blobs), nbytes / 1e6, len(tasks())))


if __name__ == "__main__":
    main()
