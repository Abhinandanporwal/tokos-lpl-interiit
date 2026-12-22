""" (30 Nov 2026): BUILD the Param package that MEASURES how the newer decider stacks change the verdicts of clients who hold an annuity, and proves the new versions run on the cluster. Submits nothing.

    python pipeline/build_annuity_compare_package.py --git-dir../repository --clients clients_list.json --out loop/param_pkg/lpl_pkg_anncmp.tar \
        --arm =origin/comparison_engine_versions:comparison_engine_V22 --arm =origin/comparison_engine_versions:comparison_engine_V23 \
        --arm v24floor=<commit>:comparison_engine_V24+floor [--paths 100]

<clients_list.json> = [{"id": "CL018-v1-T01", "persona_path": "...", "ci_path": "..."},...]  (the generated annuity test CIs with their client's persona).
Every client runs once per arm with tools/run_client.py --advisor-model --last-age auto on the SAME seed and paths; an arm whose spec ends in `+floor` also gets `--income-floor`. The synthetic package is shipped
and checked on the node (pipeline  mechanism). Read the result with pipeline/annuity_compare_read.py: per client, the verdict of each arm and whether the back-test of the current portfolio ran."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_loop_package as BL  # noqa: E402  (module-level constants and helpers only; its main is not run)
import param_synth as PS  # noqa: E402
from build_tax_suite_package import BOOT, read_blobs, tree_entries  # noqa: E402
from build_verify_package import NL, add_bytes  # noqa: E402

ROOT = HERE.parent
SUITE = "anncmp"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--clients", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--arm", action="append", required=True, help="name=<git ref>:<folder>[+floor]")
    ap.add_argument("--name", default="LPL_anncmp_cpu")
    ap.add_argument("--tag", default="anncmp")
    ap.add_argument("--paths", type=int, default=100)
    ap.add_argument("--nodes", type=int, default=1)
    ap.add_argument("--wall", default="02:00:00")
    ap.add_argument("--seconds", type=int, default=5400, help="stop claiming new tasks after this many seconds")
    ap.add_argument("--synth-pkg", default=None)
    ap.add_argument("--synth-root", default=None)
    a = ap.parse_args()
    pkg, root = PS.resolve(a.synth_pkg, a.synth_root)
    clients = json.loads(Path(a.clients).read_text(encoding="utf-8"))
    arms = {}
    blobs, trees, floor = {}, {}, {}
    for spec in a.arm:
        name, ref = spec.split("=", 1)
        floor[name] = ref.endswith("+floor")
        ref = ref[:-len("+floor")] if floor[name] else ref
        entries = tree_entries(a.git_dir, ref)
        blobs.update(dict(read_blobs(a.git_dir, {s for _, _, s in entries})))
        trees[name] = [[p, s, x] for p, x, s in entries]
        arms[name] = ref
    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300},
             {"id": "synth_check_in_task", "cwd": ".", "cmd": ["python", "{BASE}/synth/synth_check.py", "--out", "{OUT}/synth_check_in_task.json"], "timeout": 600}]
    for c in clients:
        for arm in arms:
            args = ["python", "-B", "tools/run_client.py", "--persona", "{BASE}/inputs/%s.persona.json" % c["id"], "--ci", "{BASE}/inputs/%s.ci.json" % c["id"],
                    "--advisor-model", "--paths", str(a.paths), "--last-age", "auto", "--workers", "1", "--out", "{OUT}/%s_%s" % (c["id"], arm)]
            if floor[arm]:
                args.insert(args.index("--advisor-model"), "--income-floor")
            tasks.append({"id": "cmp_%s_%s" % (c["id"], arm), "cwd": ".", "timeout": 6000,
                          "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", "comparison_engine", "--out", "{OUT}/unused_%s_%s.json" % (c["id"], arm), "--exec-json", json.dumps(args)]})
    ntask = len(tasks)
    stage = Path(tempfile.mkdtemp(prefix="anncmp_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "anncmp-check").encode(), 0o755)
        sb = (BL.SBATCH.replace("__NAME__", a.name).replace("__PART__", "cpu").replace("__NODES__", str(a.nodes)).replace("__PERNODE__", "48").replace("__WALL__", a.wall)
              .replace("__SECONDS__", str(a.seconds)).replace("__TAG__", a.tag).replace("__SUITE__", SUITE).replace("__SYNTH__", PS.sbatch_block(True)))
        add_bytes(tf, "param/%s.sbatch" % a.name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, SUITE + "/blobs/" + sha, data)
        conv = {}
        for c in clients:
            for kind, src in (("persona", c["persona_path"]), ("ci", c["ci_path"])):
                raw = Path(src).read_bytes()
                if kind == "persona":
                    new = BL.persona_to_0120(raw)
                    if new is not raw:
                        conv[c["id"]] = "persona 0.14.0 -> 0.12.0"
                    raw = new
                add_bytes(tf, "%s/inputs/%s.%s.json" % (SUITE, c["id"], kind), raw)
        add_bytes(tf, SUITE + "/inputs/_input_conversions.json", json.dumps(conv, indent=1).encode())
        add_bytes(tf, SUITE + "/trees.json", json.dumps(trees).encode())
        add_bytes(tf, SUITE + "/tasks.json", json.dumps(tasks, indent=1).encode())
        add_bytes(tf, SUITE + "/arms.json", json.dumps({"arms": arms, "floor": floor, "paths": a.paths}, indent=1).encode())
        for f in ("cmd_worker.py", "tax_suite_task.py", "tax_suite_runner.py"):
            tf.add(str(HERE / f), arcname=SUITE + "/" + f)
        shipped = PS.add_synth(lambda arc, data: add_bytes(tf, arc, data), lambda arc, p: tf.add(str(p), arcname=arc), SUITE + "/", pkg, root, ROOT / "loop" / "param_pkg")
        print("synthetic package shipped:", shipped)
    sums = []
    with tarfile.open(inner) as tf:
        for m in tf.getmembers():
            if m.isfile():
                sums.append(hashlib.sha256(tf.extractfile(m).read()).hexdigest() + "  " + m.name)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w") as o:
        with tarfile.open(inner) as tf:
            for m in tf.getmembers():
                o.addfile(m, tf.extractfile(m) if m.isfile() else None)
        add_bytes(o, "SHA256SUMS", (NL.decode().join(sums) + NL.decode()).encode())
    shutil.rmtree(stage, ignore_errors=True)
    print("package %s %.0f MB, %d tasks (%d clients x %d arms + 2 checks), sbatch param/%s.sbatch" % (out, out.stat().st_size / 1e6, ntask, len(clients), len(arms), a.name))


if __name__ == "__main__":
    main()
