"""Pull the wealth-by-age fan out of a finished run, for charting.

    .venv-api/Scripts/python.exe tools/fan_data.py RUN_ID [OUT.json]

WHY THIS EXISTS
`projection.json` answers "will the money last" but not "how much, when": it
carries `money_left_curve` (a probability by age, not money) and three wealth
percentiles at the END only. The shape over time is computed -- the comparison
engine's retirement block publishes `rt.fan` = {ages, p10, p50, p90, alive} --
and our adapter keeps none of it.

So this reads the engine's own result.json and writes the series out. It is a
tool, not a lane: nothing in the app depends on it. If the fan turns out to be
worth showing to an advisor, it belongs in an artifact instead, and this file
is the proof it can be had without re-running anything.

The output is deliberately a plain file of numbers. The chart reads it; no
figure is ever written into the chart's own source.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from app import config                                      # noqa: E402


def fan_of(run_dir: Path) -> dict:
    src = run_dir / "comparison" / "result.json"
    if not src.exists():
        raise SystemExit(
            f"{run_dir.name}: no comparison/result.json -- the decision stage "
            f"has not produced a result for this run")
    raw = json.loads(src.read_text(encoding="utf-8"))

    out = {
        "run": run_dir.name,
        "paths": (raw.get("settings") or {}).get("paths"),
        "last_age": (raw.get("settings") or {}).get("last_age"),
        "engine": raw.get("engine_version") or "",
        "series": [],
    }
    for c in raw.get("candidates") or []:
        f = (c.get("rt") or {}).get("fan") or {}
        if not f.get("ages"):
            # A candidate the retirement block refused has no fan. Said, not
            # dropped silently: a missing line on a chart reads as an oversight.
            out.setdefault("missing", []).append(
                {"label": c.get("label"), "status": (c.get("rt") or {}).get("status")})
            continue
        out["series"].append({
            "label": c.get("label"),
            "kind": c.get("kind"),
            "ages": f["ages"],
            "p10": [round(v) for v in f["p10"]],
            "p50": [round(v) for v in f["p50"]],
            "p90": [round(v) for v in f["p90"]],
            # Survival probability at each age. Not money, and never plotted on
            # the money axis -- it is here so a reader can be told how much of
            # the household is still expected to be alive that far out.
            "alive": f.get("alive") or [],
        })
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    run_id = argv[1]
    out_path = Path(argv[2]) if len(argv) > 2 else (
        HERE.parent / "transition-engine-web" / "public" / "fan" / "fan_data.json")

    data = fan_of(Path(config.JOBS_DIR) / run_id)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data), encoding="utf-8")

    print(f"run      {data['run']}  ({data['paths']} paths, to age {data['last_age']})")
    for s in data["series"]:
        print(f"  {s['label'][:30]:30} ages {s['ages'][0]}-{s['ages'][-1]}  "
              f"median ${s['p50'][0]:,} -> ${s['p50'][-1]:,}")
    for m in data.get("missing", []):
        print(f"  {str(m['label'])[:30]:30} NO FAN (retirement status: {m['status']})")
    print(f"\nwrote {out_path}  ({out_path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
