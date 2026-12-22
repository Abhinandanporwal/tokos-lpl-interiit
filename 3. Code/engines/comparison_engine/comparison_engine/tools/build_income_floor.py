""" (30 Nov 2026): build the INCOME FLOOR candidates of one client and write them as CI-schema records for `tools/run_client.py --extra-pi`.
usage: python tools/build_income_floor.py --persona P.json --ci CI.json --out DIR [--options life_only,joint_and_survivor] [--cola none,cpi_linked]
One record per (option, cola) that applies; prints why the others do not (no gap, no spouse, nothing may be annuitised). Needs the synthetic package (LPL_ANNUITY_SYNTH_PKG, LPL_ANNUITY_SYNTH_DATA_ROOT).
The premium is sized from the client's own data (see cmpengine/income_floor.py); nothing is typed. The decision rules are not touched: the floor competes like any other candidate."""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cmpengine import income_floor  # noqa: E402


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--persona", required=True)
    a.add_argument("--ci", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--options", default="life_only,joint_and_survivor")
    a.add_argument("--cola", default="none,cpi_linked")
    x = a.parse_args()
    persona, ci = json.load(open(x.persona, encoding="utf-8")), json.load(open(x.ci, encoding="utf-8"))
    os.makedirs(x.out, exist_ok=True)
    wrote = []
    for opt in x.options.split(","):
        for cola in x.cola.split(","):
            r = income_floor.build(persona, ci, opt, cola)
            if not r.get("ok"):
                print("no floor for %s / %s: %s" % (opt, cola, r.get("reason")))
                continue
            name = "income_floor_%s_%s.json" % (opt, cola)
            json.dump(r["record"], open(os.path.join(x.out, name), "w", encoding="utf-8"), indent=1)
            json.dump({k: v for k, v in r.items() if k != "record"}, open(os.path.join(x.out, name.replace(".json", "_sizing.json")), "w", encoding="utf-8"), indent=1, default=str)
            print("wrote", name, "-", r["text"])
            wrote.append(name)
    print("floors written:", len(wrote))


if __name__ == "__main__":
    main()
