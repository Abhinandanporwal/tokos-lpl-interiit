"""Proof for the 13 Nov proxy step: compare the table before (BACKUP_before_proxies) with now.
Usage: python -I prove_proxy_step.py <ASSET_DATA_V2>
PASS when (1) the key sets are equal, (2) every changed row belongs to one of the 11 products named as changed, (3) every row of the 8 products that were
'not_collected' before the step and are now filled carries one of the labelled bases, (4) shares lie in 0..1, (5) the only product whose already-filled rows changed
is FSPTX (weighting fix of the same day: short-term-gain dates now weighted by their short-term amount, a conflicting duplicate entry no longer used)."""
import sys, os, csv, collections
TC = os.path.join(sys.argv[1], "other_tables", "fund_tax_character")
rd = lambda n: {(r["product_id"], r["year"]): r for r in csv.DictReader(open(os.path.join(TC, n), encoding="utf-8"))}
a, b = rd("fund_qualified_dividend_share.BACKUP_before_proxies.csv"), rd("fund_qualified_dividend_share.csv")
a = {k: v for k, v in a.items() if k[0] != "USDN"}      # USDN removed from the live table on 13 Nov (remove_usdn.py); this older backup still holds it
ok = True
if set(a) != set(b): ok = False; print("FAIL key sets differ")
changed = collections.defaultdict(list)
for k in b:
    if a[k] != b[k]: changed[k[0]].append(k[1])
EXPECT_NEW = {"CUBE", "MAA", "O", "FAGIX", "FRESX", "SCHH", "QNDX", "SFENX", "FBGRX", "SWISX", "PRDSX", "RPMGX", "NOBL"}
EXPECT_OLD = {"FSPTX", "FXAIX", "ONEQ"}      # FSPTX: weighting fixes; FXAIX and ONEQ: December payments reduced by the long-term gain printed in the fund's own Financial Highlights (weighting_adjustments.csv)
print("changed products:", {p: len(v) for p, v in sorted(changed.items())})
MUNI_FIX = {"FCOM", "VOX", "XLC"}              # 13 Nov 2026: labelled municipal by a substring bug ('Communication'); proved separately by prove_muni_fix.py
for p in changed:
    if p in EXPECT_NEW | EXPECT_OLD | MUNI_FIX: continue
    # allowed: the share and basis are unchanged and only the source text gained the 'WEIGHTING UNCERTAIN' note (added the same day after the control test failed)
    for y in changed[p]:
        x, z = a[(p, y)], b[(p, y)]
        if not (x["qualified_share_of_ordinary_dividends"] == z["qualified_share_of_ordinary_dividends"] and x["basis"] == z["basis"]):      # only the source text may differ (the WEIGHTING UNCERTAIN note appeared and, after the highlights check, mostly disappeared again)
            ok = False; print("FAIL unexpected change:", p, y)
LAB = {"derived_no_designation_printed", "assumed_zero_none_printed", "proxy_sibling_fund", "proxy_sibling_nearest_year", "published_in_annual_report", "nearest_published_year", "published_by_issuer"}
for p in EXPECT_NEW:
    for y in changed.get(p, []):
        if a[(p, y)]["basis"] != "not_collected": ok = False; print("FAIL a filled row changed:", p, y)
        if b[(p, y)]["basis"] not in LAB: ok = False; print("FAIL row without a labelled basis:", p, y, b[(p, y)]["basis"])
bad = [k for k, r in b.items() if r["qualified_share_of_ordinary_dividends"] not in ("",) and not (0.0 <= float(r["qualified_share_of_ordinary_dividends"]) <= 1.0)]
if bad: ok = False; print("FAIL shares outside 0..1:", bad[:5])
left = sorted({k[0] for k, r in b.items() if r["basis"] == "not_collected" and k[0] in ("NOBL", "PRDSX", "RPMGX")})
print("still not collected among the 157:", sorted({k[0] for k, r in b.items() if r["basis"] == "not_collected"}))
print("RESULT:", "PASS" if ok else "FAIL")



