"""Daily stage 1: walk-forward comparison of one-class strategies on DAILY nominal returns. Run from the project folder:
    python -I price_model_lab/run_daily_stage1.py     (writes RESULTS_DAILY_STAGE1.md and daily_stage1_scores.csv)
Settings are lab assumptions L-34 to L-37 (price_model_lab/ASSUMPTIONS.md). The long-run shares and bonds test exists only
monthly: see monthly/RESULTS_STAGE1.md."""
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

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT, HAC = 1260, 126, 21       # 5 years warm-up, refit twice a year, Newey-West lags of about one month
NAMES = list(S.STRATEGIES)


def one_class(args):
    cls, x = args
    lx = np.log1p(x)
    wf = S.walk_forward(lx, NAMES, T0, REFIT)
    best, rows = S.summarize(wf, hac_lags=HAC, tail_gate=False)
    return cls, best, rows


def render(results, dates, rep):
    m = results[0][2][0]["months"]
    L = ["# Daily stage 1 results: one-class strategies, walk-forward on daily returns", "",
         f"{len(dates)} daily returns ({dates[0]} to {dates[-1]}), nominal, representative fund per class, aligned on common dates (L-34). "
         f"First {T0} days are warm-up, {m} days scored, refit every {REFIT} days. Each strategy predicts the next day's log return with the same "
         "location (L-5). Score = mean log predictive density. `t vs best` uses a Newey-West standard error with 21 lags, because daily score gaps and "
         "tail misses cluster (L-35). **Retained** = t <= 2 against the best (the best is always retained). **Tail calibrated** = the share of days outside "
         "the predicted 5%-95% band (10% expected) is not rejected at 1%, tested the same way; it is a separate flag (L-38). "
         "One bad price print was removed before scoring (L-36).", ""]
    csv_rows = []
    for cls, best, rows in results:
        L += [f"## {cls}", f"best = **{best}**", "",
              "| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |", "|---|---|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
            L.append(f"| {r['strategy']} | {r['mean_logscore']:.4f} | {r['gap_to_best']:.4f} | {r['t_vs_best']:.2f} | "
                     f"{r['tail_events']} ({r['tail_expected']:.0f}) | {r['tail_p']:.3f} | {'yes' if r['retained'] else 'no'} | {'yes' if r['tail_ok'] else 'no'} |")
            csv_rows.append({"class": cls, **r})
        L.append("")
    L += ["## Bad print removed", "", *([f"- {d}: {c} moved {a:+.1%} then {b:+.1%} the next day; date dropped for all classes" for d, c, a, b in rep["dropped_bad_prints"]] or ["- none"]), ""]
    (HERE / "RESULTS_DAILY_STAGE1.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    with open(HERE / "daily_stage1_scores.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(csv_rows[0]))
        w.writeheader()
        w.writerows(csv_rows)


def main(render_only=False):
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    if render_only:  # rebuild the tables from the saved scores without refitting (rule change only)
        rows_by = {}
        for r in csv.DictReader(open(HERE / "daily_stage1_scores.csv", encoding="utf-8")):
            q = {k: (float(v) if k not in ("class", "strategy", "retained", "tail_ok") else v) for k, v in r.items() if k != "tail_ok"}
            q["tail_events"], q["months"], q["refit_failures"] = int(float(q["tail_events"])), int(float(q["months"])), int(float(q["refit_failures"]))
            q["tail_ok"] = q["tail_p"] >= 0.01
            q["retained"] = q["t_vs_best"] <= 2.0
            rows_by.setdefault(r["class"], []).append(q)
        results = [(c, max(rs, key=lambda q: q["mean_logscore"])["strategy"], rs) for c, rs in rows_by.items()]
        return render(results, dates, rep)
    jobs = [(c, R[:, j]) for j, c in enumerate(classes)]
    with ProcessPoolExecutor(max_workers=min(len(jobs), max((os.cpu_count() or 2) - 1, 1))) as ex:
        results = []
        for cls, best, rows in ex.map(one_class, jobs):
            print(cls, "best", best, [r["strategy"] for r in rows if r["retained"]], flush=True)
            results.append((cls, best, rows))
    render(results, dates, rep)


if __name__ == "__main__":
    main(render_only="--render-only" in sys.argv)
