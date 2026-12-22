"""COR: after the 12 payments of the former ticker user are left out, all 40 remaining payments equal an SEC figure.
The status was computed before the removal. This sets it to confirmed. Usage: python -I fix_cor_label.py <ASSET_DATA_V2>"""
import sys, os, csv
V2 = sys.argv[1]
f = os.path.join(V2, "01_Equities_and_indices", "distributions.csv")
rows = list(csv.DictReader(open(f, encoding="utf-8-sig", newline=""))); hdr = list(rows[0].keys()); n = 0
for r in rows:
    if r["product_id"] == "COR" and r["data_status"] == "collected_yahoo_not_confirmed": r["data_status"] = "collected_yahoo_confirmed"; n += 1
with open(f, "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=hdr, lineterminator="\r\n"); w.writeheader(); w.writerows(rows)
s = os.path.join(V2, "CHANGES", "stock_dividend_status.csv")
rows = list(csv.reader(open(s, encoding="utf-8", newline="")))
for r in rows:
    if r[0] == "COR": r[2] = "confirmed"; r[3] = "40 of 40 remaining payments equal an SEC figure; 12 payments of another company (former user of the ticker, 2019-2021) left out"
csv.writer(open(s, "w", encoding="utf-8", newline="")).writerows(rows)
import collections
print("COR rows relabelled:", n, "| status counts:", dict(collections.Counter(r[2] for r in rows[1:] if r[1] != "0")))
