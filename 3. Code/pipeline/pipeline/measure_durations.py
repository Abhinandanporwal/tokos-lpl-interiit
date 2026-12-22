"""Collect the measured task durations of finished Param jobs into one json {task id: seconds}, for build_cmp*_package.py --durations (24 Nov 2026).
python pipeline/measure_durations.py OUT_DIR [OUT_DIR...] > durations.json     (the out_<jobid> folders of collected jobs; a later folder wins, the larger of the CPU and wall seconds is kept)"""
import glob
import json
import sys
from pathlib import Path

d = {}
for folder in sys.argv[1:]:
    for f in glob.glob(str(Path(folder) / "*.json")):
        try:
            r = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - result folders also hold engine outputs
            continue
        if isinstance(r, dict) and "id" in r and "seconds" in r:
            d[r["id"]] = max(float(r["seconds"]), float(r.get("cpu_s") or 0.0))
print(json.dumps(d, indent=0, sort_keys=True))
