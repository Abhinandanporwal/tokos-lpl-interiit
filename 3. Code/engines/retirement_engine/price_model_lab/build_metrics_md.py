"""Builds METRICS_AND_SCORES.md from the saved results (no numbers are typed by hand except the one-line reasons). Run from the project folder:
    python -I price_model_lab/build_metrics_md.py"""
import csv
import pathlib

HERE = pathlib.Path(__file__).resolve().parent

ORDER = ["us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "balanced_target_date", "bonds_nominal", "tips",
         "cash_and_t_bills", "real_estate_listed", "gold_and_commodities", "crypto"]
NAMES = {"egarch_t": "EGARCH-t", "gjr_garch_t": "GJR-GARCH-t", "garch11_t": "GARCH(1,1)-t", "garch_skewt": "GARCH skew-t", "fhs_garch": "Filtered hist. simulation",
         "har_t": "HAR-style variance, t", "ewma94_t": "EWMA 0.94, t", "ewma97_t": "EWMA 0.97, t", "regime2_vol": "Two-state regime", "bootstrap_kde": "Bootstrap (kernel density)",
         "student_t": "Student-t (constant swing)", "egarch_t_corrected": "EGARCH-t corrected"}
WHY = {  # class: (best predictor and why, generator pick and why); every number below is in the tables of this file
    "us_large_cap": ("EGARCH-t: a big down day raises tomorrow's swing (leverage); GJR-t and filtered historical simulation are statistically tied.",
                     "GJR-t: swing within 6% of real, 1 of 8 statistics off; EGARCH-t overstates the swing by 44%."),
    "us_growth_nasdaq": ("EGARCH-t; filtered historical simulation tied, GJR-t just misses (t = 2.6).",
                         "GJR-t: swing -5%, 0 of 8 off; EGARCH-t +26%."),
    "us_total_mid_small": ("EGARCH-t; GJR-t and filtered historical simulation tied.", "GJR-t: swing -6%, 0 of 8 off; EGARCH-t +38%."),
    "international_equity": ("EGARCH-t; GJR-t tied.", "GJR-t: swing -3%, 0 of 8 off; EGARCH-t +16%."),
    "balanced_target_date": ("EGARCH-t; filtered historical simulation tied; the fund's own series beats any 60/40 composite.",
                             "GJR-t: swing -8%, 0 of 8 off (corrected EGARCH-t over-corrects to -39%)."),
    "bonds_nominal": ("EWMA 0.97-t: bond volatility is persistent and moves slowly, so a simple memory beats a fitted GARCH (t = 3.7 behind).",
                      "Corrected EGARCH-t (swing +0%, 3 of 8 off, retained one-step) or GARCH-t (swing -2%, 2 of 8 off, not retained one-step): near equal; EWMA is not a generator (swing -26%)."),
    "tips": ("EWMA 0.97-t; seven methods tied with it.", "GJR-t: swing -2%, 0 of 8 off and retained one-step; EWMA drifts to -25%."),
    "cash_and_t_bills": ("Bootstrap: cash return is a slow accrual with a monthly payment jump that no formula fits; 7.6 or more standard errors ahead of every other method.",
                         "Bootstrap (1 of 8 off); every parametric generator leaves 3 to 5 of 8 statistics off."),
    "real_estate_listed": ("EGARCH-t; GJR-t, GARCH-t, EWMA, skew-t and filtered historical simulation tied.", "GJR-t: swing -3%, 2 of 8 off (the bootstrap is 0 of 8 but resamples the real days)."),
    "gold_and_commodities": ("EGARCH-t, which is also tail-calibrated (as are EWMA 0.97 and filtered historical simulation, the only ones that are); eight others tied.", "GJR-t: swing -3%, 0 of 8 off."),
    "crypto": ("GARCH skew-t; seven others within noise (t <= 1.8).", "GARCH-t: swing -4%, 0 of 8 off; simplest of the tied methods."),
}


def f(x, n=4):
    return f"{float(x):.{n}f}"


def md_tables(path):
    """{heading: [table lines]} from a results file."""
    out, cur = {}, None
    for line in path.read_text(encoding="utf-8").split("\n"):
        if line.startswith("#"):
            cur = line.lstrip("# ").strip()
            out[cur] = []
        elif line.startswith("|") and cur is not None:
            out[cur].append(line)
    return {k: v for k, v in out.items() if v}


