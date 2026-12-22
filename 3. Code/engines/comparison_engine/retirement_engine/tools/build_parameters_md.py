"""Regenerate PARAMETERS.md from config/*.json. Run from the folder root: python -I tools/build_parameters_md.py"""
import json, math, pathlib
R = pathlib.Path(".")
c = json.load(open(R/"config/calibration.json")); f = json.load(open(R/"config/fixed_rates.json")); ya = json.load(open(R/"config/yearly_adjustment.json")); ma = json.load(open(R/"config/monthly_adjustment.json"))
cl = c["classes"]; order = c["classes_order"]
L = ["# PARAMETERS: every number the path generator uses", "",
     "Generated from `config/calibration.json` (sha256 `%s...`), `config/fixed_rates.json` and `retirement/path_generator.py` by the script described in HOW_TO_USE.md section 6. "
     "All values are frozen measurements of one decade (%s to %s, %d days, one fund per class), not forecasts. Daily model fitted on nominal returns; the generator centres them and sets the average from RE-36." % (c["meta"]["sha256"][:12], c["meta"]["window"][0], c["meta"]["window"][1], c["meta"]["days"]), "",
     "## 1. Settings you can change at run time (`settings={...}` or the command-line flags)", "",
     "| Setting | Default | Meaning |", "|---|---|---|",
     "| `copula` | `gaussian` | How the 11 classes' daily shocks are joined. `t` adds joint tail dependence |",
     "| `copula_df` | 8.0 | Degrees of freedom when `copula` is `t` (lower = heavier joint tails) |",
     "| `volatility_scale` | 1.0 | Multiplies every daily shock. 0 reproduces the fixed-rate model exactly (a test) |",
     "| `widen` | 1.2 | Single-stock yearly shock size multiplier (L-33). Sensitivities: 1.0, 1.5 |",
     "| `return_table` | `borrowed_long_run` | Which average table: RE-36 values, or `ten_year_window` (each class's own decade) |",
     "| `inflation_case` | `default` | `default` (= `monthly_forecast`) the monthly US inflation forecast of V2 (RE-141); `path_a` the annual Path A as 12 equal monthly rates; or a constant comparison case in `config/inflation.json` |",
     "| `inflation_seasonality` | True | add the seasonal pattern of the not-adjusted CPI to the monthly forecast (net zero over a year); False = seasonally adjusted |",
     "| `stock_layer` | True | Produce per-stock paths for single-stock holdings (separate output) |",
     "| `shock_cap` | 10.0 | Cap on each daily standardised shock, in standard deviations (RE-131); `None` = no cap |",
     "| `monthly_cap_factor` | 1.5 | Cap on each month's shock: this multiple of the largest real 21-day move of the class (RE-140); `None` = no cap |",
     "| `yearly_cap_sd` | 5.0 | Cap on each 12-month block's summed shock, in yearly standard deviations (RE-131, RE-140); `None` = no cap |",
     "| `variance_ceiling` | True | Cap each class's conditional variance at 1.5 times the largest value fitted on the real decade (RE-134); False = no ceiling |",
     "| `monthly_adjustment` | True | Apply the monthly correlation / swing map (section 6, RE-140); False = the daily model's own monthly behaviour |",
     "| `slow_component` | True | Add the slow persistent components of bonds, TIPS, cash and crypto (section 6); needs `monthly_adjustment` |",
     "| `dependence_weight` | 0.5 | How far the correlation target moves from the daily model's own (0) to the real 21-day correlation (1) |",
     "| `paths`, `seed`, `last_age`, `start_age` | 200, 1, 100, from persona | Number of paths, random seed, last age simulated, optional start-age override (V2 horizon: from the month after the valuation date to December of the year last_age is reached) |", "",
     "Fixed in code: 252 trading days per year = 12 months of 21; market class for Method B `us_total_mid_small`; cash class `cash_and_t_bills`; derived classes `individual_stock` follows `us_large_cap`, `bank_deposit_cd` follows `cash_and_t_bills` (own average, same shocks); `annuity` is not generated (contract terms).", "",
     "## 2. Yearly real average per class (RE-36, borrowed, not confirmed; gold and crypto SYNTHETIC, V4)", "", "| Class | Yearly real average |", "|---|---|"]
_spec = f.get("arithmetic_anchor") or {}
_rr = dict(f["real_return"])
for _c, _sp in _spec.items():
    _rr[_c] = _rr[_sp["equals"]]
for k, v in _rr.items():
    _note = " ARITHMETIC mean, SYNTHETIC, defined as equal to `%s` (RE-146)" % _spec[k]["equals"] if k in _spec else (" compound, SYNTHETIC (RE-145)" if k in f.get("_synthetic", {}) else " compound")
    L.append("| %s | %.2f%%,%s |" % (k, 100 * v, _note))
L += ["", "Excluded wealth class: `%s`. Income yield: %s." % (f["excluded_wealth_class"], json.dumps(f["income_yield"])), "",
      "## 3. Daily model per class (frozen)", "",
      "`alpha` reaction to yesterday's shock; `gamma` extra reaction to a negative shock (GJR leverage, EGARCH asymmetry); `beta` persistence; `nu` Student-t degrees of freedom of the standardised shock; "
      "`long_run variance` is the level volatility returns to (daily variance for GARCH and GJR; log variance for EGARCH); `shift` is the pilot-simulation constant correction of the corrected EGARCH (zero for the others); `yearly sd` = daily sd x sqrt(252).", "",
      "| Class | Fund | Model | alpha | gamma | beta | nu | long-run variance | shift | daily sd | yearly sd |", "|---|---|---|---|---|---|---|---|---|---|---|"]
