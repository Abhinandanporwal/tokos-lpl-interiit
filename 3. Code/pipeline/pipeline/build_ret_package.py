"""BUILD a Param package that checks a retirement-engine version made of a COMMITTED base plus an overlay (files added or replaced).  Submits nothing.

    python pipeline/build_ret_package.py --git-dir REPO --base 7b6cdb9:retirement_engine_V5 --overlay loop/v6_work/overlay --inputs loop/v6_work/inputs --stage sweep2 --out loop/param_pkg/lpl_pkg_ret.tar --names LPL_ret_cpu:cpu --pernode 8

Trees: `base` = the committed folder (git cat-file bytes); `new` = base with the overlay files added or replaced (a patched file keeps its own line ends: the overlay is read as written).
Stages:
  sweep2   the 51-state sweep with the personas of --inputs (sweep_single.persona.json, sweep_mfj.persona.json) on `base` and on `new`
  full     sweep (default personas and senior personas), the Oregon hand check, per-state hand checks of tools/state_ss_check.py `states`, 5 cases x 2 seeds (base, new off, new on), and the unittest suite one module per task, base and new
Everything is under taxsuite/ (the shared task machinery): inputs are copied to taxsuite/inputs/."""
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
    ap.add_argument("--base", required=True)
    ap.add_argument("--overlay", required=True)
    ap.add_argument("--inputs", default="")
    ap.add_argument("--stage", choices=["sweep2", "split", "v6", "v7", "full"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_ret_cpu:cpu")
    ap.add_argument("--pernode", type=int, default=44)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6600)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    base = tree_entries(a.git_dir, a.base)
    blobs = dict(read_blobs(a.git_dir, {s for _, _, s in base}))
    trees = {"base": [[p, s, x] for p, x, s in base]}
    new = {p: [p, s, x] for p, x, s in base}
    ov = Path(a.overlay)
    ov_files = sorted(f for f in ov.rglob("*") if f.is_file() and "__pycache__" not in f.parts)
    for f in ov_files:
        rel = f.relative_to(ov).as_posix()
        data = f.read_bytes()
        sha = gitsha(data)
        blobs[sha] = data
        new[rel] = [rel, sha, False]
    trees["new"] = list(new.values())
    inputs = sorted(Path(a.inputs).iterdir()) if a.inputs else []
    mods = {s: sorted(p[len("tests/"):-3] for p, _, _ in trees[s] if p.startswith("tests/") and "/" not in p[6:] and p.endswith(".py") and p[6:].startswith("test_")) for s in ("base", "new")}
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    sw = ["python", "-B", "tools/state_ss_check.py", "sweep", "--single", "{BASE}/inputs/sweep_single.persona.json", "--mfj", "{BASE}/inputs/sweep_mfj.persona.json"]
    if a.stage == "sweep2":
        tasks.append(task("sweep_senior_new", "new", sw))
    elif a.stage == "v7":
        #  against  (both with every setting at its default): senior sweeps before and after, the default sweep, the Oregon hand check, 5 cases x 2 seeds on both, every test module before and after
        tasks.append(task("sweep_senior_base", "base", sw))
        tasks.append(task("sweep_senior_new", "new", sw))
        tasks.append(task("sweep_default_base", "base", ["python", "-B", "tools/state_ss_check.py", "sweep"]))
        tasks.append(task("sweep_default_new", "new", ["python", "-B", "tools/state_ss_check.py", "sweep"]))
        tasks.append(task("hand_oregon", "new", ["python", "-B", "tools/state_ss_check.py", "hand"]))
        for c in CASES:
            n = c.split("_")[1]
            for s in SEEDS:
                for label, tag in (("base", "base"), ("new", "new")):
                    tasks.append(task("cases_c%s_s%d_%s" % (n, s, tag), label, ["python", "-B", "tools/state_ss_check.py", "cases", c, str(s), "subtract", "{OUT}/rows_c%s_s%d_%s.json" % (n, s, tag)], 3300))
        for m in mods["new"]:
            if m in mods["base"]:
                tasks.append(suite_task(m, "pre", "base"))
            tasks.append(suite_task(m, "post", "new"))
    elif a.stage == "v6":
        tasks.append(task("sweep_senior_new", "new", sw))
        tasks.append(task("sweep_default_new", "new", ["python", "-B", "tools/state_ss_check.py", "sweep"]))
        tasks.append(task("hand_oregon", "new", ["python", "-B", "tools/state_ss_check.py", "hand"]))
        for m in ("test_state_ss_rules_v6", "test_state_age65_split", "test_state_social_security"):
            tasks.append(suite_task(m, "post", "new"))
    elif a.stage == "split":
        tasks.append(task("sweep_senior_new", "new", sw))
        for m in ("test_state_age65_split", "test_state_social_security"):
            tasks.append(suite_task(m, "post", "new"))
    else:
        tasks.append(task("sweep_senior_new", "new", sw))
        tasks.append(task("sweep_default_new", "new", ["python", "-B", "tools/state_ss_check.py", "sweep"]))
        tasks.append(task("hand_oregon", "new", ["python", "-B", "tools/state_ss_check.py", "hand"]))
        for c in CASES:
            n = c.split("_")[1]
            for s in SEEDS:
                for label, mode, tag in (("base", "off", "base"), ("new", "off", "newoff"), ("new", "subtract", "newon")):
                    tasks.append(task("cases_c%s_s%d_%s" % (n, s, tag), label, ["python", "-B", "tools/state_ss_check.py", "cases", c, str(s), mode, "{OUT}/rows_c%s_s%d_%s.json" % (n, s, tag)], 3300))
        for m in mods["new"]:
            if m in mods["base"]:
                tasks.append(suite_task(m, "pre", "base"))
            tasks.append(suite_task(m, "post", "new"))
    stage = Path(tempfile.mkdtemp(prefix="retpkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "ret-check").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("job/taxsuite", "job/" + SUITE).replace("__NAME__", name).replace("__PART__", part).replace("__PERNODE__", str(min(a.pernode, len(tasks)))).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, SUITE + "/blobs/" + sha, data)
        for f in inputs:
            add_bytes(tf, SUITE + "/inputs/" + f.name, f.read_bytes())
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
    meta = {"ret." + m: {"changed": [], "only_before": [], "only_after": []} for m in mods["new"] if m in mods["base"]}
    out.with_suffix(".pairs.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("package %s %.0f MB, %d tasks; overlay files: %s" % (out, out.stat().st_size / 1e6, len(tasks), [f.relative_to(ov).as_posix() for f in ov_files]))


if __name__ == "__main__":
    main()
