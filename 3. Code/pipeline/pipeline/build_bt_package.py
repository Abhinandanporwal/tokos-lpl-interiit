"""BUILD a Param package that runs the unittest suite of each back-test bundle exactly as it will be committed on the branch backtest_engine_versions.  Submits nothing.

    python pipeline/build_bt_package.py --git-dir REPO --out loop/param_pkg/lpl_pkg_bt.tar --names LPL_bt_cpu:cpu

Trees: bt_v1 = b2800a4 (back-test 0.3.2) backtest_engine/ + transition_engine/;  bt_v2 = 8dacf81 (0.4.0) the same two folders;  bt_v3 = bt_v2 + loop/v6_work/overlay_bt.
Each tree also holds `tax_engine/` = the tax engine of retirement_engine_V6 ('s tax_engine/ + the data files of the overlay): not part of the branch, it is what BT_TAX_ENGINE points at, so the tax-provider tests run.
Tasks: the suite of each bundle (python -m unittest discover -s tests -v in backtest_engine/), once."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

from build_tax_suite_package import BOOT, SBATCH, read_blobs, tree_entries
from build_verify_package import NL, add_bytes

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ("backtest_engine", "transition_engine")
RET_TAX = "7b6cdb9:retirement_engine_V5/tax_engine"


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def overlay(root, prefix):
    return {prefix + f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_bt_cpu:cpu")
    ap.add_argument("--pernode", type=int, default=4)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6000)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    blobs, trees = {}, {}
    taxe = tree_entries(a.git_dir, RET_TAX)
    tax = {"tax_engine/" + p: [("tax_engine/" + p), s, x] for p, x, s in taxe}
    blobs.update(read_blobs(a.git_dir, {s for _, _, s in taxe}))
    ov_tax = overlay(ROOT / "loop" / "v6_work" / "overlay" / "tax_engine", "tax_engine/")      # the data change (both copies are the same bytes)
    for path, data in ov_tax.items():
        sha = gitsha(data)
        blobs[sha] = data
        tax[path] = [path, sha, False]
    for label, src in (("bt_v1", "b2800a4"), ("bt_v2", "8dacf81")):
        ents = []
        for f in FOLDERS:
            ents += [(f + "/" + p, x, s) for p, x, s in tree_entries(a.git_dir, "%s:%s" % (src, f))]
        blobs.update(read_blobs(a.git_dir, {s for _, _, s in ents} - set(blobs)))
        trees[label] = {p: [p, s, x] for p, x, s in ents}
    v3 = dict(trees["bt_v2"])
    for path, data in overlay(ROOT / "loop" / "v6_work" / "overlay_bt", "").items():
        sha = gitsha(data)
        blobs[sha] = data
        v3[path] = [path, sha, False]
    trees["bt_v3"] = v3
    trees = {k: list(v.values()) + list(tax.values()) for k, v in trees.items()}
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    for label in ("bt_v1", "bt_v2", "bt_v3"):
        tasks.append({"id": "suite_%s" % label, "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", label, "--subdir", "backtest_engine", "--out", "{OUT}/unused_%s.json" % label,
                                                                    "--exec-json", json.dumps(["env", "BT_TAX_ENGINE={ROOT}/../tax_engine", "python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])], "timeout": 5400})
    stage = Path(tempfile.mkdtemp(prefix="btpkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "bt-check").encode(), 0o755)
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
    print("package %s %.0f MB, %d tasks; files: v1 %d, v2 %d, v3 %d (each with %d tax-engine files)" % (out, out.stat().st_size / 1e6, len(tasks), len(trees["bt_v1"]), len(trees["bt_v2"]), len(trees["bt_v3"]), len(tax)))


if __name__ == "__main__":
    main()
