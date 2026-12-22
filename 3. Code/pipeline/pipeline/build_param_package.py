"""BUILD the Param upload package (one tar, streamed over ONE ssh login; see PARAM_PLAN.md). Submits nothing, touches no cluster.

    _venv\\Scripts\\python.exe pipeline\\build_param_package.py --clients CL001,CL002,... --out loop\\param_pkg\\lpl_pkg.tar --tasks 8 --wall 00:45:00

Package = engines (optimiser, transition), pipeline, the final data the optimiser reads (dataroot.tar.xz, byte-identical copies, locked), the chosen clients, param/bootstrap.sh and param/LPL_probe.sbatch.
On Param the venv $HOME/LPL_env (setup_env.sh) supplies the libraries, so no wheels are shipped.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import param_synth as PS  # noqa: E402: ships the synthetic annuity package to Param, fails the job when it is not usable

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = ROOT.parent
DATA_SRC = Path(__import__("os").environ["LPL_DATAROOT"]) if __import__("os").environ.get("LPL_DATAROOT") else PROJECT / "INTEGRATION_2026-11-17" / "data" / "unzipped"      # D-042: LPL_DATAROOT points at a versioned data copy (for example the one truncated at Oct 2024)
DATA_LIST = ROOT / "loop" / "dataroot_files.txt"
CI_DIR = __import__("os").environ.get("LPL_CI_FINAL_DIR")      #: a folder `CI_FINAL` (holding CI_FINAL/schema, CI_FINAL/validators...) that REPLACES the CI_FINAL of the data root in the stage-A package: the old data/unzipped has a CI schema that only knows 0.1.0, so a CI that carries the insurer's quote (0.1.2) would be refused in stage A


def data_source(rel, data_src, ci_dir):
    """the file that goes into the stage-A data tar for the listed path `rel`; None = leave it out (a cache file of the old CI_FINAL that the replacing package does not have)"""
    if ci_dir and rel.startswith("CI_FINAL/"):
        p = Path(ci_dir) / rel[len("CI_FINAL/"):]
        return p if p.exists() else None
    return Path(data_src) / rel

PFX = __import__("os").environ.get("LPL_E2E_DIR", "")      # M-067: nest the package under job/<PFX>/ so two packages can be staged and run at the same time (param/ stays at job/param)
ENG = Path(__import__("os").environ["LPL_ENGINES"]) if __import__("os").environ.get("LPL_ENGINES") else ROOT / "engines"      # M-067: LPL_ENGINES points at a folder holding optimiser/ and transition/ (an engine version from the branches), for old-versus-new runs
CL = PROJECT / "CLIENTS_100_2026-11-16"

BOOTSTRAP = r'''#!/bin/bash
# runs ON Param right after the upload (stage only: it submits NOTHING; jobs go only through the gateway's checked sbatch).
set -euo pipefail
W=${LPL_WORK:-/scratch/$USER/LPL_work}
cd "$W/job"
echo "== verify package"; sha256sum -c SHA256SUMS --quiet && echo "package checksums OK"
source "$W/env/bin/activate"
python -c "import numpy,scipy,cvxpy,pandas; print('venv OK', numpy.__file__)"
PYTHONPATH="$PWD/engines/optimiser:$PWD/engines/transition/src:$PWD/pipeline" python -c "import optengine, transition; print('engines import OK')"
echo "== idle cpu nodes (read-only)"; sinfo -h -p cpu -o "%P idle-nodes=%D" -t idle
echo "STAGE ONLY: nothing submitted"
'''

SBATCH = r'''#!/bin/bash
#SBATCH --job-name=__NAME__
#SBATCH -A nsmext
#SBATCH --partition=cpu
#SBATCH --nodes=__NODES__
#SBATCH --ntasks-per-node=__PERNODE__
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
# D-037. Whole idle nodes only (__PERNODE__ tasks each): the job takes what is idle at the moment of submission and not a core more.
echo "host: $(hostname)  start: $(date)  nodes: $SLURM_JOB_NUM_NODES  tasks: $SLURM_NTASKS"; lscpu | grep -E "Model name|^CPU\(s\)"; free -g | head -2
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"
export PYTHONNOUSERSITE=1
export LPL_CHILD_TIMEOUT=__CHILD__
export LPL_ASSET_WINDOW_END=__AWE__
export LPL_STORE_ALL=__STOREALL__
cd "$W/job"
# the final data, unpacked ONCE into a folder named by the checksum of the data tar (D-037: the old `if [ ! -d dataroot ]` kept a STALE copy from an earlier job: job 809409 validated against an old persona schema)
TAG=$(sha256sum dataroot.tar.xz | cut -c1-12)
SRC="$W/job/dataroot_$TAG"
if [ ! -f "$SRC/.ready" ]; then
  rm -rf "$SRC.tmp" "$SRC"; mkdir -p "$SRC.tmp" && tar xJf dataroot.tar.xz -C "$SRC.tmp" && mv "$SRC.tmp/dataroot" "$SRC" && touch "$SRC/.ready" && echo "data unpacked: $(du -sh "$SRC" | cut -f1) as dataroot_$TAG"
fi
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT/claims"
__SYNTH__
# one copy of the data per NODE in /tmp (the workers of a node read it from there, not all from the shared disk)
srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash -c 'rm -rf /tmp/LPL_dr_'$SLURM_JOB_ID' && cp -r "'"$SRC"'" /tmp/LPL_dr_'$SLURM_JOB_ID' && echo "$(hostname) data copied"' | sort | uniq -c | head -3
# one srun starts one worker per task; worker line = SLURM_PROCID; each worker loads the market data once, takes its own clients first and then the clients nobody took (claims folder), with a time cap per client
srun bash -c 'python pipeline/cluster_worker.py --line $SLURM_PROCID --lines $SLURM_NTASKS --seconds __SECONDS__ --clients clients/list.json --dataroot /tmp/LPL_dr_'$SLURM_JOB_ID' --out "'"$OUT"'" --work "/tmp/LPL_$SLURM_JOB_ID" --claims "'"$OUT"'/claims" --client-cap __CAP__ --tax-model __TAXMODEL__ --feedback __FEEDBACK__ __EST__'
echo "end: $(date)"; ls "$OUT" | head -3; ls "$OUT/claims" | wc -l
srun --ntasks=$SLURM_JOB_NUM_NODES --ntasks-per-node=1 bash -c 'rm -rf /tmp/LPL_dr_'$SLURM_JOB_ID' /tmp/LPL_'$SLURM_JOB_ID' 2>/dev/null || true'
'''


RUN_TESTS = r"""#!/bin/bash
# runs ON a compute node inside LPL_tests.sbatch: every test module of the two engines as its own process, many at a time (the suites that make the laptop lag).
set -u
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"; export PYTHONNOUSERSITE=1
J="$W/job/tests_job"; rm -rf "$J/x"; mkdir -p "$J/x"; cd "$J/x"
tar xzf "$J/payload.tgz" && echo "payload unpacked: $(du -sh "$J/x" | cut -f1)"
P="$J/x/P"; TAX="$P/INTEGRATION_2026-11-17/tax_engine/annual_tax_engine_v2"; TR="$P/INTEGRATION_2026-11-17/transition_engine/transition_engine_v2"
mkdir -p "$TAX/outputs"        # several tax tests write here (the payload leaves the folder out: found 18 Nov, four modules failed only for that)
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT"; : > "$OUT/status.txt"
JOBS="$OUT/jobs.txt"; : > "$JOBS"
if [ "${USE_ONLY:-0}" = 1 ] && [ -s "$W/job/param/only.txt" ]; then cp "$W/job/param/only.txt" "$JOBS"; echo "ONLY list: $(wc -l < "$JOBS") jobs"; else
# longest first (the transition's engine, moves, random universe, gateway, annuity ones), then everything else
for m in test_engine test_random_universe test_moves test_gateway test_annuity_branches test_policy_and_audit test_stress_regressions test_form8606; do [ -f "$TR/tests/$m.py" ] && echo "tr default $m" >> "$JOBS"; done
for m in $(ls "$TAX/tests"/test_*.py | sed 's#.*/##; s#\.py$##'); do [ "$m" = test_git_push_preparation ] && continue; echo "tax default $m" >> "$JOBS"; echo "tax fast $m" >> "$JOBS"; done   # test_git_push_preparation needs git (not on the nodes): run it on the laptop
for m in $(ls "$TR/tests"/test_*.py | sed 's#.*/##; s#\.py$##'); do [ "$m" = test_cost_many ] && continue; grep -q "^tr default $m\$" "$JOBS" || echo "tr default $m" >> "$JOBS"; done   # test_cost_many starts one pool worker per reported core (48 on 44 allotted): run it on the laptop
fi
echo "jobs: $(wc -l < "$JOBS")"
one() {
  kind=$1; mode=$2; m=$3; t0=$(date +%s)
  if [ "$kind" = tax ]; then cd "$TAX"; if [ "$mode" = fast ]; then export ANNUAL_TAX_FAST=1; fi; timeout ${PER_MODULE_TIMEOUT:-1500} python -W ignore -m unittest tests.$m > "$OUT/${kind}_${mode}_$m.log" 2>&1; rc=$?
  else cd "$TR"; timeout ${PER_MODULE_TIMEOUT:-1500} python -W ignore -m unittest discover -s tests -p "$m.py" > "$OUT/${kind}_${mode}_$m.log" 2>&1; rc=$?; fi
  ran=$(grep -o "^Ran [0-9]* test" "$OUT/${kind}_${mode}_$m.log" | grep -o "[0-9]*" | head -1)
  echo "$kind $mode $m rc=$rc ran=${ran:-0} seconds=$(( $(date +%s) - t0 ))" >> "$OUT/status.txt"
}
export -f one; export TAX TR OUT
xargs -P ${NPROC:-40} -L1 bash -c 'one $0 $1 $2' < "$JOBS"
echo "finished: $(wc -l < "$OUT/status.txt") modules, failures: $(grep -vc 'rc=0' "$OUT/status.txt")"
grep -v "rc=0" "$OUT/status.txt" | head -20
python - <<PY
import re
tot={}
for l in open("$OUT/status.txt"):
    m=re.match(r"(\w+) (\w+) (\S+) rc=(\d+) ran=(\d+)",l)
    if m: tot[(m[1],m[2])]=tot.get((m[1],m[2]),0)+int(m[5])
