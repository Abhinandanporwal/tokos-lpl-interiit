#!/bin/bash
# ONE COMMAND for the delivered decision (D-043b, FINAL_STACK.md): builds the stage-B package with the FINAL decider stack and the three seeds, uploads and submits it on Param,
# waits for the job, collects and unpacks the result, and writes <out>/delivered/<client>.json (switch only if all three seeds agree).
#   bash pipeline/run_stage_b.sh <tag> <inputs_dir_with_selection.json_and_inputs/> [nodes] [wall]
# Needs the user's Param login (loop/param_gateway.json) and the repository clone at../repository. The decider stack is the list below; do not change it without logging a decision.
TAG=$1; INP=$2; NODES=${3:-2}; WALL=${4:-05:00:00}
cd "$(dirname "$0")/.." || exit 1
: "${LPL_ANNUITY_SYNTH_PKG:?set LPL_ANNUITY_SYNTH_PKG to the SYNTHETIC_ANNUITY_LONGEVITY folder (main: data/synthetic_annuity_longevity_2026-11-30)}"      # the builder ships it to Param
: "${LPL_ANNUITY_SYNTH_DATA_ROOT:?set LPL_ANNUITY_SYNTH_DATA_ROOT to the data root holding ASSET_DATA_FINAL, COSTS_FINAL and CI_FINAL}"
export LPL_ANNUITY_SYNTH_PKG LPL_ANNUITY_SYNTH_DATA_ROOT
if [ "${LPL_REQUIRE_SYNTH:-1}" = "1" ]; then python pipeline/synth_check.py --out loop/_synth_check.json || { echo "the synthetic annuity package is not usable: stopping (unset LPL_REQUIRE_SYNTH to run the old behaviour: end age 95, annuity terms)"; exit 4; }; fi   # fail fast instead of silently reproducing the old numbers
[ -f loop/param_gateway.json ] || { echo "Param login missing (loop/param_gateway.json)"; exit 2; }
W=loop/work; E=""   # NO overlays.  still passed overlay_loop_r2..r11 here, which would replace 7 distinct files of comparison  (dominance.py, metrics.py, report_html.py, run_retirement.py and three tests) with old loop versions;  already holds all of them
IC=""; [ "${LPL_INTERIM_CHECK:-1}" = "0" ] && IC="--no-interim-check"    # the interim-value check is ON by default (comparison); LPL_INTERIM_CHECK=0 leaves it out
FL=""; [ "${LPL_INCOME_FLOOR:-0}" = "1" ] && FL="--income-floor"    # OFF by default (the project owner has not yet said yes to the floor in delivered decisions); LPL_INCOME_FLOOR=1 adds the income floor candidates
WK="${LPL_WORKERS:-1}"    # projection worker processes per client run: 1 by default = the same cores per run as before; more (4, 8) give the same numbers faster at the price of that many cores per run (proven identical on 30 runs); ask for that many cores per task when submitting
python pipeline/build_loop_package.py $FL $IC --workers $WK --git-dir ../repository --inputs "$INP" --out loop/param_pkg/lpl_pkg_$TAG.tar --names LPL_${TAG}_cpu:cpu --arms v15,v15s2,v15s3 $E --default-est 300 --nodes "$NODES" --wall "$WALL" --tag "$TAG" > $W/build_$TAG.log 2>&1
head -2 $W/build_$TAG.log | cut -c1-200
sed "s/g8ab/$TAG/g" $W/submit_chain_g8ab.sh > $W/submit_chain_$TAG.sh
bash $W/submit_chain_$TAG.sh > $W/_chain_$TAG.log 2>&1
JOB=""
for k in $(seq 1 40); do   # the job id is read from the queue by its name (python parses the JSON; shell parsing broke on Windows line endings)
  JOB=$(PYTHONIOENCODING=utf-8 python pipeline/queue_id.py "LPL_${TAG}_cpu")
  [ -n "$JOB" ] && break
  sleep 15
done
[ -n "$JOB" ] || { echo "job LPL_${TAG}_cpu not found in the queue"; exit 3; }
echo "job $JOB submitted"
# a queue that cannot be read (gateway down) is NOT "job gone": wait and read it again (queue_id.py exits 2 then); only a readable queue without the job ends the wait
wait_gone() { while true; do o=$(PYTHONIOENCODING=utf-8 python pipeline/queue_id.py "$1"); rc=$?; if [ $rc -eq 2 ]; then echo "Param gateway not reachable: waiting, the job is NOT taken as finished ($(date +%H:%M))"; sleep 120; continue; fi; [ -z "$o" ] && return 0; sleep 60; done; }
wait_gone "LPL_${TAG}_cpu"
python pipeline/param_cli.py collect "$JOB" > /dev/null
mkdir -p loop/param_pkg/r_$JOB && tar -xf loop/param_pkg/result_$JOB.tar -C loop/param_pkg/r_$JOB
grep COMPLETENESS loop/param_pkg/r_$JOB/job/*.out
python pipeline/stable_decision.py loop/param_pkg/r_$JOB/out_$JOB | tail -1
# ONE output file per client (final/<client>.json): the delivered decision, the complete comparison of every seed, the optimiser stage, the assumptions and limitations, the provenance
SELF="$INP/selection.json"; ROWS="${LPL_STAGE_A_ROWS:-}"
python pipeline/final_output.py --stageb loop/param_pkg/r_$JOB/out_$JOB --selection "$SELF" ${ROWS:+--rows $ROWS} --ci-dir "$INP/inputs" --out loop/param_pkg/r_$JOB/out_$JOB/final | tail -1
echo "single output files: loop/param_pkg/r_$JOB/out_$JOB/final/"
echo "delivered decisions: loop/param_pkg/r_$JOB/out_$JOB/delivered/"
