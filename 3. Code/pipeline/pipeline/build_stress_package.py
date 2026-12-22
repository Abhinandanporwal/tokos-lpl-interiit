"""BUILD the command package of the stress-test wave 1 (2 Dec 2026): the test suites of the engines BEFORE and AFTER the rebalancing change, run on the lab desktops (CPython 3.14, a different platform from the laptop and Param).
Submits nothing. The result is a Param-style package (blobs by git id, trees.json, tasks.json) that build_hub_cmd_job.py turns into a hub job (ONE hub line = ONE task) and capsubmit.py submits under the 400-core cap.

    python pipeline/build_stress_package.py --git-dir../repository --out loop/param_pkg/lpl_pkg_stress1.tar --durations loop/v32_work/res

Trees (label: git tree-ish): ret25 / ret26 (retirement before / after), cmp31 / cmp32 (comparison bundle: comparison + back-test + retirement inside), e2e16 / e2e17 (pipeline), tr23 (optimiser  folder: its transition engine tests), tax13 (tax engine).
Each task runs several test files of one tree in ONE PROCESS PER FILE (`unittest discover -s tests -p <file>`), the files packed into lines of about LINE_SECONDS laptop seconds (known from the laptop runs; unknown files count FILE_DEFAULT s).
The synthetic annuity package is shipped (`--no-synth` leaves it out: the tests that need it then skip); the data roots of the optimiser are not (its own suite is not in this wave)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
from pathlib import Path

import param_synth as PS

from build_tax_suite_package import read_blobs, tree_entries
from build_verify_package import NL, add_bytes

ROOT = Path(__file__).resolve().parent.parent
LINE_SECONDS = 200.0
FILE_DEFAULT = 20.0
TREES = {
    "ret25": "origin/retirement_engine_versions:retirement_engine_V25",
    "ret26": "origin/retirement_engine_versions:retirement_engine_V26",
    "cmp31": "origin/comparison_engine_versions:comparison_engine_V31",
    "cmp32": "origin/comparison_engine_versions:comparison_engine_V32",
    "bt16": "origin/backtest_engine_versions:backtest_engine_V16",
    "bt17": "origin/backtest_engine_versions:backtest_engine_V17",
    "ret27": "origin/retirement_engine_versions:retirement_engine_V27",
    "cmp33": "origin/comparison_engine_versions:comparison_engine_V33",
    "bt18": "origin/backtest_engine_versions:backtest_engine_V18",
    "e2e18": "origin/end_to_end_pipeline_versions:end_to_end_pipeline_V18",
    "tr24": "origin/optimiser_transition_engine_versions:optimiser_transition_engine_V24",
    "tax14": "origin/tax_engine_versions:tax_engine_V14",
    "ret28": "origin/retirement_engine_versions:retirement_engine_V28",
    "cmp34": "origin/comparison_engine_versions:comparison_engine_V34",
    "bt19": "origin/backtest_engine_versions:backtest_engine_V19",
    "e2e19": "origin/end_to_end_pipeline_versions:end_to_end_pipeline",
    "tax15": "origin/tax_engine_versions:tax_engine_V15",
    "tr25": "origin/optimiser_transition_engine_versions:optimiser_transition_engine_V25",
    "e2e16": "origin/end_to_end_pipeline_versions:end_to_end_pipeline_V16",
    "e2e17": "origin/end_to_end_pipeline_versions:end_to_end_pipeline_V17",
    "tr23": "origin/optimiser_transition_engine_versions:optimiser_transition_engine_V23",
    "tax13": "origin/tax_engine_versions:tax_engine_V13",
}
EXCLUDE = ("TAX_DATA_STANDARD/archive/",)
PER_FILE = '%src=0; for f in %s; do echo "== $f"; python -B -m unittest discover -s %s -p "$f" -v || rc=1; done; exit $rc'


def files_of(git_dir, treeish, subdir, pattern_prefix="test_"):
    p = subdir.strip("/")
    out = []
    for path, _x, _s in tree_entries(git_dir, treeish):
        if path.startswith(p + "/") and path[len(p) + 1:].count("/") == 0 and path.split("/")[-1].startswith(pattern_prefix) and path.endswith(".py"):
            out.append(path.split("/")[-1])
    return sorted(out)


def pack(files, dur):
    """Greedy packing of files into lines of about LINE_SECONDS (longest first)."""
    est = sorted(((dur.get(f, FILE_DEFAULT), f) for f in files), reverse=True)
    lines = []
    for s, f in est:
        for ln in lines:
            if ln[0] + s <= LINE_SECONDS:
                ln[0] += s
                ln[1].append(f)
                break
        else:
            lines.append([s, [f]])
    return lines


def load_durations(res_dir):
    d = {}
    for name in ("ret26", "bt17", "cmp32"):
        f = Path(res_dir) / (name + ".json")
        if f.exists():
            for r in json.loads(f.read_text(encoding="utf-8")):
                d.setdefault(name, {})[r["file"]] = r["seconds"]
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--durations", required=True, help="folder with ret26.json, bt17.json, cmp32.json (run_suite results of the laptop)")
    ap.add_argument("--suite", default="stress1")
    ap.add_argument("--synth-pkg", default=None, help="the SYNTHETIC_ANNUITY_LONGEVITY folder to ship (default: $LPL_ANNUITY_SYNTH_PKG); tests that need it skip without it")
    ap.add_argument("--synth-root", default=None, help="a data root holding ASSET_DATA_FINAL, COSTS_FINAL and CI_FINAL (default: $LPL_ANNUITY_SYNTH_DATA_ROOT)")
    ap.add_argument("--no-synth", action="store_true")
    ap.add_argument("--only", default="", help="comma list of tree labels: build the suites of these trees only (default: all)")
    a = ap.parse_args()
    D = load_durations(a.durations)
    trees, blobs, tasks = {}, set(), []
    for label, ish in TREES.items():
        ents = [e for e in tree_entries(a.git_dir, ish) if not e[0].startswith(EXCLUDE)]
        trees[label] = [[p, s, x] for p, x, s in ents]
        blobs.update(s for _, _, s in ents)
    # the suites: (tree, subdir whose tests/ folder is run, test folder inside it, env prefix, duration key)
    SUITES = []
    for lab in ("ret25", "ret26"):
        SUITES.append((lab, "", "tests", [], "ret26"))
    for lab in ("cmp31", "cmp32"):
        SUITES.append((lab, "comparison_engine", "tests", [], "cmp32"))
        SUITES.append((lab, "backtest_engine", "tests", ["env", "BT_TAX_ENGINE={ROOT}/../retirement_engine/tax_engine"], "bt17"))
    for lab in ("e2e16", "e2e17"):
        SUITES.append((lab, "pipeline", ".", [], "e2e"))
    SUITES.append(("tr23", "engines/transition", "tests", 'export PYTHONPATH="{ROOT}/src:{ROOT}/tests:$PYTHONPATH"; ', "tr"))
    TRENV = 'export PYTHONPATH="{ROOT}/src:{ROOT}/tests:$PYTHONPATH"; '
    for lab in ("cmp31", "cmp32"):           # the transition engine inside the comparison folder ( in cmp31,  in cmp32)
        SUITES.append((lab, "transition_engine", "tests", TRENV, "tr"))
    for lab in ("bt16", "bt17"):             # the standalone back-test folder: its own tests and the transition engine inside it (-era before,  after)
        SUITES.append((lab, "backtest_engine", "tests", [], "bt17"))
        SUITES.append((lab, "transition_engine", "tests", TRENV, "tr"))
    SUITES.append(("ret27", "", "tests", [], "ret26"))                                    # the new versions of 2 Dec night
    SUITES.append(("cmp33", "comparison_engine", "tests", [], "cmp32"))
    SUITES.append(("cmp33", "backtest_engine", "tests", ["env", "BT_TAX_ENGINE={ROOT}/../retirement_engine/tax_engine"], "bt17"))
    SUITES.append(("cmp33", "transition_engine", "tests", TRENV, "tr"))
    SUITES.append(("bt18", "backtest_engine", "tests", [], "bt17"))
    SUITES.append(("bt18", "transition_engine", "tests", TRENV, "tr"))
    SUITES.append(("e2e18", "pipeline", ".", [], "e2e"))
    SUITES.append(("tr24", "engines/transition", "tests", TRENV, "tr"))
    SUITES.append(("ret28", "", "tests", [], "ret26"))                                    # the latency versions of 3 Dec
    SUITES.append(("cmp34", "comparison_engine", "tests", [], "cmp32"))
    SUITES.append(("cmp34", "backtest_engine", "tests", ["env", "BT_TAX_ENGINE={ROOT}/../retirement_engine/tax_engine"], "bt17"))
    SUITES.append(("cmp34", "transition_engine", "tests", TRENV, "tr"))
    SUITES.append(("bt19", "backtest_engine", "tests", [], "bt17"))
    SUITES.append(("bt19", "transition_engine", "tests", TRENV, "tr"))
    SUITES.append(("e2e19", "pipeline", ".", [], "e2e"))
    SUITES.append(("tr25", "engines/transition", "tests", TRENV, "tr"))
    only = set(x for x in a.only.split(",") if x)
    if only:
        SUITES = [x for x in SUITES if x[0] in only]
        trees = {k: v for k, v in trees.items() if k in only}
        blobs = set(s for v in trees.values() for _p, s, _x in v)
    for lab, sub, tdir, envp, dkey in SUITES:
        rel = (sub + "/" if sub else "") + (tdir + "/" if tdir not in (".", "") else "")
        files = files_of(a.git_dir, TREES[lab], rel.rstrip("/") if rel else "")
        if lab in ("e2e16", "e2e17", "e2e18", "e2e19"):
            files = [f for f in files if f != "test_param_gateway.py"]          # needs paramiko
        for k, (est, fs) in enumerate(pack(files, D.get(dkey, {}))):
            shell_pre = envp if isinstance(envp, str) else ""
            cmd = ([] if isinstance(envp, str) else envp) + ["bash", "-c", PER_FILE % (shell_pre, " ".join(fs), tdir)]
            tasks.append({"id": "ut_%s_%s_%d" % (lab, (sub or "root").replace("/", "-"), k), "cwd": ".",
                          "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", lab, "--subdir", sub, "--out", "{OUT}/unused_%s_%d.json" % (lab, k), "--exec-json", json.dumps(cmd)],
                          "timeout": int(max(900, 3 * est)), "est_s": est, "n_files": len(fs)})
    # the tax engine: its own runner, the whole suite in one task
    if not only or "tax14" in only:
        tasks.append({"id": "ut_tax14_root_0", "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "tax14", "--out", "{OUT}/res_tax14.json"], "timeout": 6000, "est_s": 1800, "n_files": 107})
    if not only or "tax15" in only:
        tasks.append({"id": "ut_tax15_root_0", "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "tax15", "--out", "{OUT}/res_tax15.json"], "timeout": 6000, "est_s": 1800, "n_files": 107})
    if not only or "tax13" in only:
        tasks.append({"id": "ut_tax13_root_0", "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "tax13", "--out", "{OUT}/res_tax13.json"], "timeout": 6000, "est_s": 1800, "n_files": 106})
    tasks.sort(key=lambda t: -t["est_s"])
    assert 1 <= len(tasks) <= 400, len(tasks)
    stage = Path(tempfile.mkdtemp(prefix="stress_"))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    nbytes = 0
    with tarfile.open(out, "w") as tf:
        for sha, data in read_blobs(a.git_dir, blobs):
            add_bytes(tf, a.suite + "/blobs/" + sha, data)
            nbytes += len(data)
        add_bytes(tf, a.suite + "/trees.json", json.dumps(trees).encode())
        add_bytes(tf, a.suite + "/tasks.json", json.dumps(tasks, indent=1).encode())
        if not a.no_synth:
            synth = PS.resolve(a.synth_pkg, a.synth_root)
            print("synthetic package shipped:", PS.add_synth(lambda arc, data: add_bytes(tf, arc, data), lambda arc, p: tf.add(str(p), arcname=arc), a.suite + "/", synth[0], synth[1], ROOT / "loop" / "param_pkg"))
        for f in ("cmd_worker.py", "tax_suite_task.py", "tax_suite_runner.py"):
            tf.add(str(ROOT / "pipeline" / f), arcname=a.suite + "/" + f)
    shutil.rmtree(stage, ignore_errors=True)
    meta = {k: {"treeish": TREES[k], "files": len(v)} for k, v in trees.items()}
    out.with_suffix(".trees.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("package %s %.0f MB, %d unique blobs (%.0f MB), %d tasks (lines), est. laptop seconds total %.0f, longest %.0f" % (out, out.stat().st_size / 1e6, len(blobs), nbytes / 1e6, len(tasks), sum(t["est_s"] for t in tasks), max(t["est_s"] for t in tasks)))
    for t in tasks:
        print("  %-28s files %2d est %4.0f s timeout %d" % (t["id"], t["n_files"], t["est_s"], t["timeout"]))


if __name__ == "__main__":
    main()
