"""BUILD the Param package that tests comparison_engine_V9 against  on the same clients ( =  + retirement  files + back-test  files; arms v8, v9, v11rx0 = v9 with BT_STATE_RETIREMENT_EXCLUSION=off).  Submits nothing.

    python pipeline/build_cmp9_package.py --git-dir REPO --inputs loop/cmp_work2 --out loop/param_pkg/lpl_pkg_cmp6.tar --names LPL_cmp6_cpu:cpu --nodes 4 --tag cmp6_r1

Trees (paths relative to the bundle folder: backtest_engine/, comparison_engine/, retirement_engine/, transition_engine/):
  v4  = comparison_engine_V4 as published (a8b2ba0): retirement engine  (state Social Security subtracted in 23 exempting states), back-test 0.4.0 (: subtracted in every state)
  v5  = v4 + the  overlay in retirement_engine/ (loop/v6_work/overlay: age split, ten more states' Social Security rules, the data rows) + the  overlay in backtest_engine/ (loop/v6_work/overlay_bt: data-driven rule)
Arms of the client runs: v4, v5, v5btalways (= v5 with BT_STATE_SOCIAL_SECURITY=always: the back-test keeps the  rule, so the effect of the back-test rule can be told from the effect of the projection data and rule).
Unit tests: the comparison engine's and the back-test's suites of v4 and v5; the back-test suite runs with BT_TAX_ENGINE set to the bundle's tax engine so its tax-provider tests are not skipped."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

from build_tax_suite_package import BOOT, read_blobs, tree_entries
from build_verify_package import NL, add_bytes
import param_synth as PS                                                  #: ships the synthetic annuity package to Param, fails the job when it is not usable

ROOT = Path(__file__).resolve().parent.parent
V4_SRC = __import__("os").environ.get("LPL_CMP_REF") or "origin/comparison_engine_versions:comparison_engine_V34"          #: LPL_CMP_REF=<ref>:<folder> picks another source (a local ref, to test a version before it is pushed); comparison  =  + retirement  and back-test  inside (the shared rebalancing rule SR-2: a 3-point group band looked at every 6 months) + the HTML report with more than 5 candidates;: comparison  =  (by the colleague) + retirement  inside ( + its embedded tax engine byte-identical to tax) + the version label;: comparison  =  + one meaning of running out (the first year with unpaid spending: the curve criterion and the lifetime chance) and a payback age for every proposal;: comparison  =  + retirement  inside (the agreed output list: wealth fan with the median and tenths at every age, after-tax wealth, the age the money runs out, unfunded share, income lines by age; one $0.50 shortfall rule; rebalancing costs no longer counted twice);: comparison  =  + the interim-value check of an indexed contract surrendered inside its crediting term (CI 0.1.2 quote) + the clearer rider sentence;: comparison  =  + retirement  inside ( + the exact fast tax path + tax  delta);: comparison  =  + the income rider a switch gives up shown in the report;: comparison  =  + an advisor record priced through the transition gateway (its 401(k) swaps in-plan; a held-away plan as client trades), the in-plan cost counted;: comparison  =  + run_client --income-floor (: comparison  =  with retirement, back-test, transition  and the income floor builder (: comparison  =  with back-test  (the bands repeat the base trades);  (30 Nov 2026): comparison  already holds every overlay of  (r1-r11, cmp15), plus 
SUITE = __import__("os").environ.get("LPL_SUITE_DIR", "taxsuite")
SBATCH = r"""#!/bin/bash
#SBATCH --job-name=__NAME__
#SBATCH -A nsmext
#SBATCH --partition=__PART__
#SBATCH --nodes=__NODES__
#SBATCH --ntasks-per-node=__PERNODE__
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
echo "host: $(hostname)  start: $(date)  tasks: $SLURM_NTASKS  nodes: $SLURM_NNODES"
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python --version
cd "$W/job/__SUITE__"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT"
CL="$W/claims___TAG___$SLURM_JOB_ID"; mkdir -p "$CL"      # LOOP D-033: claims are per JOB (a re-used tag could skip tasks that an earlier, dead job had claimed)
__SYNTH__
srun bash -c 'python cmd_worker.py --tasks tasks.json --base "'"$PWD"'" --out "'"$OUT"'" --claims "'"$CL"'" --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__'
echo "end: $(date)"; ls "$OUT" | wc -l
echo "COMPLETENESS: tasks expected $(python -c 'import json;print(len(json.load(open("tasks.json"))))'), results written $(ls "$OUT"/*.json 2>/dev/null | wc -l)"
"""


def gitsha(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()



def persona_to_0120(raw: bytes) -> bytes:
    """LOOP (26 Nov 2026, found by the sealed read): the retirement engine's persona converter handles 0.12.0 only and STOPS the CI projection on a 0.14.0 persona (4 of the 100 clients: CL041, CL055, CL072, CL074), so those clients got no recommendation.
    A 0.14.0 persona is cut back to 0.12.0 by dropping the one field it adds to the projection input, retirement.other_income[].covered_by_social_security (the converter then uses its default). Input-only change; 0.12.0 personas pass through untouched."""
    p = json.loads(raw.decode("utf-8"))
    if p.get("schema_version") != "0.14.0":
        return raw
    p["schema_version"] = "0.12.0"
    for o in ((p.get("retirement") or {}).get("other_income") or []):
        if isinstance(o, dict):
            o.pop("covered_by_social_security", None)
    return json.dumps(p).encode("utf-8")


def overlay_files(root, prefix):
    return {prefix + f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}


def client_args(cid, arm, has_plan, extras=(), advisors=(), has_pi=True, income_floor=False, interim_check=True, advisor_model=False, workers=1, fee_for_unstated=None) -> list:
    """The command line of ONE comparison run (one client, one arm): the same menu in every arm (our proposals and the advisor PIs of the client, none or many), only the seed and the paths differ."""
    args = ["python", "-B", "tools/run_client.py", "--persona", "{BASE}/inputs/%s.persona.json" % cid, "--ci", "{BASE}/inputs/%s.ci.json" % cid]
    if has_pi:
        args += ["--pi", "{BASE}/inputs/%s.pi.json" % cid]
    for ad in advisors:                                      # every arm sees the same menu: the advisor PIs of the client, none or many
        args += ["--advisor-pi", "{BASE}/inputs/%s" % ad]
    if has_plan:
        args += ["--plan", "{BASE}/inputs/%s.plan.json" % cid]
    for ex in extras:
        args += ["--extra-pi", "{BASE}/inputs/%s" % ex]
    if income_floor and arm != "v15k1":                       #: the floor candidates in every arm that decides (the three seeds must see the same candidates)
        args += ["--income-floor"]
    if interim_check and arm != "v15k1":                       #: a side note on the deciding arms only (the one-proposal control arm is left as it is); it adds work only when a proposal surrenders an indexed contract without a quote
        args += ["--interim-check"]
    if advisor_model:
        args += ["--advisor-model"]
    args += ["--paths", "400" if arm == "v15p400" else ("200" if arm in ("v15p200", "v15s3") else "100"), "--last-age", "auto", "--workers", str(workers)] + (["--fee-for-unstated", str(fee_for_unstated)] if fee_for_unstated is not None else []) + ["--out", "{OUT}/%s_%s" % (cid, arm)]
    if arm == "v15s2":
        args += ["--seed", "20261121"]
    if arm == "v15s3":
        args += ["--seed", "20261122"]
    if arm == "v15p400":
        args += ["--seed", "20261123"]
    return args


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-dir", required=True)
    ap.add_argument("--inputs", required=True, help="folder with inputs/ and selection.json (loop/cmp_work2)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="LPL_cmp15_hm:hm")
    ap.add_argument("--nodes", type=int, default=1)
    ap.add_argument("--durations", help="json {task id: measured seconds} (pipeline/measure_durations.py); with it the cores are sized to the work and the longest tasks start first")
    ap.add_argument("--default-est", type=float, default=300.0, help="seconds assumed for a task that is not in --durations")
    ap.add_argument("--max-cores", type=int, default=96)
    ap.add_argument("--wall", default="03:00:00")
    ap.add_argument("--seconds", type=int, default=10000)
    ap.add_argument("--tag", default="cmp15_r1")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--fee-for-unstated", default=None, help="V18: passed to run_client (a rate, or 'none' to switch the projection fee off); default: the engine default")
    ap.add_argument("--arms", default="v14,v15,v15s2,v15p200")
    ap.add_argument("--extra-overlay", action="append", default=[], help="folder (relative to INTEGRATED_ENGINE) laid over the base tree, repeatable (V2: none by default)")
    ap.add_argument("--overlays", action="store_true", help="V1 behaviour: lay overlay_cmp15 and the loop overlays over an older base")
    ap.add_argument("--allow-overlay-over-base", action="store_true", help="V4: an overlay may REPLACE files of the base tree (V3 did this without a word: the old loop overlays over comparison V21); by default the build stops and lists them")
    ap.add_argument("--synth-pkg", default=None, help="V4: the SYNTHETIC_ANNUITY_LONGEVITY folder to ship (default: $LPL_ANNUITY_SYNTH_PKG)")
    ap.add_argument("--synth-root", default=None, help="V4: a data root holding ASSET_DATA_FINAL, COSTS_FINAL and CI_FINAL (default: $LPL_ANNUITY_SYNTH_DATA_ROOT)")
    ap.add_argument("--income-floor", action="store_true", help="V7: every client task also builds the INCOME FLOOR candidates (comparison V24 run_client --income-floor) so the delivered decision weighs them; the single-proposal control arm (v15k1) is left as it is")
    ap.add_argument("--advisor-model", action="store_true", help="add the ILLUSTRATIVE advisor model as a candidate in every run (off by default: only the advisor PIs supplied for the client are compared, none or many)")
    ap.add_argument("--interim-check", dest="interim_check", action="store_true", default=True, help="V12 (default ON): every deciding client task passes --interim-check to comparison V28: if a proposal surrenders an indexed contract inside its crediting term and the CI has no insurer quote, the comparison is re-run at the low and the high end of the surrender value and the answer says whether the decision changes (it never changes the delivered decision)")
    ap.add_argument("--no-interim-check", dest="interim_check", action="store_false", help="V12: leave the interim-value check out")
    ap.add_argument("--no-synth", action="store_true", help="V4: build WITHOUT the package, on purpose: the old end age and annuity terms (the job prints SYNTH_NOT_SHIPPED)")
    a = ap.parse_args()
    ARMS = a.arms.split(",")
    synth = None if a.no_synth else PS.resolve(a.synth_pkg, a.synth_root)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    v4 = tree_entries(a.git_dir, V4_SRC)
    blobs = dict(read_blobs(a.git_dir, {s for _, _, s in v4}))
    v5 = {p: [p, s, x] for p, x, s in v4}
    ov = overlay_files(ROOT / "loop" / "work" / "overlay_cmp15", "") if a.overlays else {}      #: no overlays on  (they are inside it)
    for extra in a.extra_overlay:                                   # LOOP: more overlays on top of  (run_client with --extra-pi, later candidate changes)
        ov.update(overlay_files(ROOT / extra, ""))
    clash = PS.overlay_conflicts(v5, ov)
    if clash and not a.allow_overlay_over_base:
        raise SystemExit("REFUSED: %d overlay file(s) would REPLACE files of %s (the final decider tree), for example %s. Remove the overlay, or pass --allow-overlay-over-base on purpose." % (len(clash), V4_SRC.split(":")[-1], clash[:4]))
    replaced, added = [], []
    for path, data in sorted(ov.items()):
        sha = gitsha(data)
        blobs[sha] = data
        (replaced if path in v5 else added).append(path)
        v5[path] = [path, sha, False]
    trees = {"v14": [[p, s, x] for p, x, s in v4], "v15": list(v5.values())}
    trees["v15s2"] = trees["v15"]
    trees["v15p200"] = trees["v15"]
    trees["v15p400"] = trees["v15"]                                        # LOOP D-030: 4x paths for near-miss clients (more paths, not a looser rule)
    trees["v15s3"] = trees["v15"]                                          # LOOP D-027b: independent third seed, 200 paths: the stability re-run of an apparent switch
    trees["v15k1"] = trees["v15"]                                          # LOOP: same engine, ONE proposal (the lead PI only): the control arm of the multi-proposal test
    sel = json.loads((Path(a.inputs) / "selection.json").read_text(encoding="utf-8"))
    inputs = Path(a.inputs) / "inputs"

    def client_task(cid, arm, has_plan, extras=(), advisors=(), has_pi=True):
        args = client_args(cid, arm, has_plan, extras, advisors, has_pi, income_floor=a.income_floor, interim_check=a.interim_check, advisor_model=a.advisor_model,
                           workers=a.workers, fee_for_unstated=a.fee_for_unstated)
        return {"id": "cmp_%s_%s" % (cid, arm), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", "comparison_engine", "--out", "{OUT}/unused_%s_%s.json" % (cid, arm),
                                                                   "--exec-json", json.dumps(args)], "timeout": 9500 if arm in ("v15s3", "v15p200", "v15p400") else 6000}   # LOOP: a 200-path run of a heavy client (CL026 v15s3) timed out at 6000 s; kept below the 3 h job wall (10,800 s) so that Slurm never kills a task before it records its rc

    tasks = [{"id": "env_info", "cwd": ".", "cmd": ["bash", "-c", "hostname; python --version; python -c 'import numpy, scipy; print(numpy.__version__, scipy.__version__)'; nproc"], "timeout": 300}]
    for arm in [x for x in ("v14", "v15") if x in ARMS]:
        #: ONE PROCESS PER TEST FILE (the way every file passes alone): in one process (`discover`) 5 tests failed and 5 errored on comparison  although each of the 18 files passes alone; the task fails if any file fails
        PER_FILE = 'rc=0; for f in tests/test_*.py; do m=$(basename "$f" .py); echo "== tests.$m"; python -B -m unittest discover -s tests -p "$m.py" -v || rc=1; done; exit $rc'
        for sub, tag, cmd in (("comparison_engine", "unit", ["bash", "-c", PER_FILE]),
                              ("backtest_engine", "btunit", ["env", "BT_TAX_ENGINE={ROOT}/../retirement_engine/tax_engine", "bash", "-c", PER_FILE])):
            tasks.append({"id": "%s_%s" % (tag, arm), "cwd": ".", "cmd": ["python", "-B", "{BASE}/tax_suite_task.py", "--pkg", "{BASE}", "--label", arm, "--subdir", sub, "--out", "{OUT}/unused_%s_%s.json" % (tag, arm),
                                                                          "--exec-json", json.dumps(cmd)], "timeout": 5400})
    for arm in [x for x in ("v15p400", "v15p200", "v15s3", "v15", "v15k1", "v15s2", "v14") if x in ARMS]:          # the slow arm first, so that it starts early
        for s in sel:
            if str(s.get("category", "")).startswith("control_") and arm != "v15k1":      # LOOP: the control clients (current engine, lead PI only) run one arm
                continue
            tasks.append(client_task(s["client"], arm, s["has_plan"], () if arm == "v15k1" else (s.get("extra_pis") or ()), s.get("advisor_pis") or (), s.get("has_pi", True)))
    cores_per_node = 48
    if a.durations:                                       # size the reservation to the work: cores ~ total CPU / longest task (+1), never more than the task count or --max-cores
        dur = json.loads(Path(a.durations).read_text(encoding="utf-8"))
        for t in tasks:
            t["est_s"] = float(dur.get(t["id"], a.default_est))
        total, longest = sum(t["est_s"] for t in tasks), max(t["est_s"] for t in tasks)
        cores = max(1, min(len(tasks), a.max_cores, int(-(-total // longest)) + 1))
        a.nodes = -(-cores // 48)
        cores_per_node = -(-cores // a.nodes)
        print("sized to the work: %d tasks, estimated %.0f CPU-s, longest %.0f s -> %d cores (%d node(s) x %d), estimated wall about %.0f s" % (len(tasks), total, longest, cores_per_node * a.nodes, a.nodes, cores_per_node, max(longest, total / (cores_per_node * a.nodes))))
    stage = Path(tempfile.mkdtemp(prefix="cmp15pkg_"))
    inner = stage / "inner.tar"
    with tarfile.open(inner, "w") as tf:
        add_bytes(tf, "param/bootstrap.sh", BOOT.replace("tax-suite", "cmp15-check").encode(), 0o755)
        for spec in a.names.split(","):
            name, part = spec.split(":")
            sb = SBATCH.replace("__NAME__", name).replace("__PART__", part).replace("__NODES__", str(a.nodes)).replace("__PERNODE__", str(cores_per_node)).replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds)).replace("__TAG__", a.tag).replace("__SUITE__", SUITE).replace("__SYNTH__", PS.sbatch_block(bool(synth)))
            add_bytes(tf, "param/%s.sbatch" % name, sb.encode(), 0o755)
        for sha, data in blobs.items():
            add_bytes(tf, SUITE + "/blobs/" + sha, data)
        conversions = {}
        for f in sorted(inputs.iterdir()):
            raw = f.read_bytes()
            if f.name.endswith(".persona.json"):
                new_raw = persona_to_0120(raw)
                if new_raw is not raw:
                    conversions[f.name.split(".")[0]] = {"persona": "0.14.0 -> 0.12.0", "dropped": ["retirement.other_income[].covered_by_social_security"], "effect": "only switches the Vermont and Minnesota government-pension rules (SCHEMA_0.14.0_CHANGE.md); the converter then uses its default"}
                raw = new_raw
            add_bytes(tf, SUITE + "/inputs/" + f.name, raw)
        add_bytes(tf, SUITE + "/inputs/_input_conversions.json", json.dumps(conversions, indent=1).encode())
        print("input conversions recorded:", sorted(conversions))
        add_bytes(tf, SUITE + "/trees.json", json.dumps(trees).encode())
        add_bytes(tf, SUITE + "/tasks.json", json.dumps(tasks, indent=1).encode())
        for f in ("cmd_worker.py", "tax_suite_task.py", "tax_suite_runner.py"):
            tf.add(str(ROOT / "pipeline" / f), arcname=SUITE + "/" + f)
        if synth:                                           #: the package, its data root and the checker go with the job; the sbatch file unpacks, exports and checks them
            shipped = PS.add_synth(lambda arc, data: add_bytes(tf, arc, data), lambda arc, p: tf.add(str(p), arcname=arc), SUITE + "/", synth[0], synth[1], ROOT / "loop" / "param_pkg")
            print("synthetic package shipped:", shipped)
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
    print("package %s %.0f MB, %d tasks (%d clients x 4 arms + 4 unit-test tasks); v4 %d files, v5 %d files; overlay replaced %d, added %d" % (
        out, out.stat().st_size / 1e6, len(tasks), len(sel), len(v4), len(v5), len(replaced), len(added)))
    print("replaced:", replaced)
    print("added:", added)


if __name__ == "__main__":
    main()