print("tests run:", tot)
PY
rm -rf "$J/x"
"""

RUN_STRESS = r"""#!/bin/bash
# runs ON a compute node inside LPL_stress.sbatch: one stress worker per seed (tools/stress_new_pieces.py of the tax engine), many at a time.
set -u
W=${LPL_WORK:-/scratch/$USER/LPL_work}
source "$W/env/bin/activate"; export PYTHONNOUSERSITE=1
J="$W/job/tests_job"; rm -rf "$J/y"; mkdir -p "$J/y"; cd "$J/y"
tar xzf "$J/payload.tgz" && echo "payload unpacked: $(du -sh "$J/y" | cut -f1)"
P="$J/y/P"; TAX="$P/INTEGRATION_2026-11-17/tax_engine/annual_tax_engine_v2"; mkdir -p "$TAX/outputs"
OUT="$W/out_$SLURM_JOB_ID"; mkdir -p "$OUT"; : > "$OUT/status.txt"
cd "$TAX"
export OUT P SECONDS_EACH=${SECONDS_EACH:-1200}
seq ${SEED0:-1} ${SEED1:-40} | xargs -P ${NPROC:-40} -I{} bash -c 'python -W ignore tools/stress_new_pieces.py --seed {} --seconds $SECONDS_EACH --out "$OUT/stress_seed_{}.json" --clients "$P/CLIENTS_100_2026-11-16" > "$OUT/stress_seed_{}.log" 2>&1; echo "seed {} rc=$?" >> "$OUT/status.txt"'
python - <<PY
import glob, json
tot, fails, rounds, checks = 0, [], 0, {}
for f in sorted(glob.glob("$OUT/stress_seed_*.json")):
    d = json.load(open(f)); tot += d["n_failures"]; rounds += d["rounds"]; fails += [dict(x, seed=d["seed"]) for x in d["failures"][:5]]
    for k, v in d["checks"].items(): checks[k] = checks.get(k, 0) + v
