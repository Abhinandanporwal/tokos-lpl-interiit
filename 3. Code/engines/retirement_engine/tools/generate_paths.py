"""Portfolio and last age in, MONTHLY paths out. Run from the folder root:
    python -I tools/generate_paths.py test_cases/case_1_single_retiree --paths 200 --seed 1 [--last-age 100] [--start-age N] [--copula t] [--widen 1.2] [--out folder]

Reads <case>/ci.json (the portfolio) and <case>/persona.json (the valuation date and birth date give the horizon: month 1 is the month after the valuation date, the last month is December of
the year the primary person reaches last_age; --start-age gives 12 x (last_age - start_age + 1) months instead).
Writes into --out (default generated_paths/<case>):
   scenario_set_monthly.json   class_return[path][month][class], inflation[path][month], first_month, notes... (the format of generate_monthly)
   scenario_set_monthly.npz    the same numbers as arrays: class_return (paths x months x classes), inflation (paths x months), classes, month_labels
   holding_paths.json          monthly paths of single-stock holdings (separate output; empty when the portfolio holds none)"""
import argparse
import json
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import path_generator as G  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--paths", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--last-age", type=int, default=100)
    ap.add_argument("--start-age", type=int, default=None)
    ap.add_argument("--copula", choices=["gaussian", "t"], default="gaussian")
    ap.add_argument("--widen", type=float, default=1.2)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    d = pathlib.Path(a.case)
    d = d if d.is_absolute() else ROOT / d
    ci = json.loads((d / "ci.json").read_text(encoding="utf-8"))
    persona = json.loads((d / "persona.json").read_text(encoding="utf-8"))
    t0 = time.time()
    out = G.generate_for_portfolio(ci, persona, a.last_age, a.start_age, a.paths, a.seed, {"copula": a.copula, "widen": a.widen})
    scen = out["scenario_set"]
    dest = pathlib.Path(a.out) if a.out else ROOT / "generated_paths" / d.name
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "scenario_set_monthly.json").write_text(json.dumps(scen), encoding="utf-8")
    (dest / "holding_paths.json").write_text(json.dumps(out["holding_paths"]), encoding="utf-8")
    arrays, classes = G.to_arrays(scen)
    labels = G.month_labels(scen["first_month"], scen["months"]) if scen["first_month"] else []
    np.savez_compressed(dest / "scenario_set_monthly.npz", class_return=arrays["class_return"], inflation=arrays["inflation"], classes=np.array(classes), month_labels=np.array(labels))
    print("generated %d paths x %d months (%s to %s, last age %d) in %.1f s -> %s" % (scen["paths"], scen["months"], labels[0] if labels else "?", labels[-1] if labels else "?", a.last_age,
                                                                                   time.time() - t0, dest))
    for n in out["notes"]:
        print("note:", n)


if __name__ == "__main__":
    main()
