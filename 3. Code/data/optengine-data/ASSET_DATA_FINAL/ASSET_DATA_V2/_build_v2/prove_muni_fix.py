"""Proof for the 13 Nov 2026 fix of the municipal-fund test in build_fund_tax_character.py.
Usage: python -I prove_muni_fix.py <ASSET_DATA_V2>
Bug: the test looked for the substring 'muni' in the fund name, which also matches 'COMmUNIcation Services', so FCOM, VOX and XLC (equity sector ETFs) were labelled
rule_tax_exempt_interest with an empty share. Fix: whole words only (municipal, muni, tax-exempt, tax-free) plus MUB.
Compares fund_qualified_dividend_share.BACKUP_before_muni_fix.csv with fund_qualified_dividend_share.csv. PASS when
 (1) the key sets are equal;
 (2) the changed rows are exactly the 33 rows (11 years x 3 products) of FCOM, VOX, XLC, and all were rule_tax_exempt_interest before;
 (3) every changed row now carries one of the labelled bases and a share between 0 and 1 (not blank);
 (4) every other row is identical;
 (5) the rows still labelled rule_tax_exempt_interest are exactly the products whose name says municipal / tax-exempt / tax-free (printed for reading).
"""
import sys, os, csv, collections, re
V2 = sys.argv[1]; TC = os.path.join(V2, "other_tables", "fund_tax_character")
rd = lambda n: {(r["product_id"], r["year"]): r for r in csv.DictReader(open(os.path.join(TC, n), encoding="utf-8-sig"))}
a, b = rd("fund_qualified_dividend_share.BACKUP_before_muni_fix.csv"), rd("fund_qualified_dividend_share.csv")
ok = True
REMOVED_AFTER_BACKUP = {"USDN"}      # 13 Nov: USDN was removed from the live tables later (remove_usdn.py); the muni-fix backup still holds it
a = {k: v for k, v in a.items() if k[0] not in REMOVED_AFTER_BACKUP}
if set(a) != set(b): ok = False; print("FAIL key sets differ")
changed = [k for k in b if a.get(k) != b[k]]
prods = sorted({k[0] for k in changed}); print("changed rows", len(changed), "products", prods)
if prods != ["FCOM", "VOX", "XLC"] or len(changed) != 33: ok = False; print("FAIL expected exactly 33 rows of FCOM, VOX, XLC")
LAB = {"published_by_issuer", "nearest_published_year", "published_in_annual_report", "published_in_company_tax_notice", "derived_no_designation_printed", "assumed_zero_none_printed", "proxy_sibling_fund", "proxy_sibling_nearest_year"}
for k in changed:
    if a[k]["basis"] != "rule_tax_exempt_interest": ok = False; print("FAIL was not the rule row:", k, a[k]["basis"])
    if b[k]["basis"] not in LAB: ok = False; print("FAIL new row without a labelled basis:", k, b[k]["basis"])
    s = b[k]["qualified_share_of_ordinary_dividends"]
    if s == "" or not (0.0 <= float(s) <= 1.0): ok = False; print("FAIL share missing / outside 0..1:", k, s)
print("new bases of the changed rows:", dict(collections.Counter(b[k]["basis"] for k in changed)))
META = {r["ticker"]: r["fund_name"] for r in csv.DictReader(open(os.path.join(V2, "other_tables", "02_ETFs_and_mutual_funds", "facts_and_metadata", "fund_metadata_SEC_all_funds__includes_fee_columns", "fund_metadata.csv"), encoding="utf-8-sig"))}
for p in sorted({k[0] for k, r in b.items() if r["basis"] == "rule_tax_exempt_interest"}): print("  still rule_tax_exempt_interest:", p, "|", META.get(p, "(no metadata)"))
print("RESULT:", "PASS" if ok else "FAIL")
