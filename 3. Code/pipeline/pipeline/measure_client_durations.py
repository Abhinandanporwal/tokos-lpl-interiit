"""Measured seconds per optimiser entry from collected stage-A rows (for build_param_package.py --durations), 25 Nov 2026.
python pipeline/measure_client_durations.py OUT_DIR [OUT_DIR...] > client_durations.json    ({entry id: max(stages.total_s, cpu_s)}; a later folder wins)"""
import glob
import json
import sys
from pathlib import Path

d = {}
for folder in sys.argv[1:]:
    for f in glob.glob(str(Path(folder) / "rows_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") == "client":
                d[r["client"]] = max(float((r.get("stages") or {}).get("total_s") or 0.0), float(r.get("cpu_s") or 0.0))
print(json.dumps(d, indent=0, sort_keys=True))
