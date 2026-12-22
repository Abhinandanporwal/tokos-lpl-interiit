"""BUILD a Param package that runs the WHOLE unittest suite of the tax engine on  as published and on  =  + the overlays of 21 Nov 2026 (loop/v7_work/overlay_tax + overlay_tax_extra), so the two can be compared test by test.  Submits nothing.

    python pipeline/build_tax5_package.py --git-dir REPO --base origin/tax_engine_versions:tax_engine_V4 --overlay loop/v7_work/overlay_tax --overlay loop/v7_work/overlay_tax_extra --out loop/param_pkg/lpl_pkg_tax5.tar --names LPL_tax9_hm:hm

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
SUITE = __import__("os").environ.get("LPL_SUITE_DIR", "taxsuite")      # M-067: each package may have its own folder under job/, so several suites can run at the same time


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--overlay", action="append", required=True, help="overlay folder(s): paths relative to the tax engine folder")
    ap.add_argument("--out", required=True)
    ap.add_argument("--data-assets", default="", help="folder staged as ASSET_DATA_V2/ in a third tree (local data, never committed)")
    ap.add_argument("--data-costs", default="", help="folder staged as annual_tax/COSTS_V2/ in the third tree")
    ap.add_argument("--names", default="LPL_tax9_hm:hm")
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
    changed, added = [], []
    for ov in a.overlay:
        root = Path(ov)
        for f in sorted(x for x in root.rglob("*") if x.is_file() and "__pycache__" not in x.parts):
            rel = f.relative_to(root).as_posix()
            data = f.read_bytes()
            sha = gitsha(data)
            blobs[sha] = data
            (changed if rel in v4 else added).append(rel)
            v4[rel] = [rel, sha, False]
    trees = {"v4": list(v3.values()), "v5": list(v4.values())}
    if a.data_assets:
        v5d = dict(v4)
        for src, prefix in ((a.data_assets, "ASSET_DATA_V2/"), (a.data_costs, "annual_tax/COSTS_V2/")):
            if not src:
                continue
            root = Path(src)
            for f in sorted(x for x in root.rglob("*") if x.is_file() and "__pycache__" not in x.parts):
                data = f.read_bytes()
                sha = gitsha(data)
                blobs[sha] = data
                rel = prefix + f.relative_to(root).as_posix()
                v5d[rel] = [rel, sha, False]
        trees["v5d"] = list(v5d.values())
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import jsonschema;print(\"jsonschema\",jsonschema.__version__)'; nproc"], "timeout": 300}]
    for label in (("v4", "v5", "v5d") if a.data_assets else ("v4", "v5")):
        tasks.append({"id": "suite_%s" % label, "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", label, "--out", "{OUT}/res_%s.json" % label], "timeout": 9000})
    stage = Path(tempfile.mkdtemp(prefix="tax9pkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "tax9").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("job/taxsuite", "job/" + SUITE).replace("__NAME__", name).replace("__PART__", part).replace("__PERNODE__", str(a.pernode)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, SUITE + "/blobs/" + sha, data)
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
    print("package %s %.0f MB, %d tasks; v3 %d files, v4 %d files; changed %s; added %s" % (out, out.stat().st_size / 1e6, len(tasks), len(v3), len(v4), changed, added))


if __name__ == "__main__":
    main()
