"""Writes the FINAL monthly inflation path the generator reads, from the fitted model's forecast file (RE-141).

  python -I tools/export_monthly_inflation_path.py

Reads  config/inflation_monthly_forecast.csv (+ _meta.json)   the fitted model's forecast (made by build_monthly_inflation_forecast.py)
Writes config/inflation_monthly_path.csv (+ _meta.json)       December 2026 to December 2100, monthly rates and price level: THE FILE THE GENERATOR USES
       config/inflation_yearly_path.csv                       the same path by projection year, with Path A next to it (the layout of INFLATION_PATH_2026-11-16)
Rebuild whenever the forecast file changes; the generator checks the file's hash.
"""
import hashlib
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import path_generator as G, price_models  # noqa: E402

FIRST, YEARS = (2026, 12), 74                               # month 1 = December 2026 (the month after the valuation date); 74 projection years + December 2100
N = 12 * YEARS + 1


def main():
    table, meta = G._load_forecast()
    labels = G.month_labels(FIRST, N)
    lv, rows = 1.0, ["month_number,calendar_month,sa_forecast_annualised_log_pct,seasonal_factor_annualised_log_pct,monthly_inflation_rate,monthly_rate_no_seasonality,price_level_start_of_month,price_level_end_of_month,cumulative_inflation_pct"]
    r_on = []
    for i, k in enumerate(labels):
        sa, se = table[k]
        on, off = math.exp((sa + se) / 1200.0) - 1.0, math.exp(sa / 1200.0) - 1.0
        end = lv * (1.0 + on)
        rows.append("%d,%s,%.6f,%.6f,%.9f,%.9f,%.8f,%.8f,%.6f" % (i + 1, k, sa, se, on, off, lv, end, 100 * (end - 1)))
        r_on.append(on)
        lv = end
    out = ROOT / "config" / "inflation_monthly_path.csv"
    text = "\n".join(rows) + "\n"
    out.write_bytes(text.encode("utf-8"))
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()

    pa = price_models.inflation_series("default", YEARS)[0]
    yr, lv = ["projection_year,approx_calendar_year,annual_inflation_rate_pct,annual_inflation_rate,price_level_start_of_year,price_level_end_of_year,cumulative_inflation_pct,path_A_annual_inflation_rate_pct,forecast_minus_path_A_pct_points"], 1.0
    for y in range(1, YEARS + 1):
        r = 1.0
        for v in r_on[12 * (y - 1):12 * y]:
            r *= 1.0 + v
        r -= 1.0
        end = lv * (1.0 + r)
        yr.append("%d,%d,%.6f,%.8f,%.8f,%.8f,%.4f,%.6f,%.6f" % (y, 2026 + y, 100 * r, r, lv, end, 100 * (end - 1), 100 * pa[y - 1], 100 * r - 100 * pa[y - 1]))
        lv = end
    (ROOT / "config" / "inflation_yearly_path.csv").write_bytes(("\n".join(yr) + "\n").encode("utf-8"))

    pm = {"built_by": "tools/export_monthly_inflation_path.py", "csv": "config/inflation_monthly_path.csv", "csv_sha256_after_crlf_to_lf": sha,
          "first_month": labels[0], "last_month": labels[-1], "months": N, "source_forecast_csv_sha256_after_crlf_to_lf": meta["csv_sha256_after_crlf_to_lf"],
          "estimation_start": meta["estimation_start"], "last_observation": meta["last_observation"], "long_run_pct_yearly_cpi_w": meta["long_run_pct_yearly_cpi_w"],
          "seasonal_from_year": meta["seasonal_from_year"], "monthly_rate_definition": "exp((sa_forecast + seasonal_factor) / 1200) - 1; the no_seasonality column leaves the factor out"}
    (ROOT / "config" / "inflation_monthly_path_meta.json").write_text(json.dumps(pm, indent=1) + "\n", encoding="utf-8")
    print("wrote %d months (%s to %s), sha256 %s..., year-1 rate %.3f%%, final price level %.4f" % (N, labels[0], labels[-1], sha[:12], 100 * float(yr[1].split(",")[3]), lv))


if __name__ == "__main__":
    main()
