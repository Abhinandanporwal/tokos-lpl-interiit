"""ROUND TRIP, step 2: back-test  over the records of step 1. usage: python roundtrip_step2_backtest.py <pkg backtest_engine_V14/backtest_engine> <rt dir>"""
import json
import os
import sys
from pathlib import Path

BT, RT = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(BT))
from btengine.api import Backtester  # noqa: E402

bt = Backtester()
out = {}
for f in sorted(RT.glob("*.json")):
    d = json.load(open(f))
    r = bt.run(d["record"], persona=d["persona"])
    fl = [x for x in (r.get("flags") or []) if "synthetic" in x and ("annuity" in x or "income" in x)]
    out[f.stem] = {"status": r.get("status"), "reason": (r.get("error") or {}).get("message"), "needs": (r.get("needs_input") or [])[:2], "series_flag": (fl[0][:110] if fl else None), "engine_version": r.get("engine_version")}
print(json.dumps(out, indent=1))