for k in order:
    v = cl[k]; p = v["params"]; lr = p.get("long_run_daily_variance", p.get("long_run_log_variance"))
    L.append("| %s | %s | %s | %.4f | %s | %.4f | %.2f | %.3e | %.4f | %.3f%% | %.1f%% |" % (k, v["fund"], v["kind"], p["alpha"], ("%.4f" % p["gamma"]) if "gamma" in p else "-", p["beta"], v["nu"], lr, v["shift"], 100 * v["daily_sd"], 100 * v["daily_sd"] * math.sqrt(252)))
L += ["", "## 4. Correlation matrix of the standardised daily shocks (11 x 11)", "", "| |" + "|".join(k for k in order) + "|", "|---|" + "---|" * len(order)]
for k, row in zip(order, c["correlation"]):
    L.append("| %s |" % k + "|".join("%.2f" % x for x in row) + "|")
L += ["", "`config/calibration_corr21.json` is the alternative with the correlation taken from 21-day sums (RE-130).", "",
      "## 5. Single-stock layer (Method B)", "", "`r_stock = r_market + (beta - 1)(r_market - r_cash) + shock`; shock normal, MONTHLY size = the stock's measured yearly size x `widen` / sqrt(12) (V2), seeded per (seed, path, ticker), capped at -99%.", "",
      "Table: %d tickers in `config/calibration.json` -> `single_stock.table` as `ticker: [beta, shock_vol_yearly]`. A ticker outside the table uses the all-stock medians `%s` and the run says so (L-26 open)." % (len(c["single_stock"]["table"]), json.dumps(c["single_stock"]["fallback"])), "",
      "## 6. Yearly targets and variance ceilings (`config/yearly_adjustment.json`, inherited from V1: RE-132, RE-134)", "",
      "Target yearly swing per class (the real nine-window swing replaces the model's own only where it exceeds the daily-implied swing by more than 15%%), sha256 `%s...`, built for calibration `%s...`:" % (ya["meta"]["sha256"][:12], ya["built_for_calibration_sha256"][:12]), "",
      "| Class | Model yearly sd | Real nine-window sd | Real / daily-implied | Target sd | Raised | Variance ceiling (x long-run, RE-134) |", "|---|---|---|---|---|---|---|"] + [
      "| %s | %.1f%% | %.1f%% | %.2f | %.1f%% | %s | %.1f |" % (k, 100 * v["model_yearly_sd"], 100 * v["real_nine_window_sd"], v["real_over_daily_implied"], 100 * v["target_sd"], "yes" if v["raised"] else "", ya["variance_ceiling_ratio"][ya["classes_order"].index(k)]) for k, v in ya["meta"]["per_class"].items()] + [
      "", "The file also holds the daily model's yearly covariance (pilot of %d paths x %d years) and the real 21-day correlation matrix (119 blocks). Target correlation = `dependence_weight` x real 21-day + (1 - weight) x the model's own. Caps (RE-131) and this adjustment are assumptions of the 19 Nov audit, not fits." % (ya["meta"]["pilot"]["paths"], ya["meta"]["pilot"]["years"]), "",
      "## 7. Monthly adjustment and slow components (`config/monthly_adjustment.json`, V2, RE-140)", "",
      "Per class: the daily model's monthly swing, the real 21-day swing, the monthly swing aimed at (the real one only where it exceeds the model's by more than 15%%), the share of the monthly variance that is slow, its memory, "
      "the predicted yearly swing and V1's yearly target, and the monthly cap (1.5 x the largest real 21-day move). sha256 `%s...`." % ma["meta"]["sha256"][:12], "",
      "| Class | Model monthly sd | Real 21-day sd | Target monthly sd | Slow share of variance | Memory (rho) | Predicted yearly sd | Yearly target | Monthly cap (log) |", "|---|---|---|---|---|---|---|---|---|"] + [
      "| %s | %.2f%% | %.2f%% | %.2f%% | %.0f%% | %s | %.1f%% | %.1f%% | %.3f |" % (k, 100 * v["model_monthly_sd"], 100 * v["real_21day_sd"], 100 * v["target_monthly_sd"], 100 * v["slow_share_of_monthly_variance"],
                                                                                  ("%.2f" % v["rho"]) if v["rho"] else "-", 100 * v["yearly_sd_predicted"], 100 * v["yearly_target_sd"], 1.5 * ma["real_max_abs_21day"][ma["classes_order"].index(k)])
      for k, v in ma["meta"]["per_class"].items()] + [
      "", "Slow components for %s; their innovations are correlated like the daily shocks of those classes. The monthly correlation target is `dependence_weight` x the real 21-day correlation + (1 - weight) x the model's own." % ", ".join(ma["slow"]["classes"]), "",
      "## 8. Where each number comes from", "",
      "- Daily model parameters, correlation, single-stock table: `price_model_lab` fits on `inputs/ASSET_DATA_V2` (not shipped), frozen by `tools/build_calibration.py`.",
      "- Yearly targets, variance ceilings and the 21-day correlation: `config/yearly_adjustment.json`, inherited from V1 (built by V1's `tools/build_yearly_adjustment.py`); monthly targets and slow components: `tools/build_monthly_adjustment.py` from the same data.",
      "- Averages: RE-36 (`config/fixed_rates.json`). Inflation: `config/inflation.json` -> `inputs/INFLATION_PATH_2026-11-16/inflation_path_A_2027_2100.csv`.",
      "- Full list of parameters the lab needed and fitted per method: `price_model_lab/PARAMETERS_REQUIRED.md`, `price_model_lab/PARAMETERS_FITTED.md`; per-class methods: `docs/ASSET_CLASS_METHODS_AND_PARAMETERS.md`."]
(R/"PARAMETERS.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("ok")
