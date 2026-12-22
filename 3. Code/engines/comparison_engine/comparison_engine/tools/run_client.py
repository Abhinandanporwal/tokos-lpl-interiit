"""Compare one client's current portfolio with its proposals, end to end, and write the report.

python tools/run_client.py --persona P.json --ci CI.json [--pi OPT_PI.json [--plan PLAN.json]] [--advisor-pi ADV.json | --advisor-weights W.json | --advisor-model]
                           [--paths 100] [--last-age 95] [--workers N] [--out results/<id>]   (dominance is the only decision mode; the old --mode and weights were removed)
Writes <out>/comparison.json and <out>/comparison.html.
--advisor-pi: the advisor's PI as a CI-schema record; --advisor-weights: {ticker: weight} priced by the transition engine;
--advisor-model: the illustrative risk-based model (a labelled stand-in when no advisor proposal exists).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cmpengine import compare_client  # noqa: E402
from cmpengine.report_html import render  # noqa: E402


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--persona", required=True)
    a.add_argument("--ci", required=True)
    a.add_argument("--pi")
    a.add_argument("--plan")
    a.add_argument("--extra-pi", action="append", default=[], help="loop round 1: more optimiser proposals (CI-schema records), repeatable; labelled Optimiser PI 2, 3, ...")
    a.add_argument("--advisor-pi", action="append", default=[], help="an advisor's proposal as a CI-schema record (account by account); repeatable, none or many; labelled Advisor PI 1, 2, ...")
    a.add_argument("--advisor-weights")
    a.add_argument("--advisor-model", action="store_true")
    a.add_argument("--paths", type=int, default=500)
    a.add_argument("--interim-check", action="store_true", help="V28: when a proposal surrenders an indexed contract inside its crediting term (no insurer quote in the CI), re-run at the low and the high end of the surrender value and say whether the decision changes")
    a.add_argument("--last-age", default="auto", help="'auto' (V19 default) = the later of 100 and the client's mortality horizon; or a number")
    a.add_argument("--workers", type=int)
    a.add_argument("--chunk-paths", type=int, default=20)
    a.add_argument("--seed", type=int, default=20261120)                 #: the seed of the simulated paths (it was only reachable through the settings dict); the default is the engine default
    a.add_argument("--income-floor", action="store_true", help="V24: also build the INCOME FLOOR candidates of the client (cmpengine/income_floor.py: part of the portfolio moved into an income annuity that covers the spending the other lifetime income does not; a single client gets a life-only contract, a couple a joint-and-survivor one; each level and CPI-linked) and let the unchanged decider weigh them like any proposal")
    a.add_argument("--fee-for-unstated", default="0.01", help="V33: yearly advisory fee on accounts whose record states none, charged in the back-test AND the projection (default 0.01); 'none' switches it off in both (V32 behaviour of the projection)")
    a.add_argument("--projection-fee-for-unstated", default="same", help="V33 measurement switch: the fee the PROJECTION charges on accounts with no stated fee, apart from the back-test ('same' = --fee-for-unstated; 'none' reproduces V32, which charged the back-test only)")
    a.add_argument("--out")
    x = a.parse_args(argv)
    persona, ci = load(x.persona), load(x.ci)
    props = []
    if x.advisor_pi:
        for k, f in enumerate(x.advisor_pi, start=1):
            props.append({"label": "Advisor PI %d" % k, "kind": "advisor", "record": load(f)})
    elif x.advisor_weights:
        props.append({"label": "Advisor PI", "kind": "advisor", "weights": load(x.advisor_weights)})
    elif x.advisor_model:
        props.append({"label": "Advisor PI", "kind": "advisor", "advisor_model": True})
    if x.pi:
        props.append({"label": "Optimiser PI", "kind": "optimiser", "record": load(x.pi), "plan": load(x.plan) if x.plan else None})
    for k, f in enumerate(x.extra_pi, start=2):
        props.append({"label": "Optimiser PI %d" % k, "kind": "optimiser", "record": load(f), "plan": None})
    floor_report = None
    if x.income_floor:                                                     #: the income floor candidates (built before the comparison, priced by the transition engine)
        from cmpengine import income_floor
        option = "joint_and_survivor" if (persona.get("household") or {}).get("spouse") else "life_only"
        floor_report = {"option": option, "candidates": [], "not_built": []}
        for cola in ("none", "cpi_linked"):
            r = income_floor.build(persona, ci, option, cola)
            tag = "%s, %s" % (option.replace("_", " "), "CPI-linked" if cola == "cpi_linked" else "level")
            if r.get("ok"):
                props.append({"label": "Income floor (%s)" % tag, "kind": "optimiser", "record": r["record"], "plan": None, "notes": list(r.get("notes") or []) + [r["text"]]})
                floor_report["candidates"].append({k: v for k, v in r.items() if k != "record"})
            else:
                floor_report["not_built"].append({"option": option, "cola": cola, "reason": r.get("reason")})
    out = compare_client(persona, ci, props, {"paths": x.paths, "last_age": x.last_age if x.last_age == "auto" else float(x.last_age),
                                              "workers": x.workers, "chunk_paths": x.chunk_paths, "seed": x.seed, "interim_check": bool(x.interim_check),
                                              "fee_for_unstated": (None if str(x.fee_for_unstated).lower() == "none" else float(x.fee_for_unstated)),
                                              **({} if x.projection_fee_for_unstated == "same" else {"projection_fee_for_unstated": (None if str(x.projection_fee_for_unstated).lower() == "none" else float(x.projection_fee_for_unstated))})})
    od = Path(x.out) if x.out else ROOT / "results" / str(out["client"]["persona_id"])
    od.mkdir(parents=True, exist_ok=True)
    if floor_report is not None:
        (od / "income_floor.json").write_text(json.dumps(floor_report, indent=1, default=str), encoding="utf-8")
    (od / "comparison.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    (od / "comparison.html").write_text(render(out), encoding="utf-8")
    print(out["narrative"]["headline"], "|", out["decision"]["confidence"]["grade"], "|", od)


if __name__ == "__main__":
    main()