print("workers:", len(glob.glob("$OUT/stress_seed_*.json")), "rounds:", rounds, "checks:", sum(checks.values()), checks, "failures:", tot)
for x in fails[:15]: print(x["seed"], x["family"], x["what"], x["inputs"])
PY
cat "$OUT/status.txt" | grep -v "rc=0" | head
rm -rf "$J/y"
"""

STRESS_SBATCH = r"""#!/bin/bash
#SBATCH --job-name=LPL_stress
#SBATCH -A nsmext
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=40
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
# no --mem: the nodes' memory is not declared to Slurm. One node, 40 cores, one random-input stress worker per core.
echo "host: $(hostname)  start: $(date)"; lscpu | grep -E "Model name|^CPU\(s\)"; free -g | head -2
W=${LPL_WORK:-/scratch/$USER/LPL_work}
NPROC=40 SECONDS_EACH=__EACH__ bash "$W/job/param/run_stress.sh"
echo "end: $(date)"
"""

TESTS_SBATCH = r"""#!/bin/bash
#SBATCH --job-name=LPL_tests
#SBATCH -A nsmext
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=44
#SBATCH --cpus-per-task=1
#SBATCH --time=__WALL__
#SBATCH --output=%x_%j.out
# no --mem: the nodes' memory is not declared to Slurm. One node, 44 cores: the test modules of both engines run as separate processes.
echo "host: $(hostname)  start: $(date)"; lscpu | grep -E "Model name|^CPU\(s\)"; free -g | head -2
W=${LPL_WORK:-/scratch/$USER/LPL_work}
NPROC=40 bash "$W/job/param/run_tests.sh"
echo "end: $(date)"
"""


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clients", required=True)
    ap.add_argument("--out", default=str(ROOT / "loop" / "param_pkg" / "lpl_pkg.tar"))
    ap.add_argument("--tasks", type=int, default=8)
    ap.add_argument("--wall", default="00:45:00")
    ap.add_argument("--seconds", type=int, default=2400)
    ap.add_argument("--nodes", type=int, default=1, help="D-032 campaign: nodes of the job (48 cores each; the gateway refuses more than 20 nodes / 960 cores)")
    ap.add_argument("--name", default="LPL_probe", help="job name (must start with LPL_)")
    ap.add_argument("--durations", default="", help="LOOP 25 Nov: json {entry id (e.g. CL002__C): measured wall seconds} from earlier rows (pipeline/measure_client_durations.py); the cores are then sized to the work (total / longest + 1, at most --max-cores) and the longest clients start first")
    ap.add_argument("--default-est", type=float, default=900.0, help="seconds assumed for an entry that is not in --durations")
    ap.add_argument("--max-cores", type=int, default=96)
    ap.add_argument("--arms", default="", help="D-032: arms as ID:tax_model:feedback,... e.g. A:old:off,C:transition:on; every client is solved once per arm (ids get '__<ID>' appended)")
    ap.add_argument("--per-node", type=int, default=48, help="D-037: tasks per node (the cpu nodes have 48 cores)")
    ap.add_argument("--client-cap", type=int, default=1500, help="D-037: seconds one client may run before it is stopped and written as a time-cap row")
    ap.add_argument("--child-timeout", type=int, default=600, help="D-037: seconds one exact pricing call may run")
    ap.add_argument("--asset-window-end", default="", help="D-043: market-data window end for the optimiser (for example 2024-10-31 with the truncated data root); empty = the normal 2026-10-31")
    ap.add_argument("--tests-payload", default=None, help="a tests_payload.tgz built by build_param_tests_payload.py: adds the TEST job (param/LPL_tests.sbatch)")
    ap.add_argument("--tests-wall", default="01:00:00")
    ap.add_argument("--synth-pkg", default=None, help="V4: the SYNTHETIC_ANNUITY_LONGEVITY folder to ship (default: $LPL_ANNUITY_SYNTH_PKG)")
    ap.add_argument("--synth-root", default=None, help="V4: a data root holding ASSET_DATA_FINAL, COSTS_FINAL and CI_FINAL (default: $LPL_ANNUITY_SYNTH_DATA_ROOT)")
    ap.add_argument("--no-synth", action="store_true", help="V4: build WITHOUT the package, on purpose: the old end age and annuity terms (the job prints SYNTH_NOT_SHIPPED)")
    a = ap.parse_args()
    synth = None if a.no_synth else PS.resolve(a.synth_pkg, a.synth_root)
    specs = a.clients.split(",")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="lpl_stage_"))
    ign = shutil.ignore_patterns("__pycache__", "*.pyc", "results", "tests", "examples", "dashboard", "_audit", "docs", "stress")
    shutil.copytree(ENG / "optimiser" / "optengine", stage / "engines" / "optimiser" / "optengine", ignore=ign)
    shutil.copytree(ENG / "transition" / "src", stage / "engines" / "transition" / "src", ignore=ign)
    _ov = __import__("os").environ.get("LPL_OPT_OVERLAY", "")                      # LOOP: a folder laid over engines/optimiser/optengine (a patch under test); every file it replaces or adds is listed
    if _ov:
        _src = Path(_ov)
        for _f in sorted(_src.rglob("*")):
            if _f.is_file() and "__pycache__" not in _f.parts:
                _dst = stage / "engines" / "optimiser" / "optengine" / _f.relative_to(_src)
                _dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(_f, _dst)
                print("overlay:", _f.relative_to(_src).as_posix())
    shutil.copytree(ENG / "transition" / "reference", stage / "engines" / "transition" / "reference", ignore=ign)
    (stage / "pipeline").mkdir()
    for f in ("cluster_worker.py", "integrated.py", "price_child.py", "scoring.py", "blend.py", "tax_fast.py", "feedback.py", "income_basis.py", "input_policy.py", "lotaware.py"):
        shutil.copy2(HERE / f, stage / "pipeline" / f)
    (stage / "clients").mkdir()
    base_lst = []                                                                       # [(id, persona src, ci src)]
    for sp in specs:
        if sp.startswith("@"):
            for c in json.load(open(sp[1:], encoding="utf-8")):
                base_lst.append((c["id"], Path(c["persona_path"]), Path(c["ci_path"])))
        else:
            base_lst.append((sp, CL / "personas" / f"{sp}.json", CL / "ci" / f"{sp}_ci.json"))
    ids = [b[0] for b in base_lst]
    if len(set(ids)) != len(ids):
        raise SystemExit("duplicate client ids in the list")
    arms = [x.split(":") for x in a.arms.split(",") if x] or [[""]]
    lst = []
    n_cut = 0
    for i, ps, cs in base_lst:
        pj = json.loads(Path(ps).read_text(encoding="utf-8"))
        if isinstance(pj.get("label"), str) and len(pj["label"]) > 120:                 # D-037: the schema limit is 120 characters; the old mutants (M41, G32) had longer ones and were refused by the intake
            pj["label"] = pj["label"][:117] + "..."
            n_cut += 1
            (stage / "clients" / f"{i}.json").write_text(json.dumps(pj, ensure_ascii=False, indent=1), encoding="utf-8")
        else:
            shutil.copy2(ps, stage / "clients" / f"{i}.json")
        shutil.copy2(cs, stage / "clients" / f"{i}_ci.json")
    if n_cut:
        print(f"labels cut to 120 characters: {n_cut}")
    for arm in arms:                                                                    # arm-major order: with i % lines assignment the two arms of a client land on different lines
        for i, ps, cs in base_lst:
            e = {"id": i + ("__" + arm[0] if arm[0] else ""), "base": i, "persona": f"clients/{i}.json", "ci": f"clients/{i}_ci.json"}
            if arm[0]:
                e.update({"arm": arm[0], "tax_model": arm[1], "feedback": arm[2] == "on"})
            lst.append(e)
    (stage / "clients" / "list.json").write_text(json.dumps(lst), encoding="utf-8")
    est_arg = ""
    if a.durations:
        import math
        dur = json.loads(Path(a.durations).read_text(encoding="utf-8"))
        est = {e["id"]: float(dur.get(e["id"], dur.get(e["base"] + "__C", a.default_est))) for e in lst}
        total, longest = sum(est.values()), max(est.values())
        cores = max(1, min(len(lst), a.max_cores, math.ceil(total / longest) + 1))
        a.nodes = math.ceil(cores / 48)
        a.per_node = math.ceil(cores / a.nodes)
        (stage / "clients" / "est.json").write_text(json.dumps(est), encoding="utf-8")
        est_arg = "--est clients/est.json"
        print(f"sized to the work: {len(lst)} entries, total {total:.0f} s, longest {longest:.0f} s -> {cores} cores ({a.nodes} node(s) x {a.per_node}); expected wall about {max(longest, total / cores):.0f} s; expected use {100 * total / (cores * max(longest, total / cores)):.0f}%")
    with tarfile.open(stage / "dataroot.tar.xz", "w:xz", preset=9) as tf:             # lossless: byte-identical on extraction
        for rel in DATA_LIST.read_text(encoding="utf-8").split("\n"):
            rel = rel.strip()
            if rel:
                src = data_source(rel, DATA_SRC, CI_DIR)
                if src is not None:
                    tf.add(src, arcname="dataroot/" + rel)
    if synth:                                                                           #: the package, its data root and the checker; the sbatch file unpacks, exports and checks them
        def _put(arc, data):
            (stage / arc).parent.mkdir(parents=True, exist_ok=True)
            (stage / arc).write_bytes(data)

        def _put_file(arc, src):
            (stage / arc).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, stage / arc)

        print("synthetic package shipped:", PS.add_synth(_put, _put_file, "", synth[0], synth[1], ROOT / "loop" / "param_pkg"))
    (stage / "param").mkdir()
    (stage / "param" / "bootstrap.sh").write_text(BOOTSTRAP.replace("$PWD/engines", "$PWD/" + PFX + "/engines").replace("$PWD/pipeline", "$PWD/" + PFX + "/pipeline") if PFX else BOOTSTRAP, encoding="utf-8", newline="\n")
    (stage / "param" / "setup_env.sh").write_bytes((ROOT / "loop" / "param" / "setup_env.sh").read_bytes().replace(b"\r\n", b"\n"))   # bash on Param rejects CRLF (found 18 Nov)
    (stage / "param" / (a.name + ".sbatch")).write_text((SBATCH.replace('cd "$W/job"', 'cd "$W/job/' + PFX + '"') if PFX else SBATCH).replace("--partition=cpu", "--partition=" + __import__("os").environ.get("LPL_PARTITION", "cpu")).replace("__EST__", est_arg).replace("__NAME__", a.name).replace("__NODES__", str(a.nodes)).replace("__PERNODE__", str(a.per_node)).replace("__CAP__", str(a.client_cap)).replace("__CHILD__", str(a.child_timeout)).replace("__AWE__", a.asset_window_end).replace("__STOREALL__", "1" if __import__("os").environ.get("LPL_STORE_ALL") == "1" else "0").replace("__WALL__", a.wall).replace("__SECONDS__", str(a.seconds)).replace("__TAXMODEL__", "old").replace("__FEEDBACK__", "off").replace("__SYNTH__", PS.sbatch_block(bool(synth))), encoding="utf-8", newline="\n")
    if a.tests_payload:
        (stage / "tests_job").mkdir()
        shutil.copy2(a.tests_payload, stage / "tests_job" / "payload.tgz")
        (stage / "param" / "run_tests.sh").write_text(RUN_TESTS, encoding="utf-8", newline="\n")
        (stage / "param" / "LPL_tests.sbatch").write_text(TESTS_SBATCH.replace("__WALL__", a.tests_wall), encoding="utf-8", newline="\n")
        (stage / "param" / "run_stress.sh").write_text(RUN_STRESS, encoding="utf-8", newline="\n")
        (stage / "param" / "LPL_stress.sbatch").write_text(STRESS_SBATCH.replace("__WALL__", "00:40:00").replace("__EACH__", "1500"), encoding="utf-8", newline="\n")
    for f in (stage / "param").iterdir():
        if b"\r" in f.read_bytes():
            raise SystemExit("refusing to build: carriage return in " + f.name + " (bash on Param cannot run it)")
    def arc(rel):
        return (PFX + "/" + rel) if (PFX and not rel.startswith("param/")) else rel

    sums = []
    for p in sorted(stage.rglob("*")):
        if p.is_file():
            sums.append(f"{sha(p)}  {arc(p.relative_to(stage).as_posix())}")
    (stage / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    with tarfile.open(out, "w") as tf:                                                  # plain tar: the data part is already xz
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                ti = tf.gettarinfo(p, arcname=arc(p.relative_to(stage).as_posix()) if p.name != "SHA256SUMS" else "SHA256SUMS")
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = ""
                ti.mode = 0o755 if p.suffix in (".sh", ".sbatch") else 0o644
                with open(p, "rb") as f:
                    tf.addfile(ti, f)
    shutil.rmtree(stage, ignore_errors=True)
    print(f"package {out}  {out.stat().st_size/1e6:.0f} MB  clients={len(ids)}{'' if len(ids) > 12 else ' ' + str(ids)}  entries={len(lst)}  nodes={a.nodes} tasks={a.tasks} wall={a.wall} script=param/{a.name}.sbatch")


if __name__ == "__main__":
    main()
