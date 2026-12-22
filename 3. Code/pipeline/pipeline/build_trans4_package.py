"""BUILD a Param package that runs the transition engine's own suite (one test module per task) and the pipeline's unit tests on optimiser_transition_engine_V3 as pushed (pre) and on  =  + overlays (post). Submits nothing.

    python pipeline/build_trans4_package.py --git-dir REPO --overlay loop/v7_work/overlay_trans --out loop/param_pkg/lpl_pkg_trans4.tar --names LPL_trans4_cpu:cpu --pernode 48

Trees: pre = origin/optimiser_transition_engine_versions:optimiser_transition_engine_V3 (engines/transition, engines/optimiser, pipeline,...); post = pre with the overlay folders applied (paths relative to the  folder).
Tasks: env; per module of engines/transition/tests (test_*.py) pre and post (the whole suite does not finish in one process); the pipeline unit tests test_gates, test_pi_metrics, test_tax_fast pre and post."""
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
V3 = "origin/optimiser_transition_engine_versions:optimiser_transition_engine_V3"
TP = "engines/transition/tests/"


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--overlay", action="append", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_trans4_cpu:cpu")
    ap.add_argument("--pernode", type=int, default=48)
    ap.add_argument("--wall", default="04:00:00")
    ap.add_argument("--seconds", type=int, default=14000)
    ap.add_argument("--stage", choices=["suites", "price"], default="suites")
    ap.add_argument("--base", default=V3, help="the tree the overlay applies to (default V3; V5 round: ...optimiser_transition_engine_V4)")
    ap.add_argument("--split-methods", default="", help="comma separated transition test modules: add one task per test METHOD (pre and post) for them")
    ap.add_argument("--inputs", default="", help="stage price: folder with <client>.persona.json / .ci.json / .pi.json (loop/cmp_work2/inputs)")
    ap.add_argument("--skip-pre", default="", help="comma separated test modules whose PRE side is not run (known slow, result known)")
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ents = tree_entries(a.git_dir, a.base)
    blobs = dict(read_blobs(a.git_dir, {s for _, _, s in ents}))
    pre = {p: [p, s, x] for p, x, s in ents}
    post = dict(pre)
    changed, added = [], []
    for ov in a.overlay:
        root = Path(ov)
        for f in sorted(x for x in root.rglob("*") if x.is_file() and "__pycache__" not in x.parts):
            rel = f.relative_to(root).as_posix()
            data = f.read_bytes()
            sha = gitsha(data)
            blobs[sha] = data
            (changed if rel in post else added).append(rel)
            post[rel] = [rel, sha, False]
    trees = {"pre": list(pre.values()), "post": list(post.values())}
    mods = {side: sorted(p[len(TP):-3] for p in t if p.startswith(TP) and "/" not in p[len(TP):] and p.endswith(".py") and p[len(TP):].startswith("test_")) for side, t in (("pre", pre), ("post", post))}
    skip = set(x for x in a.skip_pre.split(",") if x)
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    for mod in sorted(set(mods["pre"]) | set(mods["post"])):
        for side in ("pre", "post"):
            if mod not in mods[side] or (side == "pre" and mod in skip):
                continue
            tasks.append({"id": "suite_trans.%s_%s" % (mod, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", side, "--subdir", "engines/transition", "--out", "{OUT}/res_trans.%s_%s.json" % (mod, side),
                                                                                      "--start", "tests", "--top", "none", "--pattern", mod + ".py", "--pythonpath", "src"], "timeout": 5400})
    for mod in ("test_gates", "test_pi_metrics", "test_tax_fast"):
        for side in ("pre", "post"):
            tasks.append({"id": "suite_pipe.%s_%s" % (mod, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", side, "--subdir", "pipeline", "--out", "{OUT}/res_pipe.%s_%s.json" % (mod, side),
                                                                                      "--start", ".", "--top", "none", "--pattern", mod + ".py", "--pythonpath", "../engines/transition/src", "--pythonpath", "../engines/optimiser"], "timeout": 3000})
    if a.split_methods:
        import ast
        for mod in a.split_methods.split(","):
            names = {}
            for side, tree in (("pre", pre), ("post", post)):
                ent = tree.get(TP + mod + ".py")
                if not ent:
                    continue
                for cls in [n for n in ast.parse(blobs[ent[1]].decode("utf-8")).body if isinstance(n, ast.ClassDef)]:
                    for fn in cls.body:
                        if isinstance(fn, ast.FunctionDef) and fn.name.startswith("test"):
                            names.setdefault("%s.%s.%s" % (mod, cls.name, fn.name), set()).add(side)
            for name in sorted(names):
                for side in sorted(names[name]):
                    tasks.append({"id": "suite_m.%s_%s" % (name, side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", side, "--subdir", "engines/transition", "--out", "{OUT}/res_m.%s_%s.json" % (name, side),
                                                                                           "--start", "tests", "--top", "none", "--pythonpath", "src", "--test", name], "timeout": 5400})
    price_inputs = sorted(Path(a.inputs).iterdir()) if a.stage == "price" else []
    if a.stage == "price":
        names = sorted({f.name.split(".")[0] for f in price_inputs if f.name.endswith(".pi.json")})
        tasks = [t for t in tasks if t["id"] == "env_info" or t["id"].startswith("suite_m.")]
        for cid_chunk in [names[i::4] for i in range(4)]:               # four chunks per side: the clients are priced one after the other inside a chunk
            for side in ("pre", "post"):
                tasks.append({"id": "price_%s_%s" % (cid_chunk[0], side), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", side, "--out", "{OUT}/unused_price_%s_%s.json" % (cid_chunk[0], side),
                                                                                         "--exec-json", json.dumps(["python", "-B", "{BASE}/inputs/price_clients.py", "--engine", "{ROOT}/engines/transition", "--inputs", "{BASE}/inputs", "--out", "{OUT}/priced_%s_%s.json" % (cid_chunk[0], side),
                                                                                                                    "--clients", ",".join(cid_chunk)])], "timeout": 5400})
    if any(rel.startswith("engines/optimiser/tests/test_v12") for rel in added):          # the optimiser's own small data test of the 21 Nov update (post side only)
        tasks.append({"id": "suite_opt.test_v12_state_update_post", "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "post", "--subdir", "engines/optimiser", "--out", "{OUT}/unused_opt_v12.json",
                                                                                      "--exec-json", json.dumps(["python", "-B", "-m", "unittest", "tests.test_v12_state_update", "-v"])], "timeout": 600})
    stage = Path(tempfile.mkdtemp(prefix="trans4pkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "trans4").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("job/taxsuite", "job/" + SUITE).replace("__NAME__", name).replace("__PART__", part).replace("__PERNODE__", str(min(a.pernode, len(tasks)))).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds))
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, SUITE + "/blobs/" + sha, data)
        for f in price_inputs:
            add_bytes(tf, SUITE + "/inputs/" + f.name, f.read_bytes())
        if a.stage == "price":
            add_bytes(tf, SUITE + "/inputs/price_clients.py", (ROOT / "loop" / "v7_work" / "price_clients.py").read_bytes())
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
    print("package %s %.0f MB, %d tasks; modules pre %d post %d; changed %d, added %d" % (out, out.stat().st_size / 1e6, len(tasks), len(mods["pre"]), len(mods["post"]), len(changed), len(added)))
    print("changed:", changed)
    print("added:", added)


if __name__ == "__main__":
    main()
