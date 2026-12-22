"""Run A10 for a list of clients: per-client menu, candidates, transition-engine pricing, PI records `OUT/<id>/inplan_pi_<k>.json` + `inplan_notes.json`.
python pipeline/inplan/inplan_all.py --clients-json LIST.json --out DIR"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import inplan_runner as R  # noqa: E402
from client_menu import client_menu  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clients-json", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--menu", default=str(HERE / "assumed_menu.json"))
    a = ap.parse_args()
    base = json.loads(Path(a.menu).read_text(encoding="utf-8-sig"))
    summ = {}
    for c in json.loads(Path(a.clients_json).read_text(encoding="utf-8")):
        t = time.time()
        d = Path(a.out) / c["id"]
        d.mkdir(parents=True, exist_ok=True)
        for stale in d.glob("inplan_pi_*.json"):
            stale.unlink()
        ci = json.loads(Path(c["ci_path"]).read_text(encoding="utf-8-sig"))
        persona = json.loads(Path(c["persona_path"]).read_text(encoding="utf-8-sig"))
        try:
            menu = client_menu(ci, base)
            gen = R.generate(ci, persona, menu)
        except Exception as e:  # noqa: BLE001
            summ[c["id"]] = {"error": repr(e)[:200]}
            continue
        emitted, rejected = [], []
        for g in gen:
            try:
                pi, cost = R.price_and_record(ci, persona, g)
            except (RuntimeError, ValueError) as e:
                rejected.append({"label": g["label"], "reason": str(e)[:200]})
                continue
            pi["in_plan_cost"], pi["assumed"], pi["notes"] = cost, g["assumed"], g["notes"]
            (d / f"inplan_pi_{len(emitted)}.json").write_text(json.dumps(pi), encoding="utf-8")
            emitted.append(g["label"])
        (d / "inplan_notes.json").write_text(json.dumps({"generated": len(gen), "emitted": emitted, "rejected": rejected}), encoding="utf-8")
        summ[c["id"]] = {"generated": len(gen), "emitted": len(emitted), "rejected": [r["reason"][:80] for r in rejected], "seconds": round(time.time() - t, 1)}
    (Path(a.out) / "summary.json").write_text(json.dumps(summ, indent=1), encoding="utf-8")
    print(json.dumps({k: (v.get("emitted"), v.get("generated")) for k, v in summ.items()}))


if __name__ == "__main__":
    main()
