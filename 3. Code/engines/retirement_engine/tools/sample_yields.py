"""Trailing-12-month income yield per ticker from inputs/ASSET_DATA_V2 (per-domain distributions.csv / prices.csv). Run from the project folder: python -I tools/sample_yields.py. T1 T2...   (needs inputs/ASSET_DATA_V2, see SETUP_DATA.md)"""
import csv, sys, pathlib, datetime
ROOT = pathlib.Path(sys.argv[1]); A = ROOT / "inputs/ASSET_DATA_V2"
tick = sys.argv[2:]
END = datetime.date(2026, 11, 6); START = datetime.date(2025, 11, 6)
dist = {t: {} for t in tick}; px = {t: None for t in tick}
for d in sorted(A.glob("0*_*")):
    f = d / "distributions.csv"
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8")):
            t = r["product_id"]
            if t in dist and r["ex_date"]:
                ex = datetime.date.fromisoformat(r["ex_date"])
                if START < ex <= END and r["total_per_share"]:
                    q = float(r["qualified_income"] or 0)
                    dist[t][ex] = (float(r["total_per_share"]), q)
    f = d / "prices.csv"
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8")):
            t = r["product_id"]
            if t in px and r["date"] <= "2026-11-06" and r["close"]:
                if px[t] is None or r["date"] > px[t][0]:
                    px[t] = (r["date"], float(r["close"]))
for t in tick:
    tot = sum(v[0] for v in dist[t].values()); q = sum(v[1] for v in dist[t].values())
    p = px[t]
    print(t, "payments", len(dist[t]), "sum/share %.4f" % tot, "last close", p, "yield %.5f" % (tot / p[1] if p and tot else 0), "qualified share %.3f" % (q / tot if tot else 0))
