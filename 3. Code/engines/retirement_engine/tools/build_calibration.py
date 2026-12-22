"""Freeze the fitted parameters of the path generator into config/calibration.json (the generator reads only this file at run time, never the asset data).
Run from the project folder:   python -I tools/build_calibration.py
Needs inputs/ASSET_DATA_V2 and price_model_lab/ (fits are done there); the engine and its tests do not need either.

Per class (one fund each, daily nominal log returns 2016-11 to 2026-10, price_model_lab L-34): the volatility model and its fitted parameters, with
the model chosen per class from the lab's narrowing (RETAINED_METHODS.md; L-53, a suggestion the user accepted for this build):
  GJR-GARCH-t: US large, growth, total; international; balanced; listed real estate; gold; TIPS      corrected EGARCH-t: nominal bonds      GARCH-t: cash, crypto
Also: the correlation matrix of the models' standardised shocks (one matrix for all classes), and the per-stock beta and company-shock size (Method B).
No average returns are stored: the averages are RE-36 in config/fixed_rates.json. All values are measurements of one decade, not forecasts."""
import argparse
import csv
import hashlib
import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "price_model_lab"))
sys.path.insert(0, str(ROOT))
import daily_data as dd  # noqa: E402
import run_daily_stage3_generators as R  # noqa: E402
from retirement import price_data as pdm  # noqa: E402

KINDS = {"us_large_cap": "gjr", "us_growth_nasdaq": "gjr", "us_total_mid_small": "gjr", "international_equity": "gjr", "balanced_target_date": "gjr",
         "bonds_nominal": "egarch_c", "tips": "gjr", "cash_and_t_bills": "garch", "real_estate_listed": "gjr", "gold_and_commodities": "gjr", "crypto": "garch"}
PNAMES = {"garch": ["alpha", "beta", "long_run_daily_variance"], "gjr": ["alpha", "gamma", "beta", "long_run_daily_variance"],
          "egarch_c": ["alpha", "gamma", "beta", "long_run_log_variance"]}
PILOT_SEED, PILOT_PATHS = 20261118 + 99, 600


def correct_egarch(m, x, days):
    """EGARCH's average variance runs above its target when shocks are fat-tailed; shift the constant until a pilot simulation's variance matches the sample's."""
    rng = np.random.default_rng(PILOT_SEED)
    m["shift"] = 0.0
    nu = m["nu"]
    for _ in range(3):
        z = rng.standard_t(nu, size=(PILOT_PATHS, days)) * math.sqrt((nu - 2) / nu)
        v_sim = float(np.mean(R.run_marginal(m, 0.0, z) ** 2))
        m["shift"] += (1 - m["p"][2]) * math.log(float(np.var(x)) / v_sim)
    return m["shift"]


def horizon_correlation(Z, block):
    """Correlation of the standardised shocks summed over non-overlapping blocks of `block` days (the copula then links daily shocks at that correlation, which
    makes block and yearly sums of different classes as related as the real data's blocks were). Repaired to be positive definite if needed."""
    nb = len(Z) // block
    C = np.corrcoef(Z[: nb * block].reshape(nb, block, -1).sum(axis=1), rowvar=False)
    w, V = np.linalg.eigh(C)
    if w.min() < 1e-6:
        C = (V * np.maximum(w, 1e-6)) @ V.T
        d = np.sqrt(np.diag(C))
        C = C / np.outer(d, d)
    return C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--correlation-scale", type=int, default=1, help="1 = daily correlation of the standardised shocks (default); 21 = correlation of 21-day sums")
    ap.add_argument("--out", default="config/calibration.json")
    args = ap.parse_args()
    dates, classes, Rr, rep = dd.class_daily_returns(ROOT / "inputs" / "ASSET_DATA_V2")
    X = np.log1p(Rr)
    mu = X.mean(0)
    ms = [R.fit_marginal(KINDS[c], X[:, j], mu[j]) for j, c in enumerate(classes)]
    out_classes = {}
    for j, c in enumerate(classes):
        m = ms[j]
        shift = correct_egarch(m, X[:, j], len(X)) if m["kind"] == "egarch_c" else 0.0
        out_classes[c] = {"kind": m["kind"], "nu": float(m["nu"]), "params": dict(zip(PNAMES[m["kind"]], [float(v) for v in m["p"]])), "shift": float(shift),
                          "fund": pdm.REPRESENTATIVES[c], "daily_sd": float(X[:, j].std(ddof=1)), "days": int(len(X))}
    Z = np.column_stack([m["z"] for m in ms])
    corr = np.corrcoef(Z, rowvar=False) if args.correlation_scale == 1 else horizon_correlation(Z, args.correlation_scale)
    stock, betas, shocks = {}, [], []
    for r in csv.DictReader(open(ROOT / "price_model_lab" / "daily_stock_calibration_lab.csv", encoding="utf-8")):
        if r["flag"] == "ok":
            stock[r["ticker"]] = [round(float(r["beta"]), 4), round(float(r["shock_vol_yearly"]), 4)]
            betas.append(float(r["beta"]))
            shocks.append(float(r["shock_vol_yearly"]))
    body = {"classes_order": classes, "classes": out_classes, "correlation": np.round(corr, 6).tolist(),
            "single_stock": {"model": "method_b", "formula": "r_stock = r_market + (beta - 1) * (r_market - r_cash) + shock",
                             "table": stock, "fallback": {"beta": round(float(np.median(betas)), 4), "shock_vol_yearly": round(float(np.median(shocks)), 4),
                                                          "note": "all-stock medians for a ticker outside the table (open decision L-26)"}}}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    cal = {"_note": "Frozen by tools/build_calibration.py from the daily lab fits. Measurements of one decade, not forecasts. No averages here (RE-36 is config/fixed_rates.json).",
           "meta": {"built_from": "inputs/ASSET_DATA_V2 via price_model_lab", "window": [dates[0], dates[-1]], "days": len(X), "sha256": digest,
                    "correlation_scale_days": args.correlation_scale,
                    "decisions": ["averages: compound yearly real average = RE-36 (RE-59 reading)", "inflation: separate fixed path (RE-100)",
                                  "cash: GARCH-t in the joint draw; deposits follow cash; individual_stock follows us_large_cap unless the per-stock layer is used (RE-64)"]},
           **body}
    (ROOT / args.out).write_text(json.dumps(cal, indent=1), encoding="utf-8")
    print("wrote", args.out, digest[:12], "stocks", len(stock), "correlation scale", args.correlation_scale, "days")


if __name__ == "__main__":
    main()
