"""Gather the issuer-published qualified-dividend figures collected on 2026-11-12 (other than Vanguard) into one long table.

Usage: python -I collect_issuer_figures.py <ASSET_DATA_V2>
Inputs (all produced by parsers that read the issuer's own files, nothing typed by hand):
  pending_fills/qdi_issuer_2026-11-12/ishares/ishares_qdi_by_year.csv   iShares 'QDI Summary', calendar years 2020-2025
  pending_fills/qdi_issuer_2026-11-12/spdr/spdr_2025_by_fund.csv        State Street 'SPDR ICI Tax Summary - Primary', 2025
  pending_fills/qdi_issuer_2026-11-12/other/*.csv                       further families, same columns as the output
Output: other_tables/fund_tax_character/collected_issuer_figures.csv
  product_id, year, share (fraction of the issuer's ordinary dividends that is qualified), definition, source
Only tickers listed in funds_still_to_collect.csv are kept (IVV_2 is a duplicate listing of IVV and takes IVV's figures).
"""
import sys, os, csv, glob
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); TC = os.path.join(V2, "other_tables", "fund_tax_character")
todo = {r["product_id"] for r in csv.DictReader(open(os.path.join(TC, "funds_still_to_collect.BACKUP_before_issuer_tables.csv"), encoding="utf-8"))}
_extra = os.path.join(TC, "funds_added_after_muni_fix.csv")       # FCOM and XLC were hidden from the first list by the 'muni' substring bug (fixed 13 Nov 2026)
if os.path.exists(_extra): todo |= {r["product_id"] for r in csv.DictReader(open(_extra, encoding="utf-8"))}
alias = {"IVV_2": "IVV"}
out = []
for r in csv.DictReader(open(os.path.join(PF, "ishares", "ishares_qdi_by_year.csv"), encoding="utf-8")):
    for p in [k for k, a in [(t, t) for t in todo] if k == r["ticker"]] + [k for k, a in alias.items() if a == r["ticker"] and k in todo]:
        out.append([p, r["year"], "%.4f" % (float(r["qdi_percent"]) / 100), "issuer: percentage of calendar-year dividends paid that represent QDI",
                    "iShares QDI Summary %s (%s)" % (r["year"], r["source_file"])])
for r in csv.DictReader(open(os.path.join(PF, "spdr", "spdr_2025_by_fund.csv"), encoding="utf-8")):
    if r["ticker"] in todo and r["qualified_share"]:
        out.append([r["ticker"], "2025", "%.4f" % float(r["qualified_share"]), "computed from issuer workbook: sum of Box 1b / sum of Box 1a over %s payments" % r["n_payments"],
                    "State Street SPDR_ICI_Tax_Summary_Primary.xlsx (2025)"])
for r in csv.DictReader(open(os.path.join(PF, "invesco", "invesco_by_fund_year.csv"), encoding="utf-8")):
    if r["ticker"] in todo and r["qualified_share"]:
        out.append([r["ticker"], r["year"], "%.4f" % float(r["qualified_share"]), "computed from issuer workbook: sum of Box 1b / sum of Box 1a over %s payment rows" % r["n_rows"],
                    "Invesco ICI Primary workbook, tax year %s (invesco_payments.csv)" % r["year"]])
for f in sorted(glob.glob(os.path.join(PF, "other", "*.csv"))):
    for r in csv.DictReader(open(f, encoding="utf-8")):
        out.append([r["product_id"], r["year"], r["share"], r["definition"], r["source"]])
seen = {}
for o in out:
    k = (o[0], o[1])
    if k in seen and seen[k][2] != o[2]: print("CONFLICT", k, seen[k][2], o[2], seen[k][4], "|", o[4])
    seen[k] = o
with open(os.path.join(TC, "collected_issuer_figures.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"]); w.writerows(sorted(seen.values()))
print("figures", len(seen), "funds", len({k[0] for k in seen}))

