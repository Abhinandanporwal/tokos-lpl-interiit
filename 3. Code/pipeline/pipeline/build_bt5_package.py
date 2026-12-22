"""BUILD a Param package that runs the unittest suite of back-test  as pushed (with the tax engine  beside it) and of  =  + loop/work/overlay_bt5 (minus drop_bt5.json) with the tax engine  beside it (BT_TAX_ENGINE).  Submits nothing.

    python pipeline/build_bt5_package.py --git-dir REPO --out loop/param_pkg/lpl_pkg_bt5.tar --names LPL_bt5_cpu:cpu

Trees: bt_v4 = origin/backtest_engine_versions:backtest_engine_V4; bt_v5 = bt_v4 + overlay_bt5 minus the dropped files.
`tax_engine/`: bt_v4 gets the tax engine  (branch tax_engine_versions), bt_v5 gets  + overlay_tax6 =: not part of the branch, it is what BT_TAX_ENGINE points at."""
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
SUITE = __import__("os").environ.get("LPL_SUITE_DIR", "taxsuite")      # M-067: each package may have its own folder under job/, so several suites can run at the same time
TAX5 = "origin/tax_engine_versions:tax_engine_V5"
BT4 = "origin/backtest_engine_versions:backtest_engine_V4"


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def overlay(root, prefix):
    return {prefix + f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_bt5_cpu:cpu")
    ap.add_argument("--pernode", type=int, default=2)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6000)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    blobs = {}
    taxe = tree_entries(a.git_dir, TAX5)
    tax5 = {"tax_engine/" + p: ["tax_engine/" + p, s, x] for p, x, s in taxe}
    blobs.update(read_blobs(a.git_dir, {s for _, _, s in taxe}))
    tax6 = dict(tax5)
    for path, data in overlay(ROOT / "loop" / "work" / "overlay_tax6", "tax_engine/").items():
        sha = gitsha(data)
        blobs[sha] = data
        tax6[path] = [path, sha, False]
    ents = tree_entries(a.git_dir, BT4)
    blobs.update(read_blobs(a.git_dir, {s for _, _, s in ents} - set(blobs)))
    v4 = {p: [p, s, x] for p, x, s in ents}
    v5 = dict(v4)
    for p in json.loads((ROOT / "loop" / "work" / "drop_bt5.json").read_text(encoding="utf-8")):
        v5.pop(p, None)
    for path, data in overlay(ROOT / "loop" / "work" / "overlay_bt5", "").items():
        sha = gitsha(data)
        blobs[sha] = data
        v5[path] = [path, sha, False]
    trees = {"bt_v4": list(v4.values()) + list(tax5.values()), "bt_v5": list(v5.values()) + list(tax6.values())}
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    for label in ("bt_v4", "bt_v5"):
        tasks.append({"id": "suite_%s" % label, "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", label, "--subdir", "backtest_engine", "--out", "{OUT}/unused_%s.json" % label,
                                                                    "--exec-json", json.dumps(["env", "BT_TAX_ENGINE={ROOT}/../tax_engine", "python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])], "timeout": 5400})
    stage = Path(tempfile.mkdtemp(prefix="bt5pkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "bt5-check").encode(), 0o755)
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
    print("package %s %.0f MB, %d tasks; v4 %d files, v5 %d files, tax engine v5 %d / v6 %d files" % (out, out.stat().st_size / 1e6, len(tasks), len(v4), len(v5), len(tax5), len(tax6)))


if __name__ == "__main__":
    main()
