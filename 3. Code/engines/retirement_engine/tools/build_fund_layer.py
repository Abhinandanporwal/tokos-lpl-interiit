"""Build config/fund_layer.json: each product's beta to each simulated class and its own (residual) risk, so the projection
no longer gives every fund of a class the same return (RE-36 resolved,, 30 Nov 2026).

Model (the same Method B the engine already used for single stocks, now for every product):
    r_fund,m = r_class,m + (beta - 1) * (r_class,m - r_cash,m) + resid_vol / sqrt(12) * z_m        (monthly, real)
so a fund's expected excess return over cash is beta x its class's (RE-36) excess return, and its own risk that the class
does not explain (a sector, a single country, a manager) is drawn on every path. Alpha is 0: one decade of a fund's own
history is far too short to estimate an expected outperformance (the standard error of a 10-year mean is about 5% a year).

How each number is measured, for EVERY product in the asset data (nothing is chosen per product):
  - monthly real total returns from inputs (prices + distributions, CPI-deflated; retirement/price_data.py rules);
  - OLS of (fund - cash) on (class representative - cash) over the months both exist; the class representative is the fund the
    class paths were calibrated on (price_data.REPRESENTATIVES), the cash representative the cash class's fund;
  - beta is Blume-adjusted: 2/3 x measured + 1/3 x 1 (Blume 1971; the adjustment used by Bloomberg and Value Line), because
    measured betas regress toward 1 in later periods;
  - resid_vol = standard deviation of the regression residuals (ddof 2) x sqrt(12);
  - min_months (36): below it the beta is blended toward 1 in proportion n / 36 (credibility); min_months_any (12): below it the
    product gets no row and uses the class fallback (beta 1, the median resid_vol of the products whose best-fitting class is that
    class). The residual risk is used as measured from 12 months on: second moments are estimated far more precisely than means.
Run:  python -I tools/build_fund_layer.py --asset-data <path to ASSET_DATA_V2>
"""
import argparse
import csv
import hashlib
import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import price_data as pdm  # noqa: E402

CASH_CLASS = "cash_and_t_bills"


def fit(y, x):
    """OLS y = a + b x; returns (b, residual sd ddof 2, r2, n)."""
    n = len(y)
    X = np.column_stack([np.ones(n), x])
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ coef
    sd = float(np.sqrt((res ** 2).sum() / max(n - 2, 1)))
    tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - float((res ** 2).sum()) / tot if tot > 0 else 0.0
    return float(coef[1]), sd, r2, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset-data", required=True)
    ap.add_argument("--settings", default=str(ROOT / "config" / "fund_layer_settings.json"))
    ap.add_argument("--out", default=str(ROOT / "config" / "fund_layer.json"))
    a = ap.parse_args()
    root = pathlib.Path(a.asset_data)
    st = json.loads(pathlib.Path(a.settings).read_text(encoding="utf-8"))
    min_m, blume = int(st["min_months"]["value"]), float(st["blume_weight_on_measured"]["value"])
    min_any = int(st["min_months_any"]["value"])
    with open(root / "PRODUCT_CATALOGUE.csv", encoding="utf-8", newline="") as fh:
        tickers = sorted(r["product_id"] for r in csv.DictReader(fh) if r["excluded_product"] != "yes" and int(r["price_rows"] or 0) > 0)
    cpi = pdm.load_cpi(root)
    real, skipped = {}, []
    _pick = pdm._pick_price
    pdm._pick_price = lambda c: _pick(c) if c else (None, None)      # a product whose price rows hold no usable close: empty series, skipped below
    prods = {}
    try:
        prods = pdm.load_products(root, tickers)                 # one pass over each domain folder
    except Exception as e:                                         # should not happen after the filter; say so and stop
        raise SystemExit("cannot read the products: %s" % e)
    for t, p in prods.items():
        if not p["prices"]:
            skipped.append(t + ": no price series")
            continue
        real[t] = pdm.to_real(pdm.monthly_total_returns(p["prices"], p["payments"]), cpi)
    reps = dict(pdm.REPRESENTATIVES)
    cash = real[reps[CASH_CLASS]]
    table, best = {}, {}
    for t, rt in real.items():
        row = {}
        for cls, rep in reps.items():
            if cls == CASH_CLASS or rep not in real:
                continue
            months = sorted(set(rt) & set(real[rep]) & set(cash))
            if len(months) < min_any:
                continue
            y = np.array([rt[m] - cash[m] for m in months])
            x = np.array([real[rep][m] - cash[m] for m in months])
            if x.std() == 0:
                continue
            b, sd, r2, n = fit(y, x)
            w = min(1.0, n / min_m)                                 # credibility of a short history: the beta moves toward 1 below min_months
            row[cls] = [round(w * (blume * b + (1 - blume) * 1.0) + (1 - w) * 1.0, 4), round(sd * math.sqrt(12), 4), round(r2, 3), n]
        if row:
            table[t] = row
            best[t] = max(row, key=lambda c: row[c][2])
    fallback = {}
    for cls in reps:
        if cls == CASH_CLASS:
            continue
        vols = [table[t][cls][1] for t in table if best[t] == cls and t != reps[cls]]
        fallback[cls] = {"beta": 1.0, "resid_vol": round(float(np.median(vols)), 4) if vols else 0.0, "from_products": len(vols)}
    body = {"model": "r_fund = r_class + (beta - 1) * (r_class - r_cash) + resid_vol / sqrt(12) * z (monthly, real); alpha 0",
            "columns": ["beta_blume_adjusted", "resid_vol_yearly", "r2", "months"], "representatives": reps, "cash_class": CASH_CLASS,
            "settings": st, "table": table, "fallback": fallback}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    out = {"_note": "Built by tools/build_fund_layer.py from the asset data; measurements of one decade, not forecasts (RE-36 resolved V16).",
           "meta": {"asset_data": root.name, "products": len(table), "skipped_products": skipped, "sha256": digest}, **body}
    pathlib.Path(a.out).write_text(json.dumps(out, indent=0), encoding="utf-8")
    print("wrote", a.out, "products", len(table), "sha", digest[:12])
    for cls, f in fallback.items():
        print("  fallback", cls, f)


if __name__ == "__main__":
    main()
