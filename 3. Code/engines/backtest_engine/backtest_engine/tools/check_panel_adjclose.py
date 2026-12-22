"""Second acceptance test: our total return vs the bundle's `adjusted_close` (dividend-adjusted, a different
source), per product-year, for every product that has adjusted_close rows. adjusted_close is never USED by the
engine (it would double-count distributions); here it is only an independent check.

python tools/check_panel_adjclose.py -> results/panel_check_adjclose.csv + summary
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine.data.build import FOLDERS  # noqa: E402
from btengine.data.panel import Panel  # noqa: E402

TOL = 1.0

if __name__ == "__main__":
    src = ROOT.parent / "_final_data/ASSET_DATA_FINAL/ASSET_DATA_V2"
    p = Panel(ROOT / "cache")
    rows = []
    for folder in FOLDERS:
        df = pd.read_csv(src / folder / "prices.csv", usecols=["product_id", "date", "adjusted_close"], dtype={"product_id": str, "date": str})
        df["adjusted_close"] = pd.to_numeric(df["adjusted_close"], errors="coerce")
        df = df.dropna()
        df = df[df["product_id"].isin(p.idx)]
        for pid, g in df.groupby("product_id"):
            s = pd.Series(g["adjusted_close"].values, index=pd.to_datetime(g["date"])).sort_index()
            s = s[~s.index.duplicated()]
            me = s.groupby(s.index.to_period("M")).last()
            for y in range(2017, 2026):
                a, b = me.get(pd.Period(f"{y - 1}-12", "M")), me.get(pd.Period(f"{y}-12", "M"))
                if a is None or b is None:
                    continue
                ms = [p.month_idx[f"{y}-{m:02d}"] for m in range(1, 13)]
                rr = p.ret[p.idx[pid], ms]
                if np.isnan(rr).any():
                    continue
                rows.append({"product_id": pid, "year": y, "adj_close": (b / a - 1) * 100, "ours": (np.prod(1 + rr) - 1) * 100})
    d = pd.DataFrame(rows)
    d["diff_pp"] = d["ours"] - d["adj_close"]
    (ROOT / "results").mkdir(exist_ok=True)
    d.to_csv(ROOT / "results/panel_check_adjclose.csv", index=False)
    ok = d["diff_pp"].abs() <= TOL
    print(f"{len(d)} product-years of {d.product_id.nunique()} products: {ok.sum()} within {TOL} pp ({ok.mean():.1%})")
    print("abs diff pp: median %.3f, P90 %.3f, P99 %.2f, max %.2f" % tuple(d["diff_pp"].abs().quantile([.5, .9, .99, 1]).values))
    bad = d[~ok].sort_values("diff_pp", key=abs, ascending=False)
    print("products with a year outside:", bad.product_id.nunique())
    print(bad.head(30).to_string(index=False))
