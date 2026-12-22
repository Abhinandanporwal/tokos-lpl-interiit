#!/bin/bash
cd "<project folder>/INTEGRATED_ENGINE_2026-11-17"
submit() {
  name=$1
  for i in $(seq 1 15); do
    q=$(python pipeline/param_cli.py queue 2>/dev/null)
    if echo "$q" | grep -q "\"$name\""; then echo "$name already queued"; return; fi
    out=$(python pipeline/param_cli.py sbatch param/$name.sbatch 2>&1)
    echo "$out" | tail -3 | tr -d '\n'; echo
    if echo "$out" | grep -q job_id; then return; fi
    sleep 150
  done
}
for spec in "g8a:LPL_g8a_cpu"; do
  pkg=${spec%%:*}; name=${spec##*:}
  echo "== $pkg $(date)"
  python pipeline/param_cli.py upload loop/param_pkg/lpl_pkg_$pkg.tar | tail -2
  python pipeline/param_cli.py bootstrap stage | tail -2 | tr -d '\n' | cut -c1-120; echo; sleep 45
  submit $name
done
echo "== chain_g8a done $(date)"
sleep 20; echo "JOBID $(python pipeline/param_cli.py queue 2>/dev/null | tr -d '\n ' | grep -o '"id":"[0-9]*","name":"LPL_g8a_cpu"')"
