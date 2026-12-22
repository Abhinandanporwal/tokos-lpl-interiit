"""BUILD the Param package that checks retirement_engine_V5 (the state Social Security subtraction, RE-159) against.  Submits nothing.

    python pipeline/build_v5_package.py --git-dir REPO --overlay loop/v5_work/overlay --stage smoke|full --out loop/param_pkg/lpl_pkg_v5.tar --names LPL_v5check:hm --pernode 40

Trees: v4 = the committed folder retirement_engine_V4 of branch retirement_engine_versions (from `git cat-file`, exact bytes); v5 = v4 with the files of the overlay directory added or replaced.
Tasks (run by cmd_worker.py, one per core; every task rebuilds its own private copy of the tree):
  smoke  one call of the adapter on test case 1: where the federal result keeps the taxable Social Security figure, the keys of the state result
  full   sweep of the 51 jurisdictions, the Oregon hand check, 5 cases x 2 seeds x ( off,  subtract,), and the unittest suite of  and  one test module per task"""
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
V4 = "retirement_engine_versions:retirement_engine_V4"
CASES = ["case_1_single_retiree", "case_2_working_couple", "case_3_early_retired_couple_with_annuity", "case_5_rich_single_concentrated_stocks", "case_7_early_retired_couple_crypto_gold_529_annuity"]
SEEDS = [3, 7]


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def task(tid, label, command, timeout=3000):
    return {"id": tid, "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", label, "--out", "{OUT}/unused_%s.json" % tid, "--exec-json", json.dumps(command)], "timeout": timeout}


def suite_task(mod, side, label, timeout=5400):
    return {"id": "suite_ret.%s_%s" % (mod, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", label, "--out", "{OUT}/res_ret.%s_%s.json" % (mod, side),
                                                                       "--start", "tests", "--top", "none", "--pattern", mod + ".py"], "timeout": timeout}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--overlay", required=True)
    ap.add_argument("--stage", choices=["smoke", "full"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_v5check:hm")
    ap.add_argument("--pernode", type=int, default=40)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6600)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    v4 = tree_entries(a.git_dir, V4)
    blobs = dict(read_blobs(a.git_dir, {s for _, _, s in v4}))
    trees = {"v4": [[p, s, x] for p, x, s in v4]}
    v5 = {p: [p, s, x] for p, x, s in v4}
    ov = Path(a.overlay)
    for f in sorted(x for x in ov.rglob("*") if x.is_file() and "__pycache__" not in x.parts):
        rel = f.relative_to(ov).as_posix()
        data = f.read_bytes()                       # as written: a patched  file keeps its own line ends (CRLF), a new file is LF
        sha = gitsha(data)
        blobs[sha] = data
        v5[rel] = [rel, sha, False]
    trees["v5"] = list(v5.values())
    trees["v4x"] = trees["v4"] + [v5["tools/state_ss_check.py"]]          #  plus ONLY the check script (so the same script runs on;  ignores the setting)
    mods = {s: sorted(p[len("tests/"):-3] for p, _, _ in trees[s] if p.startswith("tests/") and "/" not in p[6:] and p.endswith(".py") and p[6:].startswith("test_")) for s in ("v4", "v5")}
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    if a.stage == "smoke":
        tasks.append(task("smoke", "v5", ["python", "-B", "tools/state_ss_check.py", "smoke"]))
    else:
        tasks.append(task("sweep", "v5", ["python", "-B", "tools/state_ss_check.py", "sweep"]))
        tasks.append(task("hand", "v5", ["python", "-B", "tools/state_ss_check.py", "hand"]))
        for c in CASES:
            n = c.split("_")[1]
            for s in SEEDS:
                for label, mode, tag in (("v5", "off", "v5off"), ("v5", "subtract", "v5sub"), ("v4x", "off", "v4")):
                    tasks.append(task("cases_c%s_s%d_%s" % (n, s, tag), label, ["python", "-B", "tools/state_ss_check.py", "cases", c, str(s), mode, "{OUT}/rows_c%s_s%d_%s.json" % (n, s, tag)], 3300))
        for m in mods["v5"]:
            if m in mods["v4"]:
                tasks.append(suite_task(m, "pre", "v4"))
            tasks.append(suite_task(m, "post", "v5"))
    stage = Path(tempfile.mkdtemp(prefix="v5pkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "v5-check").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("__NAME__", name).replace("__PART__", part).replace("__PERNODE__", str(min(a.pernode, len(tasks)))).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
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
    meta = {"ret." + m: {"changed": [], "only_before": [], "only_after": []} for m in mods["v5"] if m in mods["v4"]}
    out.with_suffix(".pairs.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    ov_files = sorted(f.relative_to(ov).as_posix() for f in ov.rglob("*") if f.is_file() and "__pycache__" not in f.parts)
    print("package %s %.0f MB, %d tasks (%d v4 modules, %d v5 modules); overlay files: %s" % (out, out.stat().st_size / 1e6, len(tasks), len(mods["v4"]), len(mods["v5"]), ov_files))

if __name__ == "__main__":
    main()
