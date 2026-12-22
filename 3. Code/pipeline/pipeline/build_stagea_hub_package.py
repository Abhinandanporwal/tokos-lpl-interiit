"""BUILD the command package of STAGE A (candidate generation by the optimiser) for the lab desktops (2 Dec 2026): ONE CLIENT = ONE TASK = one hub line. Submits nothing.
The result is a Param-style package (blobs by git id, trees.json, tasks.json, the synthetic data root) that build_hub_cmd_job.py turns into a hub job and capsubmit.py submits under the 400-core cap.

    python pipeline/build_stagea_hub_package.py --git-dir../repository --out loop/param_pkg/lpl_pkg_stagea.tar --suite stagea --clients @list.json [--optref origin/optimiser_transition_engine_versions:optimiser_transition_engine_V24] [--piperef origin/end_to_end_pipeline_versions:end_to_end_pipeline_V17]

--clients: a JSON list [{"id", "persona_path", "ci_path"}] (as for build_param_package.py). The task rebuilds ONE tree on the desktop: engines/ of the optimiser version (optimiser + transition engine inside) and pipeline/ of the pipeline version, plus the client's
two files and a one-entry list; it then runs `pipeline/cluster_worker.py --line 0 --lines 1 --tax-model transition --feedback on` with LPL_STORE_ALL=1 (the proposals are kept, so e2e_select.py can read them) on the data root the synthetic package unpacks
(--synth-root must hold the FIVE packages ASSET_DATA_FINAL, COSTS_FINAL, CI_FINAL, TAX_DATA_FINAL, PERSONAS_FINAL: the optimiser reads all of them). The row of a client lands in <out>/<client>/rows_0.jsonl.
Heavy: about 1.2 GB for the optimiser plus up to 2 GB for the transition child per client; submit with --max-per-desk 3 or fewer."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

import param_synth as PS

from build_tax_suite_package import read_blobs, tree_entries
from build_verify_package import add_bytes

ROOT = Path(__file__).resolve().parent.parent
OPTREF = "origin/optimiser_transition_engine_versions:optimiser_transition_engine_V25"
PIPEREF = "origin/end_to_end_pipeline_versions:end_to_end_pipeline"
FIVE = ("ASSET_DATA_FINAL", "COSTS_FINAL", "CI_FINAL", "TAX_DATA_FINAL", "PERSONAS_FINAL")
SCRIPT = ('export LPL_STORE_ALL=1 PYTHONIOENCODING=utf-8 LPL_ENGINES="{ROOT}/engines" LPL_CI_FINAL_DIR="$LPL_ANNUITY_SYNTH_DATA_ROOT/CI_FINAL"; '
          'mkdir -p "{OUT}/%(id)s" "$TMPDIR/w_%(id)s" && python -B pipeline/cluster_worker.py --line 0 --lines 1 --seconds %(secs)d --clients lists/%(id)s.json '
          '--dataroot "$LPL_ANNUITY_SYNTH_DATA_ROOT" --out "{OUT}/%(id)s" --work "$TMPDIR/w_%(id)s" --client-cap %(cap)d --tax-model transition --feedback on')


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--suite", default="stagea")
    ap.add_argument("--clients", required=True, help="@FILE with the JSON list [{id, persona_path, ci_path}]")
    ap.add_argument("--optref", default=OPTREF)
    ap.add_argument("--piperef", default=PIPEREF)
    ap.add_argument("--seconds", type=int, default=3300, help="the worker stops starting clients after this many seconds (one client per task)")
    ap.add_argument("--client-cap", type=int, default=3000, help="seconds; a client that runs longer is stopped and written as a time-cap row")
    ap.add_argument("--synth-pkg", default=None)
    ap.add_argument("--synth-root", default=None)
    a = ap.parse_args()
    PS.FOLDERS = FIVE
    clients = json.load(open(a.clients.lstrip("@"), encoding="utf-8"))
    ids = [c["id"] for c in clients]
    assert len(set(ids)) == len(ids), "duplicate client ids"
    assert 1 <= len(ids) <= 400, len(ids)
    blobs = {}
    entries = []
    shas = set()
    for p, x, s in tree_entries(a.git_dir, a.optref):
        if p.startswith("engines/") and "/tests/" not in p and "/examples/" not in p and "/dashboard/" not in p:
            entries.append([p, s, x])
            shas.add(s)
    for p, x, s in tree_entries(a.git_dir, a.piperef):
        if p.startswith("pipeline/") and p.count("/") == 1 and p.endswith(".py") and not p.split("/")[-1].startswith("test_"):
            entries.append([p, s, x])
            shas.add(s)
    names = {e[0] for e in entries}
    assert "pipeline/cluster_worker.py" in names and any(n.startswith("engines/optimiser/optengine/") for n in names) and any(n.startswith("engines/transition/src/") for n in names), "the trees lack cluster_worker.py or the engines"

    def add_file(path, data):
        sha = gitsha(data)
        blobs[sha] = data
        entries.append([path, sha, False])

    tasks = []
    for c in clients:
        cid = c["id"]
        pers = Path(c["persona_path"]).read_bytes()
        ci = Path(c["ci_path"]).read_bytes()
        add_file("clients/%s.json" % cid, pers)
        add_file("clients/%s_ci.json" % cid, ci)
        add_file("lists/%s.json" % cid, json.dumps([{"id": cid + "__C", "base": cid, "persona": "clients/%s.json" % cid, "ci": "clients/%s_ci.json" % cid, "arm": "C", "tax_model": "transition", "feedback": True}]).encode())
        cmd = ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", "stagea", "--out", "{OUT}/unused_%s.json" % cid, "--exec-json",
               json.dumps(["bash", "-c", SCRIPT % {"id": cid, "secs": a.seconds, "cap": a.client_cap}])]
        tasks.append({"id": "sa_" + cid, "cwd": ".", "cmd": cmd, "timeout": a.client_cap + 600, "est_s": 700})
    trees = {"stagea": entries}
    synth = PS.resolve(a.synth_pkg, a.synth_root)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    nbytes = 0
    with tarfile.open(out, "w") as tf:
        for sha, data in read_blobs(a.git_dir, shas):
            add_bytes(tf, a.suite + "/blobs/" + sha, data)
            nbytes += len(data)
        for sha, data in blobs.items():
            add_bytes(tf, a.suite + "/blobs/" + sha, data)
        add_bytes(tf, a.suite + "/trees.json", json.dumps(trees).encode())
        add_bytes(tf, a.suite + "/tasks.json", json.dumps(tasks, indent=1).encode())
        print("synthetic package + data root shipped:", PS.add_synth(lambda arc, data: add_bytes(tf, arc, data), lambda arc, p: tf.add(str(p), arcname=arc), a.suite + "/", synth[0], synth[1], ROOT / "loop" / "param_pkg"))
        for f in ("cmd_worker.py", "tax_suite_task.py", "tax_suite_runner.py"):
            tf.add(str(ROOT / "pipeline" / f), arcname=a.suite + "/" + f)
    print("package %s %.0f MB, %d tasks (one client each), engines from %s, pipeline from %s" % (out, out.stat().st_size / 1e6, len(tasks), a.optref, a.piperef))


if __name__ == "__main__":
    main()
