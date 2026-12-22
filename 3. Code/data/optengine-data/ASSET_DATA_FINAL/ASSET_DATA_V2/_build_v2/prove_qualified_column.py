"""Proof for the P11 step (13 Nov 2026): the qualified_income column of the distribution tables.

  python -I prove_qualified_column.py <ASSET_DATA_V2>

PASS when, for every distributions.csv,
  Q1  the live table has the same rows in the same order as its backup (CHANGES/backup_before_qualified_column/), and every column of the
      backup is identical in every row, EXCEPT qualified_income where the backup cell was empty and the row's status is a written one;
  Q2  the columns are the backup's columns plus qualified_income_status, qualified_income_basis, at the end;
  Q3  a value the backup already held is unchanged and labelled as_collected (72 of them);
  Q4  every row has a status of the known vocabulary; a row labelled unknown / on_another_row / not_written / not_assessed has NO new value;
  Q5  for every payment and every source file: at most one row carries a written value, and it equals the companion table's
      qualified_per_share for that payment; no value exists where the companion table says unknown;
  Q6  every payment that has a value in the companion table has it on at least one source;
  Q7  a written value is never negative and never above the source's own total for the payment (+0.0006), unless it is zero;
  Q8  table 01 (single stocks): no value at all, every row not_assessed_single_stock.
"""
import csv, os, sys, collections
csv.field_size_limit(10 ** 9)
V2 = sys.argv[1]; BK = os.path.join(V2, "CHANGES", "backup_before_qualified_column"); ok = True
def fail(m):
    global ok; ok = False; print("  FAIL:", m)
T = [("01", "01_Equities_and_indices"), ("02", "02_ETFs_and_mutual_funds"), ("03", "03_Bonds_and_nominal_Treasuries"), ("04", "04_TIPS"),
     ("05", "05_Cash_and_T-bills"), ("06", "06_Gold_and_commodities"), ("08", "08_Real_estate_listed_REIT_or_fund")]
WRITTEN = {"per_payment_issuer", "computed_from_year_share", "zero_by_share"}
NOVALUE = {"unknown", "on_another_row_of_this_payment", "not_written_source_total_differs", "not_assessed_single_stock"}
COMPS = ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit")
comp = {(r["table_no"], r["product_id"], r["ex_date"]): r
        for r in csv.DictReader(open(os.path.join(V2, "other_tables", "fund_tax_character", "fund_payment_character.csv"), encoding="utf-8-sig"))}
fl = lambda x: float(x) if (x or "").strip() != "" else None
tot = collections.Counter()
for tb, folder in T:
    live = os.path.join(V2, folder, "distributions.csv"); bk = os.path.join(BK, folder + "__distributions.csv")
    if not os.path.exists(bk): fail("no backup for " + folder); continue
    with open(bk, encoding="utf-8-sig", newline="") as a, open(live, encoding="utf-8-sig", newline="") as b:
        ra, rb = csv.DictReader(a), csv.DictReader(b); ca = list(ra.fieldnames)
        if list(rb.fieldnames) != ca + ["qualified_income_status", "qualified_income_basis"]: fail("%s: columns are not the backup's plus the two new ones" % folder)        # Q2
        A, B = list(ra), list(rb)
    if len(A) != len(B): fail("%s: row count %d -> %d" % (folder, len(A), len(B))); continue
    c = collections.Counter(); pay = collections.OrderedDict()
    for i, (x, y) in enumerate(zip(A, B)):
        st = y["qualified_income_status"]; c[st] += 1
        if st not in WRITTEN | NOVALUE | {"as_collected"}: fail("%s row %d: unknown status %r" % (folder, i + 2, st))                                                      # Q4
        for col in ca:
            if x[col] == y[col]: continue
            if col == "qualified_income" and x[col] == "" and st in WRITTEN: c["cells_written"] += 1; continue
            fail("%s row %d: column %s changed (%r -> %r)" % (folder, i + 2, col, x[col], y[col]))                                                                         # Q1
        if x["qualified_income"] != "":
            c["held_before"] += 1
            if st != "as_collected": fail("%s row %d: a value held before is not labelled as_collected" % (folder, i + 2))                                                # Q3
        elif st == "as_collected": fail("%s row %d: as_collected without a value in the backup" % (folder, i + 2))
        if st in NOVALUE and y["qualified_income"] != "": fail("%s row %d: status %s but a value is present" % (folder, i + 2, st))                                       # Q4
        if st in WRITTEN and y["qualified_income"] == "": fail("%s row %d: written status without a value" % (folder, i + 2))
        if tb == "01":
            if st != "not_assessed_single_stock" or y["qualified_income"] != "": fail("table 01 row %d carries a value or another status" % (i + 2))                     # Q8
        else:
            pay.setdefault((tb, y["product_id"], y["ex_date"] or y["record_date"]), []).append(y)
    npay = nval = 0
    for key, rs in pay.items():
        cr = comp.get(key)
        if cr is None: fail("%s: payment %s not in the companion table" % (folder, key)); continue
        npay += 1; q = cr["qualified_per_share"]; by = collections.OrderedDict()
        for r in rs: by.setdefault(r["source_file"], []).append(r)
        got = False
        for src, srows in by.items():
            vals = [r for r in srows if r["qualified_income"] != ""]
            if len(vals) > 1: fail("%s %s: two rows of one source carry a value" % (folder, key))                                                                         # Q5
            for r in vals:
                got = True
                if q == "": fail("%s %s: a value where the companion table says unknown" % (folder, key))
                elif abs(float(r["qualified_income"]) - float(q)) > 0.00005: fail("%s %s: value %s differs from the companion %s" % (folder, key, r["qualified_income"], q))
                v = float(r["qualified_income"])
                if v < 0: fail("%s %s: negative value" % (folder, key))
                if v > 0 and r["qualified_income_status"] in WRITTEN:                                                                                                    # Q7
                    s = 0.0
                    for z in srows:
                        t = fl(z["total_per_share"])
                        if t is None:
                            p = [fl(z[k]) for k in COMPS]; p = [u for u in p if u is not None]; t = sum(p) if p else None
                        if t is not None: s += t
                    if v > s + 0.0006: fail("%s %s: value %.6f above the source total %.6f" % (folder, key, v, s))
        if q != "":
            nval += 1
            if not got: fail("%s %s: the companion table has a value but no source row carries it" % (folder, key))                                                       # Q6
    tot.update(c); tot["payments"] += npay; tot["payments_with_value"] += nval
    print("  %-38s rows %6d payments %6d with value %5d | %s" % (folder, len(B), npay, nval, dict(sorted(c.items()))))
print("totals:", dict(sorted(tot.items())))
if tot["held_before"] != 72: fail("values held before the step: %d, expected 72" % tot["held_before"])
print("\nRESULT:", "PASS - only the qualified_income cells listed were written; everything else equals the backup" if ok else "FAIL")
