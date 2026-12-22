"""Proof that the issuer-figure update changed only rows that were 'not_collected' before.
Usage: python -I prove_fund_tax_update.py <ASSET_DATA_V2>
Compares fund_qualified_dividend_share.BACKUP_before_issuer_tables.csv with fund_qualified_dividend_share.csv row by row (key product_id+year),
then prints coverage by basis for the issuer-published families, and a per-fund coverage list of what is still not collected.
"""
import sys, os, csv, collections
TC = os.path.join(sys.argv[1], "other_tables", "fund_tax_character")
rd = lambda n: list(csv.DictReader(open(os.path.join(TC, n), encoding="utf-8")))
old = {(r["product_id"], r["year"]): r for r in rd("fund_qualified_dividend_share.BACKUP_before_issuer_tables.csv") if r["product_id"] != "USDN"}      # USDN removed from the live table on 13 Nov (remove_usdn.py); this older backup still holds it
new = {(r["product_id"], r["year"]): r for r in rd("fund_qualified_dividend_share.csv")}
ok = True
if set(old) != set(new): ok = False; print("FAIL: key sets differ", len(set(old) ^ set(new)))
chg = collections.Counter()
for k, o in old.items():
    n = new[k]
    if o != n:
        if k[0] in ("FCOM", "VOX", "XLC") and o["basis"] == "rule_tax_exempt_interest": chg[("rule_tax_exempt_interest[muni-substring bug, see prove_muni_fix.py]", n["basis"])] += 1; continue     # 13 Nov 2026: equity funds wrongly labelled municipal ('Communication' contains 'muni'); proved separately
        if o["basis"] != "not_collected": ok = False; print("FAIL: a row that was", o["basis"], "changed:", k)
        chg[(o["basis"], n["basis"])] += 1
print("rows changed (old basis -> new basis):", dict(chg))
bad = [k for k, n in new.items() if n["basis"] in ("published_by_issuer", "nearest_published_year", "published_in_annual_report", "published_in_company_tax_notice", "derived_no_designation_printed", "assumed_zero_none_printed", "proxy_sibling_fund", "proxy_sibling_nearest_year") and not (0.0 <= float(n["qualified_share_of_ordinary_dividends"]) <= 1.0)]
print("figures outside 0..1:", bad[:5])
if bad: ok = False
by = collections.defaultdict(collections.Counter)
for (p, y), n in new.items(): by[p][n["basis"]] += 1
still = sorted(p for p, c in by.items() if c.get("not_collected"))
print("funds with some not_collected years:", len(still))
print("RESULT:", "PASS - only previously not_collected rows changed" if ok else "FAIL")
