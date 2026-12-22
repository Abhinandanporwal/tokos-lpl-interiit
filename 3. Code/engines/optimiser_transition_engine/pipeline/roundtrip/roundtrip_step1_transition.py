"""ROUND TRIP, step 1 (runs in the transition engine's own folder): post-transition records of the new annuity targets, written to <out>/<name>.json with the persona and the stated income.
usage: python roundtrip_step1_transition.py <pkg transition folder (engines/transition)> <out dir>   (env LPL_ANNUITY_SYNTH_PKG and _DATA_ROOT set)
Variants: life, joint, deferred, cpi, qlac, fia, rila (a purchase of 80,000 from the taxable account, or from the IRA for the QLAC)."""
import json
import os
import sys
from pathlib import Path

T, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
KEEP = {k: os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
os.environ["LPL_TESTS_KEEP_PACKAGE"] = "1"
sys.path.insert(0, str(T / "src"))
sys.path.insert(0, str(T / "tests"))
import test_new_annuities as N  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402

N.setup_env(True)
V = {
    "life": (dict(kind="income", option="life_only"), False),
    "joint": (dict(kind="income", option="joint_and_survivor", survivor_pct=1.0), True),
    "deferred": (dict(kind="income", option="life_only", defer_years=10), False),
    "cpi": (dict(kind="income", option="life_only", cola="cpi_linked"), False),
    "qlac": (dict(kind="income", option="life_only", defer_years=15, qlac=True, src="A2"), False),
    "fia": (dict(kind="indexed", strategy="FIA_CAP_1Y"), False),
    "rila": (dict(kind="indexed", strategy="RILA_BUFFER10_1Y"), False),
}
res = {}
for name, (mv, spouse) in V.items():
    mv = dict(mv)
    src = mv.pop("src", "A1")
    p, ci = N.case(spouse=spouse)
    prep = prepare(ci, p, [N.buy(mv.pop("kind"), 80000.0, src, **mv)], tables=N.TABLES)
    if prep.error:
        res[name] = {"error": str(prep.error)}
        continue
    r = cost(prep, N.PI, bands=False, record=True)
    rec = r["post_transition_record"]
    p["household"].setdefault("spouse", None)                       # the test helper drops the key for a single persona; the legal persona has it as null
    new = [a for a in rec["accounts"] if any(h["product_type"] in ("income_annuity", "indexed_annuity") for h in a["holdings"])]
    an = new[0]["account_facts"]["annuity"]
    json.dump({"record": rec, "persona": p, "stated_income": an["annual_income_amount"], "annuity_type": an["annuity_type"], "income_start_age": an["income_start_age"],
               "cola": (an.get("income_cola") or {}).get("kind"), "status": r["status"], "schema_version": rec["schema_version"]}, open(OUT / (name + ".json"), "w"), indent=1)
    res[name] = {"status": r["status"], "schema_version": rec["schema_version"], "stated_income": an["annual_income_amount"], "type": an["annuity_type"]}
print(json.dumps(res, indent=1))
