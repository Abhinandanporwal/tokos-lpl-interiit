"""ROUND TRIP, step 3: retirement  over the records of step 1: the projection must pay the STATED income, not the  estimate. usage: python roundtrip_step3_retirement.py <pkg retirement_engine_V19> <rt dir>"""
import json
import sys
from pathlib import Path

R, RT = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(R))
sys.path.insert(0, str(R / "tests"))
import retirement  # noqa: E402
from test_engine import flat_market  # noqa: E402

out = {}
for f in sorted(RT.glob("*.json")):
    d = json.load(open(f))
    res = retirement.project(d["persona"], d["record"], {"tax_part": "none", "last_age": 90}, flat_market())
    if res.get("status") != "ok":
        out[f.stem] = {"status": res.get("status"), "problems": str(res.get("problems"))[:200]}
        continue
    inc = [row.get("annuity_income", 0.0) for row in res["path"][:60]]
    first = next((x for x in inc if x > 0), 0.0)
    flags = res["run_record"]["flags"]
    out[f.stem] = {"status": "ok", "stated": d["stated_income"], "first_year_income_paid": round(first, 2), "ratio": (round(first / d["stated_income"], 4) if d["stated_income"] else None),
                   "estimate_flag": any("V15 R3" in x for x in flags), "stated_type": d["annuity_type"], "start_age": d["income_start_age"]}
print(json.dumps(out, indent=1))
