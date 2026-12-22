"""Stage 1: walk-forward comparison of one-class strategies. Run from the project folder:
    python -I price_model_lab/run_stage1.py            (needs inputs/ASSET_DATA_V2; writes price_model_lab/RESULTS_STAGE1.md)
Settings below are lab assumptions L-6 and L-7 (price_model_lab/ASSUMPTIONS.md)."""
import csv
import math
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from retirement import price_data as pdm  # noqa: E402
import strategies as S  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
SHILLER = DATA / "other_tables/01_Equities_and_indices/index_series/shiller_long_run/shiller_ie_data__Data.csv"
T0_SHORT, REFIT_SHORT = 60, 3      # ten-year data: first 60 months are warm-up, refit every 3 months
T0_LONG, REFIT_LONG = 360, 12      # 1871 to 2023: first 30 years are warm-up, refit every 12 months
NAMES = list(S.STRATEGIES)


def shiller_real_returns():
    """Monthly real total return of US shares (col 'Real Total Return Price') and US bonds ('Real Total Bond Returns')."""
    rows = list(csv.reader(open(SHILLER, encoding="utf-8", errors="replace")))[8:]
    out = {"us_shares_1871_2023": [], "us_bonds_1871_2023": []}
    for key, col in (("us_shares_1871_2023", 9), ("us_bonds_1871_2023", 18)):
        lv = [float(r[col]) for r in rows if len(r) > col and r[col] not in ("", "NA")]
        out[key] = [lv[i] / lv[i - 1] - 1 for i in range(1, len(lv))]
    return out


def main():
    res, _, _ = pdm.class_real_returns(DATA)
    series = {c: ([res[c][m] for m in sorted(res[c])], T0_SHORT, REFIT_SHORT, "2016-12 to 2026-10, representative fund")
              for c in res}
    for k, v in shiller_real_returns().items():
        series[k] = (v, T0_LONG, REFIT_LONG, "Shiller monthly, 1871 to 2023")
    L = ["# Stage 1 results: one-class strategies, walk-forward", "",
         "Each strategy predicts the next month's real log return from the months before it, all with the same location "
         "(lab L-5). Score = average log predictive density (higher is better). `t vs best` = paired t-statistic of the "
         "score gap to the best strategy; **retained** = t <= 2 and tail coverage not rejected at 1% (lab L-8). "
         "Tail events = months outside the predicted 5% to 95% band (10% expected). Thin data: 117 months per class, "
         f"{117 - T0_SHORT} scored. Not a forecast.", ""]
    csv_rows = []
    for c, (x, t0, refit, note) in series.items():
        lx = np.log1p(np.array(x))
        wf = S.walk_forward(lx, NAMES, t0, refit)
        best, rows = S.summarize(wf)
        L += [f"## {c}", f"{note}; {len(lx)} months, {rows[0]['months']} scored, best = **{best}**", "",
              "| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |",
              "|---|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
            L.append(f"| {r['strategy']} | {r['mean_logscore']:.3f} | {r['gap_to_best']:.3f} | {r['t_vs_best']:.2f} | "
                     f"{r['tail_events']} ({r['tail_expected']:.1f}) | {r['tail_p']:.3f} | {'yes' if r['retained'] else 'no'} |")
            csv_rows.append({"class": c, **r})
        L.append("")
        print(c, "best", best, [r["strategy"] for r in rows if r["retained"]], flush=True)
    (HERE / "RESULTS_STAGE1.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    with open(HERE / "stage1_scores.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(csv_rows[0]))
        w.writeheader()
        w.writerows(csv_rows)


if __name__ == "__main__":
    main()
