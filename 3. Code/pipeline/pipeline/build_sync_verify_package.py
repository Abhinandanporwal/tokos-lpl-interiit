"""BUILD the Param package that tests the main-sync commit (option 1 of 20 Nov) before it is pushed: the transition engine's own suite and the pipeline's unit tests on main's tree (BEFORE) and on the new commit's tree (AFTER),
compared test by test with tax_suite_report.py.  Submits nothing.

    python pipeline/build_sync_verify_package.py --git-dir REPO --before 72cb58f --after 59bcd95 --plan loop/branch_ledger/main_sync_plan.json --out loop/param_pkg/lpl_pkg_syncverify.tar

Each side = the whole `integrated_engine/` folder of that commit (the zip and reports/ left out); files from `git cat-file` (committed bytes).  Suites (same runner and same private-copy rule as the tax-suite job):
  trans = integrated_engine/engines/transition   `PYTHONPATH=src python -m unittest discover -s tests`  (the README's command)
  pipe  = integrated_engine/pipeline             unit tests test_*.py in the folder, with the transition engine's src/ and the optimiser on the path"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from build_tax_suite_package import BOOT, SBATCH, read_blobs, tree_entries
from build_verify_package import NL, add_bytes

ROOT = Path(__file__).resolve().parent.parent
SUITES = {"trans": ("integrated_engine/engines/transition", ["--start", "tests", "--top", "none", "--pythonpath", "src"]),
          "pipe": ("integrated_engine/pipeline", ["--start", ".", "--top", "none", "--pythonpath", "../engines/transition/src", "--pythonpath", "../engines/optimiser"])}


def keep(rel):
    return not (rel.endswith(".zip") or rel.startswith("reports/"))


def tasks(split_mods=None, new_mods=(), only_post=False, methods=None):
    """split_mods = test modules present BEFORE and AFTER: the transition suite is then run one module per task (pre and post), isolated, many cores; new_mods = modules only AFTER (run on the AFTER tree only)."""
    t = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(\"numpy\", numpy.__version__, \"scipy\", scipy.__version__)'; python -c 'import cvxpy; print(\"cvxpy\", cvxpy.__version__)' 2>&1 | tail -1; python -c 'import highspy; print(\"highspy ok\")' 2>&1 | tail -1"], "timeout": 300}]
    if methods is not None:                 # one task per test method (module.Class.method), pre and post
        sub, args = SUITES["trans"]
        for name in methods:
            for side in ("pre", "post"):
                if only_post and side == "pre":
                    continue
                t.append({"id": "suite_m.%s_%s" % (name, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "main_" + side, "--subdir", sub,
                                                                                  "--out", "{OUT}/res_m.%s_%s.json" % (name, side)] + args + ["--test", name], "timeout": 5400})
        return t
    if split_mods is not None:
        sub, args = SUITES["trans"]
        for mod in list(split_mods) + list(new_mods):
            for side in ("pre", "post"):
                if (mod in new_mods or only_post) and side == "pre":
                    continue
                t.append({"id": "suite_trans.%s_%s" % (mod, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "main_" + side, "--subdir", sub,
                                                                                    "--out", "{OUT}/res_trans.%s_%s.json" % (mod, side)] + args[:2] + ["--pattern", mod + ".py"] + args[2:], "timeout": 5400})
        return t
    for label, (sub, args) in SUITES.items():
        for side in ("pre", "post"):
            t.append({"id": "suite_%s_%s" % (label, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "main_" + side, "--subdir", sub,
                                                                              "--out", "{OUT}/res_%s_%s.json" % (label, side)] + args, "timeout": 6000})
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--plan", required=True, help="main_sync_plan.json written by branch_tools_main_sync.py (changed and new files)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_syncverify_hm:hm,LPL_syncverify_cpu:cpu")
    ap.add_argument("--pernode", type=int, default=5)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=6600)
    ap.add_argument("--split-trans", action="store_true", help="run the transition suite one test module per task (pre and post), no pipeline tasks")
    ap.add_argument("--nodes", type=int, default=1)
    ap.add_argument("--split-methods", default="", help="comma separated transition test modules: run them one TEST METHOD per task (pre and post), no other tasks")
    ap.add_argument("--only-post", action="store_true", help="with --split-trans: run the AFTER side only (the BEFORE results come from an earlier run)")
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    trees, blobs, meta = {}, set(), {}
    for side, ref in (("pre", a.before), ("post", a.after)):
        ents = tree_entries(a.git_dir, ref + ":integrated_engine")
        kept = [e for e in ents if keep(e[0])]
        trees["main_" + side] = [["integrated_engine/" + p, s, x] for p, x, s in kept]
        blobs.update(s for _, _, s in kept)
        print("%s %s: %d files kept of %d" % (side, ref, len(kept), len(ents)))
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    split_mods = new_mods = methods = None
    if a.split_methods:
        import ast
        tp = "integrated_engine/engines/transition/tests/"
        blob_of = {side: {p: sh for p, sh, _ in trees["main_" + side]} for side in ("pre", "post")}
        names = {}
        for side in ("pre", "post"):
            for mod in a.split_methods.split(","):
                sha = blob_of[side].get(tp + mod + ".py")
                if not sha:
                    continue
                src = dict(read_blobs(a.git_dir, [sha]))[sha].decode("utf-8")
                for cls in [n for n in ast.parse(src).body if isinstance(n, ast.ClassDef)]:
                    for fn in cls.body:
                        if isinstance(fn, ast.FunctionDef) and fn.name.startswith("test"):
                            names.setdefault("%s.%s.%s" % (mod, cls.name, fn.name), set()).add(side)
        methods = sorted(names)
        print("methods: %d (%d on both sides)" % (len(methods), sum(1 for m in methods if len(names[m]) == 2)))
    if a.split_trans:
        tp = "integrated_engine/engines/transition/tests/"
        mods = {side: sorted(p[len(tp):-3] for p, _, _ in trees["main_" + side] if p.startswith(tp) and "/" not in p[len(tp):] and p.endswith(".py") and p[len(tp):].startswith("test_")) for side in ("pre", "post")}
        split_mods = [m for m in mods["pre"] if m in mods["post"]]
        new_mods = [m for m in mods["post"] if m not in mods["pre"]]
        print("split: %d modules on both sides, %d only after %s, %d only before" % (len(split_mods), len(new_mods), new_mods, len([m for m in mods["pre"] if m not in mods["post"]])))
    for label, (sub, _) in (SUITES.items() if (split_mods is None and methods is None) else [("trans." + m, SUITES["trans"]) for m in (split_mods or [])] + [("m." + m, SUITES["trans"]) for m in (methods or [])]):
        meta[label] = {"changed": [p for p in plan["changed"] + plan["new"] if p.startswith(sub + "/")], "only_before": [], "only_after": []}
    stage = Path(tempfile.mkdtemp(prefix="syncverify_"))
    inner = stage / "inner.tar"
    nbytes = 0
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "sync-verify").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("--nodes=1", "--nodes=%d" % a.nodes).replace("__NAME__", name).replace("__PART__", part).replace("__PERNODE__", str(a.pernode)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in read_blobs(a.git_dir, blobs):
            add_bytes(tf, "taxsuite/blobs/" + sha, data)
            nbytes += len(data)
        add_bytes(tf, "taxsuite/trees.json", json.dumps(trees).encode())
        add_bytes(tf, "taxsuite/tasks.json", json.dumps(tasks(split_mods, new_mods or (), a.only_post, methods), indent=1).encode())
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
    out.with_suffix(".pairs.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("package %s %.0f MB (%d unique blobs, %.0f MB of file content, %d tasks)" % (out, out.stat().st_size / 1e6, len(blobs), nbytes / 1e6, len(tasks(split_mods, new_mods or (), a.only_post, methods))))


if __name__ == "__main__":
    main()
