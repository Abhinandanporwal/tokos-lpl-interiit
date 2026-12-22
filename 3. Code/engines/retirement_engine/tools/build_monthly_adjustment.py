"""Build config/monthly_adjustment.json: the frozen targets of the  monthly adjustment (retirement/path_generator.py). Run from the folder root:
    python -I tools/build_monthly_adjustment.py [--data path/to/ASSET_DATA_V2] [--out config/monthly_adjustment.json]
Needs the real daily data (default inputs/ASSET_DATA_V2, not shipped), price_model_lab/ and config/yearly_adjustment.json ('s file: variance ceilings, yearly swing targets, real 21-day
correlation). The generator itself reads only the file this writes. Assumption RE-139.

Measured here
  sim_cov_monthly   covariance of the daily model's monthly shocks (daily cap and variance ceiling, before any adjustment), pilot of 2,000 paths x 10 years
  target_sd_monthly the monthly swing to reach: the model's own, except where the real 21-day swing (119 non-overlapping blocks) exceeds it by more than 15% (cash 2.2x, crypto 1.17x on
                    this decade): there the real one
  slow              for the classes  raised on the yearly scale (bonds, TIPS, cash, crypto): an AR(1) component, memory rho (0.96 for cash, the measured lag-1 autocorrelation of its 21-day
                    returns; 0.95 for the others, my choice: about a 13-month half-life), variance v chosen so that the YEARLY swing equals 's target:
                    yearly variance = vr 12 (monthly variance - v) + v g(rho), vr = the daily model's yearly over 12 x monthly variance (pilot), g(rho) = 12 + 2 sum_k (12 - k) rho^k;
                    v is held between 0 and 90% of the monthly variance
  target_sd_fast    what is left for the fast part: sqrt(monthly variance - v)
  real_max_abs_21day the largest absolute real 21-day log return of each class; the generator caps each month's shock at 1.5 times it (settings.monthly_cap_factor)"""
import argparse
import hashlib
import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "price_model_lab"))
from retirement import path_generator as G  # noqa: E402

PILOT_PATHS, PILOT_YEARS, PILOT_SEED = 2000, 10, 20261120
RATIO_THRESHOLD, RHO_DEFAULT, RHO_CASH, V_MAX = 1.15, 0.95, 0.96, 0.90


def g_of_rho(rho):
    return 12.0 + 2.0 * sum((12 - k) * rho ** k for k in range(1, 12))


def main():
    import daily_data as dd
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    ap.add_argument("--out", default="config/monthly_adjustment.json")
    a = ap.parse_args()
    cal = G.load_calibration()
    yadj, why = G._adjustment(cal)
    if yadj is None:
        raise SystemExit("config/yearly_adjustment.json is needed and must match the calibration: " + why)
    order, K = cal["classes_order"], len(cal["classes_order"])
    dates, classes, Rr, rep = dd.class_daily_returns(pathlib.Path(a.data))
    X = np.log1p(Rr)[:, [classes.index(c) for c in order]]
    nb = len(X) // 21
    B21 = X[: nb * 21].reshape(nb, 21, K).sum(axis=1)
    real_sd21 = B21.std(axis=0, ddof=1)
    real_max = np.abs(B21 - B21.mean(axis=0)).max(axis=0)
    fs, _ = G.fast_shocks(PILOT_YEARS * 12, PILOT_PATHS, PILOT_SEED)                     # months x paths x classes
    flat = fs.reshape(-1, K)
    C = np.cov(flat, rowvar=False)
    model_sd_m = np.sqrt(np.diag(C))
    yearly = fs.reshape(PILOT_YEARS, 12, PILOT_PATHS, K).sum(axis=1).reshape(-1, K)
    vr = yearly.var(axis=0, ddof=1) / (12.0 * flat.var(axis=0, ddof=1))
    ratio = real_sd21 / model_sd_m
    target_m = np.where(ratio > RATIO_THRESHOLD, real_sd21, model_sd_m)
    tsd_y = np.array(yadj["target_sd"])
    raised = [bool(yadj["meta"]["per_class"][c]["raised"]) for c in order]
    v = np.zeros(K)
    rho = np.zeros(K)
    for j, c in enumerate(order):
        if not raised[j]:
            continue
        rho[j] = RHO_CASH if c == "cash_and_t_bills" else RHO_DEFAULT
        num = tsd_y[j] ** 2 - 12.0 * vr[j] * target_m[j] ** 2
        den = g_of_rho(rho[j]) - 12.0 * vr[j]
        v[j] = min(max(num / den, 0.0), V_MAX * target_m[j] ** 2) if den > 0 else 0.0
    fast_sd = np.sqrt(target_m ** 2 - v)
    achieved_y = np.sqrt(vr * 12.0 * (target_m ** 2 - v) + np.array([v[j] * g_of_rho(rho[j]) if rho[j] else 0.0 for j in range(K)]))
    sl = [j for j in range(K) if raised[j]]
    body = {"classes_order": order, "built_for_calibration_sha256": cal["meta"]["sha256"], "sim_cov_monthly": C.tolist(), "target_sd_monthly": target_m.tolist(), "target_sd_fast": fast_sd.tolist(), "real_max_abs_21day": real_max.tolist(),
            "real_corr_21": yadj["real_corr_21"], "slow": {"classes": [order[j] for j in sl], "rho": [float(rho[j]) for j in sl], "stationary_sd": [float(math.sqrt(v[j])) for j in sl],
                                                            "innov_sd": [float(math.sqrt(v[j] * (1 - rho[j] ** 2))) for j in sl]}}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    doc = {"_note": "Frozen by tools/build_monthly_adjustment.py (assumption RE-139). Measurements of one decade, not forecasts.", **body,
           "meta": {"sha256": digest, "pilot": {"paths": PILOT_PATHS, "years": PILOT_YEARS, "seed": PILOT_SEED}, "window": [dates[0], dates[-1]], "ratio_threshold": RATIO_THRESHOLD,
                    "per_class": {c: {"model_monthly_sd": round(float(model_sd_m[j]), 5), "real_21day_sd": round(float(real_sd21[j]), 5), "real_over_model": round(float(ratio[j]), 2),
                                      "target_monthly_sd": round(float(target_m[j]), 5), "slow_share_of_monthly_variance": round(float(v[j] / target_m[j] ** 2), 3), "rho": float(rho[j]),
                                      "yearly_variance_ratio_vr": round(float(vr[j]), 3), "yearly_target_sd": round(float(tsd_y[j]), 4), "yearly_sd_predicted": round(float(achieved_y[j]), 4)}
                                  for j, c in enumerate(order)}}}
    (ROOT / a.out).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    for c, d in doc["meta"]["per_class"].items():
        print("%-22s monthly sd model %.2f%% real %.2f%% (x%.2f) -> %.2f%% | slow share %.0f%% rho %.2f | yearly target %.1f%% predicted %.1f%%" % (
            c, 100 * d["model_monthly_sd"], 100 * d["real_21day_sd"], d["real_over_model"], 100 * d["target_monthly_sd"], 100 * d["slow_share_of_monthly_variance"], d["rho"],
            100 * d["yearly_target_sd"], 100 * d["yearly_sd_predicted"]))
    print("wrote", a.out, "sha256", digest[:12])


if __name__ == "__main__":
    main()
