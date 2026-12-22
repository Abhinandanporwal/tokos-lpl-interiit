"""Acceptance test of the panel: rebuilt calendar-year total returns vs the issuer figures in facts.csv.

python tools/check_panel.py [ASSET_DATA_V2] [cache]  -> results/panel_check.csv + a summary
Tolerance: 0.5 percentage point (issuer figures are rounded, ex-date vs reinvest-date timing differs slightly).
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine.data.panel import Panel  # noqa: E402

TOL = 0.5

if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "_final_data/ASSET_DATA_FINAL/ASSET_DATA_V2"
    p = Panel(sys.argv[2] if len(sys.argv) > 2 else ROOT / "cache")
    cat = pd.read_csv(src / "PRODUCT_CATALOGUE.csv", dtype=str)
    missing = sorted(set(cat.loc[cat["excluded_product"].str.lower() != "yes", "product_id"]) - set(p.ids) - {"IVV_2"})
    print("catalogue products not in the panel:", missing)
    rows = []
    for f in src.glob("*/facts.csv"):
        fa = pd.read_csv(f, dtype=str)
        fa = fa[fa["field"].str.match(r"calendar_year_total_return_\d{4}$", na=False)]
        for _, r in fa.iterrows():
            y = int(r["field"][-4:])
            pid = r["product_id"]
            if pid not in p.idx or y < 2017 or y > 2025:
                continue
            try:
                pub = float(str(r["value"]).replace("%", ""))
            except ValueError:
                continue
            ms = [p.month_idx.get(f"{y}-{m:02d}") for m in range(1, 13)]
            rr = p.ret[p.idx[pid], [m for m in ms if m is not None]]
            ours = np.nan if (len(rr) < 12 or np.isnan(rr).any()) else (np.prod(1 + rr) - 1) * 100
            rows.append({"product_id": pid, "year": y, "published": pub, "ours": ours, "diff_pp": ours - pub,
                         "return_type": p.meta[pid].get("return_type"), "price_field": p.meta[pid]["price_field"]})
    df = pd.DataFrame(rows).drop_duplicates(["product_id", "year"])
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    df.sort_values(["product_id", "year"]).to_csv(out / "panel_check.csv", index=False)
    ok = df["diff_pp"].abs() <= TOL
    print(f"compared {len(df)} product-years of {df.product_id.nunique()} products: {ok.sum()} within {TOL} pp, "
          f"{(~ok & df.ours.notna()).sum()} outside, {df.ours.isna().sum()} not computable")
    print("abs diff pp: median %.3f, P90 %.3f, max %.2f" % tuple(df["diff_pp"].abs().quantile([.5, .9, 1]).values))
    bad = df[~ok & df.ours.notna()].sort_values("diff_pp", key=abs, ascending=False)
    print(bad.head(25).to_string(index=False))
