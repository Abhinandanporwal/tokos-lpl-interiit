#!/bin/bash
# THE END-TO-END ENGINE IN ONE COMMAND (FINAL_STACK.md): clients -> candidate generation (stage A, generator r5) -> K=3 selection -> comparison with the final decider stack on three seeds
# (stage B) -> the DELIVERED decision per client (switch only if all three seeds agree, else keep).
#   bash pipeline/run_end_to_end.sh <tag> <clients_list.json> [nodes_for_stage_b] [wall_for_stage_b]
# <clients_list.json> = [{"id": "...", "persona_path": "...", "ci_path": "..."},...]. Needs the user's Param login (loop/param_gateway.json); heavy compute runs on Param only.
TAG=$1; LIST=$2; NODES=${3:-2}; WALL=${4:-05:00:00}
cd "$(dirname "$0")/.." || exit 1
# the synthetic annuity and longevity package must be reachable on the compute nodes (end age, annuity terms)
: "${LPL_ANNUITY_SYNTH_PKG:?set LPL_ANNUITY_SYNTH_PKG to the SYNTHETIC_ANNUITY_LONGEVITY folder (main: data/synthetic_annuity_longevity_2026-11-30)}"
: "${LPL_ANNUITY_SYNTH_DATA_ROOT:?set LPL_ANNUITY_SYNTH_DATA_ROOT to the data root holding ASSET_DATA_FINAL}"
export LPL_ANNUITY_SYNTH_PKG LPL_ANNUITY_SYNTH_DATA_ROOT
if [ "${LPL_REQUIRE_SYNTH:-1}" = "1" ]; then python pipeline/synth_check.py --out loop/_synth_check.json || { echo "the synthetic annuity package is not usable: stopping (unset LPL_REQUIRE_SYNTH to run the old behaviour: end age 95, annuity terms)"; exit 4; }; fi   # fail fast instead of silently reproducing the old numbers
[ -f loop/param_gateway.json ] || { echo "Param login missing (loop/param_gateway.json)"; exit 2; }
W=loop/work; A=${TAG}a; export PYTHONIOENCODING=utf-8
# ---- stage A
# stage A runs the optimiser of the BRANCH (default optimiser_transition_engine_V14), not the local engines/ folder: that one has none of the  changes (horizon, annuity exit terms, history guard)
# and an older transition source, and the old LPL_OPT_OVERLAY (overlay_opt_r5) would overwrite files of. LPL_OPT_REF=<ref>:<folder> picks another version.
OPTREF=${LPL_OPT_REF:-origin/optimiser_transition_engine_versions:optimiser_transition_engine_V25}   # =  + the optimiser pays the switch tax from the portfolio like the transition engine (cash_for_taxes off) and a short history no longer skips the loss limit (the transition engine inside is 's; this pipeline needs  or later);:  =  + options.min_completion, follow_record per account and the unshown required withdrawal; this pipeline NEEDS it ( refuses its pricing settings, so no proposal would be priced);:  =  +a CI whose schema version the data root does not know is refused in one sentence (the CI_FINAL package of main, data/schemas_2026-12-01, knows 0.1.2);:  =  + the insurer's quoted cash surrender value (CI 0.1.2) is the exit cost of a held annuity;:  =  + the optimiser's held variable and one-year indexed annuities (O4, O5) and whole-contract rounding of annuity sales;:  =  + held-away employer plans swapped in-plan as client trades (option held_away_plans);:  =  + the gateway's account-placement check (a record whose placement the engine does not reproduce is untrusted);:  =  + transition 
OPTDIR=loop/_opt_$(echo "${OPTREF##*:}" | tr -c "A-Za-z0-9_" "_")
if [ ! -d "$OPTDIR/engines/optimiser" ]; then mkdir -p "$OPTDIR" && git -c core.autocrlf=false -c core.eol=lf -C ../repository archive "${OPTREF%%:*}" "${OPTREF##*:}/engines" | tar -x -C "$OPTDIR" --strip-components=1 || { echo "could not read $OPTREF from ../repository (git fetch first)"; exit 5; }; fi
export LPL_ENGINES="$PWD/$OPTDIR/engines"; unset LPL_OPT_OVERLAY
echo "stage A engines: $OPTREF"
export LPL_CI_FINAL_DIR="${LPL_CI_FINAL_DIR:-$LPL_ANNUITY_SYNTH_DATA_ROOT/CI_FINAL}"    # stage A ships the CI_FINAL package that knows CI 0.1.2 (the data root of stage A is the old data/unzipped, whose CI schema only knows 0.1.0)
python -c "import json,os,sys;e=json.load(open(os.path.join(os.environ['LPL_CI_FINAL_DIR'],'CI_FINAL','schema','ci.schema.json')))['properties']['schema_version'];v=e.get('enum') or [e.get('const')];sys.exit(0 if '0.1.2' in v else 1)" || { echo "the CI_FINAL package of LPL_CI_FINAL_DIR does not know CI schema 0.1.2: stopping (data/schemas_2026-12-01/CI_FINAL_0.1.2.zip of the main branch)"; exit 5; }
LPL_STORE_ALL=1 ./_venv/Scripts/python.exe pipeline/build_param_package.py --clients @"$LIST" --out loop/param_pkg/lpl_pkg_$A.tar --name LPL_${A}_cpu --arms C:transition:on --default-est 900 --max-cores 48 --seconds 10000 --client-cap 2400 --wall 03:00:00 > $W/build_$A.log 2>&1
tail -1 $W/build_$A.log | cut -c1-200
sed "s/g8a/$A/g" $W/submit_chain_g8a.sh > $W/submit_chain_$A.sh
bash $W/submit_chain_$A.sh > $W/_chain_$A.log 2>&1
JOB=""
for k in $(seq 1 40); do JOB=$(python pipeline/queue_id.py "LPL_${A}_cpu"); [ -n "$JOB" ] && break; sleep 15; done
[ -n "$JOB" ] || { echo "stage A job not found in the queue"; exit 3; }
echo "stage A job $JOB submitted"
# a queue that cannot be read (gateway down) is NOT "job gone": wait and read it again (queue_id.py exits 2 then); only a readable queue without the job ends the wait
wait_gone() { while true; do o=$(PYTHONIOENCODING=utf-8 python pipeline/queue_id.py "$1"); rc=$?; if [ $rc -eq 2 ]; then echo "Param gateway not reachable: waiting, the job is NOT taken as finished ($(date +%H:%M))"; sleep 120; continue; fi; [ -z "$o" ] && return 0; sleep 60; done; }
wait_gone "LPL_${A}_cpu"
python pipeline/param_cli.py collect "$JOB" > /dev/null
mkdir -p loop/param_pkg/r_$JOB && tar -xf loop/param_pkg/result_$JOB.tar -C loop/param_pkg/r_$JOB
# ---- K=3 selection
IDS=$(python -c "import json,sys;print(','.join(x['id'] for x in json.load(open(sys.argv[1]))))" "$LIST")
python pipeline/e2e_select.py --rows loop/param_pkg/r_$JOB/out_$JOB/rows_*.jsonl --list "$LIST" --ids $IDS --out loop/loop_r1/sel_$TAG --k 3 --rule menu | tail -3
# ---- stage B + delivery
export LPL_STAGE_A_ROWS="$(ls loop/param_pkg/r_$JOB/out_$JOB/rows_*.jsonl | tr '
' ' ')"      # the optimiser rows (every proposal's record) reach the single output file, so its assumptions can be matched to what each proposal holds
bash pipeline/run_stage_b.sh ${TAG}b loop/loop_r1/sel_$TAG "$NODES" "$WALL"
