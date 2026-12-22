"""Second score per class and method: how well 10-year daily paths simulated with ONE marginal method for all classes reproduce each class's real decade.
Run from the project folder:   python -I price_model_lab/class_generator_scores.py     (writes class_generator_scores.csv)
For each method (GARCH-t, GJR-t, EGARCH-t, EGARCH-t corrected, EWMA-t, stationary bootstrap, joint filtered historical simulation) and each class:
  swing_miss      mean simulated yearly swing / real yearly swing - 1
  stats_outside   how many of that class's 8 statistics (swing, 21-day swing, worst day, worst 21 days, worst 252 days, deepest fall, excess kurtosis,
                  clustering of squares) have the real value outside the simulated 2.5%-97.5% range (0 is best; about 0.4 is expected by chance)
500 paths per method, seed as in stage 3 (L-51); same constant-correlation copula for the parametric methods. Methods with no generator built
(Student-t alone, regime, skew-t, HAR) are not scored here."""
import csv
import math
import os
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import daily_data as dd  # noqa: E402
import run_daily_stage2d as G  # noqa: E402
import run_daily_stage3_generators as R  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
N, SEED = 500, 20261118
KINDS = {"garch11_t": "garch", "gjr_garch_t": "gjr", "egarch_t": "egarch", "egarch_t_corrected": "egarch_c", "ewma97_t": "ewma",
         "bootstrap_kde": "bootstrap", "fhs_garch": "fhs"}


def one(args):
    name, kind, X = args
    p = X.shape[1]
    f = G.sim_bootstrap if kind == "bootstrap" else R.build_fhs("garch") if kind == "fhs" else R.build_ccc([kind] * p)
    sm = R.stats_of(f, X, N, SEED)
    return name, sm


def main():
    dates, classes, Rr, rep = dd.class_daily_returns(DATA)
    X = np.log1p(Rr)
    p = len(classes)
    real = G.stats_matrix(X[None])[0]
    jobs = [(n, k, X) for n, k in KINDS.items()]
    with ProcessPoolExecutor(max_workers=max(min(len(jobs), (os.cpu_count() or 2) - 1), 1)) as ex:
        results = list(ex.map(one, jobs))
    rows = []
    for name, sm in results:
        pct = (sm < real[None, :]).mean(axis=0) + 0.5 * (sm == real[None, :]).mean(axis=0)
        out = (pct < 0.025) | (pct > 0.975)
        for j, c in enumerate(classes):
            idx = [j + p * s for s in range(len(G.SNAMES))]
            rows.append({"class": c, "strategy": name, "swing_miss": float(sm[:, j].mean() / real[j] - 1), "stats_outside": int(out[idx].sum()),
                         "stats_total": len(idx)})
        print(name, flush=True)
    with open(HERE / "class_generator_scores.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
