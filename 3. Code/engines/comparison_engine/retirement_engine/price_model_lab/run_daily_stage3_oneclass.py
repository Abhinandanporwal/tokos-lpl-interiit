"""Stage 3, one-class strategies on DAILY nominal returns: the new candidates (strategies_ext.py) against the best earlier ones.
Run from the project folder:   python -I price_model_lab/run_daily_stage3_oneclass.py
Writes RESULTS_DAILY_STAGE3_ONECLASS.md, daily_stage3_scores.csv and daily_stage3_scores.npz (per-day scores, for later comparisons).
Same settings as the daily stage 1 run (L-34 to L-38): 1,260-day warm-up, refit every 126 days, same location for all (L-5),
Newey-West standard errors with 21 lags (L-35); retained = t <= 2 against the best, tail calibration a separate flag (L-38)."""
import csv
import os
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import daily_data as dd  # noqa: E402
import strategies as S  # noqa: E402
import strategies_ext as X  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT, HAC = 1260, 126, 21
OLD = ["student_t", "garch11_t", "regime2_vol", "bootstrap_kde"]
NAMES = OLD + X.EXT_NAMES


def one_class(args):
    cls, x = args
    wf = S.walk_forward(np.log1p(x), NAMES, T0, REFIT)
    best, rows = S.summarize(wf, hac_lags=HAC, tail_gate=False)
    return cls, best, rows, {n: (np.array(wf[n]["ls"]), np.array(wf[n]["pit"])) for n in NAMES}


def main():
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    jobs = [(c, R[:, j]) for j, c in enumerate(classes)]
    out = []
    with ProcessPoolExecutor(max_workers=min(len(jobs), max((os.cpu_count() or 2) - 1, 1))) as ex:
        for cls, best, rows, arr in ex.map(one_class, jobs):
            print(cls, "best", best, [r["strategy"] for r in rows if r["retained"]], flush=True)
            out.append((cls, best, rows, arr))
    m = out[0][2][0]["months"]
    L = ["# Stage 3 results (daily): new one-class strategies against the earlier best", "",
         f"{len(dates)} daily returns ({dates[0]} to {dates[-1]}), nominal, one fund per class, {m} days scored after a {T0}-day warm-up, refit every {REFIT} days. "
         "Same location for every strategy (L-5); Newey-West errors with 21 lags (L-35). **Retained** = t <= 2 against the best (the best is always retained); "
         "**tail calibrated** = share of days outside the predicted 5%-95% band (10% expected) not rejected at 1%. New strategies are described in `strategies_ext.py`: "
         "gjr_garch_t, egarch_t (leverage), garch_skewt (skew), fhs_garch (filtered historical simulation), har_t (HAR-style variance), ewma94_t and ewma97_t.", ""]
    rows_csv, store = [], {}
    for cls, best, rows, arr in out:
        L += [f"## {cls}", f"best = **{best}**", "", "| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |", "|---|---|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
            L.append(f"| {r['strategy']} | {r['mean_logscore']:.4f} | {r['gap_to_best']:.4f} | {r['t_vs_best']:.2f} | {r['tail_events']} ({r['tail_expected']:.0f}) | "
                     f"{r['tail_p']:.3f} | {'yes' if r['retained'] else 'no'} | {'yes' if r['tail_ok'] else 'no'} |")
            rows_csv.append({"class": cls, **r})
        L.append("")
        for n, (ls, pit) in arr.items():
            store[f"{cls}|{n}|ls"], store[f"{cls}|{n}|pit"] = ls, pit
    (HERE / "RESULTS_DAILY_STAGE3_ONECLASS.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    with open(HERE / "daily_stage3_scores.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows_csv[0]))
        w.writeheader()
        w.writerows(rows_csv)
    np.savez_compressed(HERE / "daily_stage3_scores.npz", **store)


if __name__ == "__main__":
    main()
