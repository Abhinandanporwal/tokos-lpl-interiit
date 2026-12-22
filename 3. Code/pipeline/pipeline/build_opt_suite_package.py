"""BUILD the command package of the optimiser's own unit-test suite (part A of tools/run_all_gates.py) for the lab desktops (2 Dec 2026): ONE TEST FILE = ONE TASK = one hub line. Submits nothing.

    python pipeline/build_opt_suite_package.py --git-dir../repository --out loop/param_pkg/lpl_pkg_optsuite.tar --suite optsuite [--optref origin/optimiser_transition_engine_versions:optimiser_transition_engine_V24]

The tree is engines/ of the optimiser version (optimiser + transition engine + tests); each task rebuilds it in a private folder and runs `python -X utf8 -W ignore tests/<file>` inside engines/optimiser with OPTENGINE_DATA_ROOT = the data root the
synthetic package unpacks (--synth-root must hold the five packages ASSET_DATA_FINAL, COSTS_FINAL, CI_FINAL, TAX_DATA_FINAL, PERSONAS_FINAL). The gates of parts B and C of run_all_gates.py are NOT built: they need the frozen v4.3
reference (engines/Optimization_Engine_V1.0/tests/reference) and the generator, which are not part of a version (docs/SHIPPING.md)."""
from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
from pathlib import Path

import param_synth as PS

from build_tax_suite_package import read_blobs, tree_entries
from build_verify_package import add_bytes

ROOT = Path(__file__).resolve().parent.parent
OPTREF = "origin/optimiser_transition_engine_versions:optimiser_transition_engine_V25"
FIVE = ("ASSET_DATA_FINAL", "COSTS_FINAL", "CI_FINAL", "TAX_DATA_FINAL", "PERSONAS_FINAL")
ORDER = ["test_strategies", "test_phase4", "test_phase5", "test_invariants", "test_contracts", "test_phase3", "test_phase2", "test_phase1", "test_v11_data", "test_steps"]      # heaviest first (run_all_gates.py)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--suite", default="optsuite")
    ap.add_argument("--optref", default=OPTREF)
    ap.add_argument("--only", default="", help="comma list of test file stems (default: all)")
    ap.add_argument("--synth-pkg", default=None)
    ap.add_argument("--synth-root", default=None)
    ap.add_argument("--clients100", default=None, help="the folder CLIENTS_100_2026-11-16 (personas/ and ci/) that test_transition_tax.py and test_synth_v13.py read; default: $OPTENGINE_CLIENTS_100, else next to this version's folder. V19: the build STOPS if no profile is found (V18 shipped none without a word and test_transition_tax failed on the hub)")
    a = ap.parse_args()
    PS.FOLDERS = FIVE
    entries, shas = [], set()
    for p, x, s in tree_entries(a.git_dir, a.optref):
        if p.startswith("engines/"):
            entries.append([p, s, x])
            shas.add(s)
    files = sorted(p.split("/")[-1][:-3] for p, _s, _x in entries if p.startswith("engines/optimiser/tests/") and p.count("/") == 3 and p.split("/")[-1].startswith("test_") and p.endswith(".py"))
    assert files, "no optimiser test files in %s" % a.optref
    files = [f for f in ORDER if f in files] + [f for f in files if f not in ORDER]
    if a.only:
        files = [f for f in files if f in a.only.split(",")]
    blobs = {}
    c100 = Path(a.clients100 or __import__("os").environ.get("OPTENGINE_CLIENTS_100") or ROOT.parent / "CLIENTS_100_2026-11-16")
    assert (c100 / "personas").is_dir() and (c100 / "ci").is_dir(), "no CLIENTS_100_2026-11-16 folder at %s (use --clients100)" % c100
    for sub, pat in (("personas", "*.json"), ("ci", "*_ci.json")):       # the 100 client profiles that test_transition_tax.py and test_synth_v13.py read ($OPTENGINE_CLIENTS_100)
        for fp in sorted((c100 / sub).glob(pat)):
            data = fp.read_bytes()
            sha = hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()
            blobs[sha] = data
            entries.append(["CLIENTS_100_2026-11-16/%s/%s" % (sub, fp.name), sha, False])
    tasks = []
    for f in files:
        cmd = ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "opt", "--subdir", "engines/optimiser", "--out", "{OUT}/unused_%s.json" % f, "--exec-json",
               json.dumps(["bash", "-c", 'OPTENGINE_DATA_ROOT="$LPL_ANNUITY_SYNTH_DATA_ROOT" OPTENGINE_CLIENTS_100="{ROOT}/../../CLIENTS_100_2026-11-16" PYTHONIOENCODING=utf-8 python -X utf8 -W ignore tests/%s.py' % f])]
        tasks.append({"id": "opt_" + f, "cwd": ".", "cmd": cmd, "timeout": 7200, "est_s": 600 if f in ORDER[:3] else 120})
    synth = PS.resolve(a.synth_pkg, a.synth_root)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w") as tf:
        for sha, data in read_blobs(a.git_dir, shas):
            add_bytes(tf, a.suite + "/blobs/" + sha, data)
        for sha, data in blobs.items():
            add_bytes(tf, a.suite + "/blobs/" + sha, data)
        add_bytes(tf, a.suite + "/trees.json", json.dumps({"opt": entries}).encode())
        add_bytes(tf, a.suite + "/tasks.json", json.dumps(tasks, indent=1).encode())
        print("synthetic package + data root shipped:", PS.add_synth(lambda arc, data: add_bytes(tf, arc, data), lambda arc, p: tf.add(str(p), arcname=arc), a.suite + "/", synth[0], synth[1], ROOT / "loop" / "param_pkg"))
        for f in ("cmd_worker.py", "tax_suite_task.py", "tax_suite_runner.py"):
            tf.add(str(ROOT / "pipeline" / f), arcname=a.suite + "/" + f)
    print("package %s %.0f MB, %d tasks (test files): %s" % (out, out.stat().st_size / 1e6, len(tasks), ", ".join(files)))


if __name__ == "__main__":
    main()
