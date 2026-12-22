"""Compare one client's current portfolio with its proposals, end to end, and write the report.

python tools/run_client.py --persona P.json --ci CI.json [--pi OPT_PI.json [--plan PLAN.json]] [--advisor-pi ADV.json | --advisor-weights W.json | --advisor-model]
                           [--mode dominance|persona|fixed|goals] [--backtest-weight 0.4] [--paths 100] [--last-age 95] [--workers N] [--out results/<id>]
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
    a.add_argument("--advisor-pi")
    a.add_argument("--advisor-weights")
    a.add_argument("--advisor-model", action="store_true")
    a.add_argument("--mode", default="dominance", choices=["dominance", "persona", "fixed", "goals"])
    a.add_argument("--backtest-weight", type=float, default=0.40)
    a.add_argument("--paths", type=int, default=500)
    a.add_argument("--last-age", type=int, default=95)
    a.add_argument("--workers", type=int)
    a.add_argument("--chunk-paths", type=int, default=20)
    a.add_argument("--seed", type=int, default=20261120)                 #: the seed of the simulated paths (it was only reachable through the settings dict); the default is the engine default
    a.add_argument("--out")
    x = a.parse_args(argv)
    persona, ci = load(x.persona), load(x.ci)
    props = []
    if x.advisor_pi:
        props.append({"label": "Advisor PI", "kind": "advisor", "record": load(x.advisor_pi)})
    elif x.advisor_weights:
        props.append({"label": "Advisor PI", "kind": "advisor", "weights": load(x.advisor_weights)})
    elif x.advisor_model:
        props.append({"label": "Advisor PI", "kind": "advisor", "advisor_model": True})
    if x.pi:
        props.append({"label": "Optimiser PI", "kind": "optimiser", "record": load(x.pi), "plan": load(x.plan) if x.plan else None})
    for k, f in enumerate(x.extra_pi, start=2):
        props.append({"label": "Optimiser PI %d" % k, "kind": "optimiser", "record": load(f), "plan": None})
    out = compare_client(persona, ci, props, {"mode": x.mode, "backtest_weight": x.backtest_weight, "paths": x.paths, "last_age": x.last_age,
                                              "workers": x.workers, "chunk_paths": x.chunk_paths, "seed": x.seed})
    od = Path(x.out) if x.out else ROOT / "results" / str(out["client"]["persona_id"])
    od.mkdir(parents=True, exist_ok=True)
    (od / "comparison.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    (od / "comparison.html").write_text(render(out), encoding="utf-8")
    print(out["narrative"]["headline"], "|", out["decision"]["confidence"]["grade"], "|", od)


if __name__ == "__main__":
    main()
