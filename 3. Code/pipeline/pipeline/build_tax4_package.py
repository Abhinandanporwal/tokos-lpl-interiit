"""BUILD a Param package that runs the WHOLE unittest suite of the tax engine on  as published and on  =  + the data change of 20 Nov 2026 (Social Security rows, RE-161), so the two can be compared test by test.  Submits nothing.

    python pipeline/build_tax4_package.py --git-dir REPO --base origin/tax_engine_versions:tax_engine_V3 --data loop/v6_work/data_out --out loop/param_pkg/lpl_pkg_tax4.tar --names LPL_tax4_cpu:cpu

Trees: v3 = the published folder (the research archive TAX_DATA_STANDARD/archive/ left out, as in every earlier tax-suite run: no test and no code reads it); v4 = v3 with TAX_DATA_FINAL/tax/ENGINE/current_values.csv, TAX_DATA_FINAL/MANIFEST.csv and the new change note replaced or added.
Tasks: the suite of each tree, once; plus a quick data check (row counts, the two files that changed, nothing else) per tree."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

from build_tax_suite_package import BOOT, SBATCH, EXCLUDE, read_blobs, tree_entries
from build_verify_package import NL, add_bytes

ROOT = Path(__file__).resolve().parent.parent


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--data", required=True, help="the data_out folder of make_ss_rows.py (holds TAX_DATA_FINAL/)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_tax4_cpu:cpu")
    ap.add_argument("--pernode", type=int, default=3)
    ap.add_argument("--wall", default="03:00:00")
    ap.add_argument("--seconds", type=int, default=10000)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ents = [e for e in tree_entries(a.git_dir, a.base) if not e[0].startswith(EXCLUDE)]
    blobs = dict(read_blobs(a.git_dir, {s for _, _, s in ents}))
    v3 = {p: [p, s, x] for p, x, s in ents}
    v4 = dict(v3)
    src = Path(a.data) / "TAX_DATA_FINAL"
    changed, added = [], []
    for f in sorted(x for x in src.rglob("*") if x.is_file()):
        rel = "TAX_DATA_FINAL/" + f.relative_to(src).as_posix()
        data = f.read_bytes()
        sha = gitsha(data)
        blobs[sha] = data
        (changed if rel in v4 else added).append(rel)
        v4[rel] = [rel, sha, False]
    trees = {"v3": list(v3.values()), "v4": list(v4.values())}
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import jsonschema;print(\"jsonschema\",jsonschema.__version__)'; nproc"], "timeout": 300}]
    for label in ("v3", "v4"):
        tasks.append({"id": "suite_%s" % label, "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", label, "--out", "{OUT}/res_%s.json" % label], "timeout": 9000})
    stage = Path(tempfile.mkdtemp(prefix="tax4pkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "tax4").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("__NAME__", name).replace("__PART__", part).replace("__PERNODE__", str(a.pernode)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, "taxsuite/blobs/" + sha, data)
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
    print("package %s %.0f MB, %d tasks; v3 %d files, v4 %d files; changed %s; added %s" % (out, out.stat().st_size / 1e6, len(tasks), len(v3), len(v4), changed, added))


if __name__ == "__main__":
    main()