def main():
    one = list(csv.DictReader(open(HERE / "daily_stage3_scores.csv", encoding="utf-8")))
    gen = {(r["class"], r["strategy"]): r for r in csv.DictReader(open(HERE / "class_generator_scores.csv", encoding="utf-8"))}
    L = ["# Metrics, and the scores of every method by asset class (18 Nov 2026)", "",
         "Everything below is generated from the saved results (`daily_stage3_scores.csv`, `class_generator_scores.csv` and the `RESULTS_DAILY_STAGE3_*.md` files) by `build_metrics_md.py`. "
         "Data: `ASSET_DATA_V2`, daily, one fund per class, nominal returns on common dates, 2016-11 to 2026-10. Nothing here is a forecast and none of it changes the RE-36 averages.", "",
         "## 1. The metrics", "",
         "Each method is judged on two jobs. **Predicting**: how well does it describe the next day's return? **Generating**: do 10-year paths simulated with it look like the real decade?", "",
         "### Score 1: next-day predictive score (all methods)",
         "- **Walk-forward.** Fit on all earlier days (1,260-day warm-up of about 5 years, refit every 126 days), predict the next day, repeat for 1,244 scored days.",
         "- **Log score** = average of log(probability density the method gave to the return that happened). Higher is better.",
         "- **Same location for every method** (the running mean), so the comparison is about swing size, fat tails and clustering, not about guessing the decade's average (L-5).",
         "- **Gap** = best score minus this score. **t vs best** = gap divided by its Newey-West standard error (21 lags, because daily gaps cluster, L-35).",
         "- **Retained** = t <= 2 (the best is always retained). **Tail calibrated** = the share of days outside the method's own predicted 5%-95% band (10% expected) is not rejected at 1%; a flag, not a filter (L-38).", "",
         "### Score 2: generator fit (the 7 methods that have a generator)",
         "Simulate 500 ten-year daily histories of all 11 classes with that method for every class (same constant-correlation copula for the parametric methods), then compare with the real decade, class by class:",
         "- **Swing miss** = simulated yearly swing / real yearly swing - 1 (0% is best).",
         "- **Stats off (of 8)** = how many of the class's 8 statistics (yearly swing, 21-day swing, worst day, worst 21 days, worst 252 days, deepest fall, tail thickness, clustering of squared returns) have the real value outside the simulated 2.5%-97.5% range (0 is best; about 0.4 is expected by chance).",
         "- Methods with no generator built (Student-t alone, regime, skew-t, HAR) show `n/a`. The bootstrap resamples the real days, so its fit is close to automatic (L-28).", "",
         "### Whole-generator checks (the team's list, `PRICE_MODEL_SPEC.md` section 8)",
         "Check 1: largest class miss in yearly swing <= 10%. Check 2: at most 15% of the 89 statistics outside the simulated range. Check 3: the generator can produce the real worst day. Check 5: medians stable to 0.1 of their spread when paths double. "
         "Results for 11 whole generators are in `RESULTS_DAILY_STAGE3_GENERATORS.md`; passing all of 1, 2 and 5: GARCH-t, GJR-t, and the GJR/EGARCH mix. The pass marks 10%, 15% and 0.1 are my choices (15% and 0.1 you confirmed, L-30 and L-31).", "",
         "## 2. Summary: best method per class", "",
         "| Class | Best predictor (Score 1) | Recommended generator (Score 2) |", "|---|---|---|"]
    best = {}
    for r in one:
        if r["gap_to_best"] in ("0.0", "0.0000") or float(r["gap_to_best"]) == 0.0:
            best[r["class"]] = r["strategy"]
    for c in ORDER:
        L.append(f"| `{c}` | {WHY[c][0]} | {WHY[c][1]} |")
    L += ["| `individual_stock` | Method B, Student-t shock, GARCH market variance, EWMA company shock (section 4) | same recipe at run time; \"stock = class return\" scores far worse |",
          "| `bank_deposit_cd` | random walk on the rate (all models tied, 148 changes) | random walk on the rate |",
          "| `annuity` | not a market class | contract terms |", "", "## 3. Every method, class by class", ""]
    for c in ORDER:
        rs = sorted([r for r in one if r["class"] == c], key=lambda r: -float(r["mean_logscore"]))
        L += [f"### {c}", "", f"Why: {WHY[c][0]} Generator: {WHY[c][1]}", "",
              "| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |", "|---|---|---|---|---|---|---|---|"]
        for r in rs:
            g = gen.get((c, r["strategy"]))
            gs = (f"{float(g['swing_miss']):+.0%}", f"{g['stats_outside']}") if g else ("n/a", "n/a")
            L.append(f"| {NAMES.get(r['strategy'], r['strategy'])} | {f(r['mean_logscore'])} | {f(r['gap_to_best'])} | {float(r['t_vs_best']):.2f} | "
                     f"{'yes' if float(r['t_vs_best']) <= 2.0 else 'no'} | {'yes' if r['tail_ok'] == 'True' else 'no'} | {gs[0]} | {gs[1]} |")
        g = gen.get((c, "egarch_t_corrected"))
        if g:
            L.append(f"| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | {float(g['swing_miss']):+.0%} | {g['stats_outside']} |")
        L.append("")
    sections = [("## 4. Single stock (Score 1 only; the stock recipe is not part of the generator checks)", HERE / "RESULTS_DAILY_STAGE3_STOCKS.md", None),
                ("## 5. Dependence between classes (Score 1: multivariate log score)", HERE / "RESULTS_DAILY_STAGE3_COV.md", None),
                ("## 6. Rates and deposits (Score 1: log score of the next change; each model keeps its own mean)", HERE / "RESULTS_DAILY_STAGE3_RATES.md", None),
                ("## 7. Balanced fund and cash accrual (Score 1)", HERE / "RESULTS_DAILY_STAGE3_MISC.md", None)]
    for title, path, _ in sections:
        L += [title, ""]
        for h, t in md_tables(path).items():
            L += [f"### {h}", ""] + t + [""]
    L += ["## 8. What these metrics do not show",
          "- Nothing scores forecasts of the average or direction of returns; the averages are RE-36. Nothing scores portfolio or retirement outcomes.",
          "- One fund per class, one decade, a survivor stock list; Score 2 is in-sample (the generators are fitted on the days they are compared with).",
          "- A method can win Score 1 and fail Score 2 (EGARCH-t, EWMA-t), which is why the generator column is separate.",
          "- **Read the gap, not only the flag.** Where daily score differences are very spread out, a large gap can still give t <= 2 (the bootstrap on gold: gap 0.29, flagged retained). Treat such rows as weaker than the flag suggests (the same effect as L-18).",
          "- Near-ties are common: with t <= 2 the data cannot separate the retained methods, and borderline generator counts move by one or two between identical reruns (L-51).", ""]
    (HERE / "METRICS_AND_SCORES.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote METRICS_AND_SCORES.md")


if __name__ == "__main__":
    main()
