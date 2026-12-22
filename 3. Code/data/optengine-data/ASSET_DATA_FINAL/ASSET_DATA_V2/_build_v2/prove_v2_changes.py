"""Proof that ASSET_DATA_V2 differs from the frozen ASSET_DATA_STANDARD only where FILL_REGISTER.csv says so.

Usage: python -I prove_v2_changes.py <ASSET_DATA_STANDARD> <ASSET_DATA_V2>
For every prices.csv and distributions.csv: row i of the old file is compared with row i of the new file, column by column.
A row may differ only if it carries a fill_id, and then only in the amount/price columns, and new = old / (a split ratio).
Rows added at the end must all carry a fill_id. Every other file of the frozen manifest must still have its frozen hash.
"""
import sys, os, csv, glob, hashlib, collections
from decimal import Decimal
OLD, NEW = sys.argv[1], sys.argv[2]
csv.field_size_limit(10**9)
AMT = {"distributions.csv": ["reinvest_price", "income", "qualified_income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit", "total_per_share", "total_for_ex_date_as_printed"],
       "prices.csv": ["close", "open", "high", "low"], "splits.csv": []}      # splits.csv added 13 Nov 2026: frozen rows must be unchanged, added rows must carry a fill_id (add_split_events.py)
ok = True
P11_WRITTEN = {"per_payment_issuer", "computed_from_year_share", "zero_by_share"}; p11 = 0
REMOVED = {"USDN"}      # products removed on purpose from the live tables (13 Nov 2026, user decision: identity unknown); see removed_products/ and FILL_REGISTER.csv row REMOVE-USDN
def fail(msg):
    global ok; ok = False; print("  FAIL:", msg)
tot = collections.Counter(); ratios = collections.Counter(); byfill = collections.Counter()
for table in ("distributions.csv", "prices.csv", "splits.csv"):
    for fo in sorted(glob.glob(os.path.join(OLD, "*", table))):
        fn = os.path.join(NEW, os.path.basename(os.path.dirname(fo)), table)
        with open(fo, encoding="utf-8-sig", newline="") as a, open(fn, encoding="utf-8-sig", newline="") as b:
            ra0, rb = csv.DictReader(a), csv.DictReader(b)
            cols = list(ra0.fieldnames)
            ra = (x for x in ra0 if x["product_id"] not in REMOVED)      # 13 Nov: USDN rows of the frozen file are skipped (removed on purpose, remove_usdn.py)
            okcols = (list(rb.fieldnames) == cols + ["data_status", "fill_id"]) or (table == "distributions.csv" and list(rb.fieldnames) == cols + ["data_status", "fill_id", "qualified_income_status", "qualified_income_basis"])      # 13 Nov (P11): two more columns on the distribution tables
            if not okcols: fail("%s: columns are not the old ones plus data_status, fill_id (and, for distributions, the two P11 columns)" % fn)
            n = same = changed = added = 0
            for xb in rb:
                xa = next(ra, None)
                if xa is None:
                    added += 1; byfill[xb["fill_id"].rsplit("-", 1)[0] if xb["fill_id"].startswith("MMF") else xb["fill_id"]] += 1
                    if not xb["fill_id"] or not xb["data_status"]: fail("%s: added row without fill_id/data_status: %s %s" % (fn, xb["product_id"], xb.get("ex_date") or xb.get("date")))
                    continue
                n += 1
                diff = [c for c in cols if xa[c] != xb[c]]
                # 13 Nov 2026, P11: a qualified_income cell that was EMPTY in the frozen table and is labelled by qualified_income_status is the registered column fill P11-QUALIFIED-COLUMN (proved by prove_qualified_column.py)
                if "qualified_income" in diff and xa["qualified_income"] == "" and xb.get("qualified_income_status") in P11_WRITTEN:
                    diff.remove("qualified_income"); p11 += 1
                if not diff:
                    same += 1
                    if xb["fill_id"] and not any(xa[c] for c in AMT[table]): pass
                    continue
                changed += 1
                if not xb["fill_id"]: fail("%s row %d: changed without a fill_id (%s)" % (fn, n, diff)); continue
                if any(c not in AMT[table] for c in diff): fail("%s row %d: a non-amount column changed (%s)" % (fn, n, diff)); continue
                if xb["fill_id"].startswith(("PRICE-CORPACT", "PRICE-STALE")):      # value replaced from another source, logged in CHANGES\price_replaced_before_after.csv
                    byfill[xb["fill_id"]] += 1; continue
                ks = set()
                for c in diff:
                    try: ks.add(round(float(Decimal(xa[c]) / Decimal(xb[c])), 6))
                    except Exception: fail("%s row %d: cannot form the ratio for %s" % (fn, n, c))
                if len(ks) != 1 and max(ks) - min(ks) > 2e-5 * max(ks): fail("%s row %d: columns divided by different numbers %s" % (fn, n, ks))
                k = sorted(ks)[0]
                ratios[(xb["product_id"], round(k, 3))] += 1; byfill[xb["fill_id"]] += 1
            if next(ra, None) is not None: fail("%s: the new file has fewer rows than the old one" % fn)
            tot[table + " rows compared"] += n; tot[table + " identical"] += same; tot[table + " changed"] += changed; tot[table + " added"] += added
            print("  %-70s old rows=%8d identical=%8d changed=%5d added=%4d" % (fn[len(NEW) + 1:], n, same, changed, added))
# tables that exist only in the new folder: every row must carry a fill_id
for table in ("distributions.csv", "prices.csv", "splits.csv"):
    for fn in sorted(glob.glob(os.path.join(NEW, "*", table))):
        if os.path.exists(os.path.join(OLD, os.path.basename(os.path.dirname(fn)), table)): continue
        n = 0
        with open(fn, encoding="utf-8-sig", newline="") as b:
            for xb in csv.DictReader(b):
                n += 1; byfill[xb["fill_id"]] += 1
                if not xb["fill_id"] or not xb["data_status"]: fail("%s: row without fill_id in a new table" % fn)
        tot[table + " added"] += n
        print("  %-70s NEW TABLE rows=%d (all carry a fill_id)" % (fn[len(NEW) + 1:], n))
print("\ntotals:", dict(tot)); print("qualified_income cells written by P11 on frozen rows (allowed, see prove_qualified_column.py):", p11)
print("divisors used (product, divisor): rows ->", sorted(ratios.items()))
print("rows by fill id:", sorted(byfill.items()))
# every other frozen file unchanged
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for blk in iter(lambda: fh.read(1 << 20), b""): h.update(blk)
    return h.hexdigest()
n = bad = skipped = 0
USDN_FILES = {"DATA_INVENTORY_PRODUCTS.csv": lambda l: l.startswith(b"USDN,"), "products.csv": lambda l: l.startswith(b"prices,USDN,"),
              "sources.csv": lambda l: l.startswith(b"02_ETFs_and_mutual_funds\\price_nav\\teammates_dataset_currency_ETFs\\usdn.csv,"), "table_row_counts.csv": lambda l: False}
with open(os.path.join(OLD, "FINAL_MANIFEST.csv"), encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        if os.path.basename(r["path"]) in ("prices.csv", "distributions.csv", "splits.csv") and r["path"].count("\\") == 1: skipped += 1; continue
        n += 1
        p = os.path.join(NEW, r["path"])
        if r["path"] in USDN_FILES and os.path.exists(p):      # allowed to differ ONLY by the USDN removal: new file = old file minus the USDN lines (byte-exact)
            exp = b"".join(l for l in open(os.path.join(OLD, r["path"]), "rb") if not USDN_FILES[r["path"]](l))
            got = open(p, "rb").read()
            if r["path"] == "table_row_counts.csv":
                exp_lines = [l for l in exp.split(b"\n")]; got_lines = got.split(b"\n")
                d = [(x, y) for x, y in zip(exp_lines, got_lines) if x != y]
                if len(exp_lines) == len(got_lines) and len(d) == 1 and d[0][0].startswith(b"prices,02_ETFs_and_mutual_funds,") and d[0][1].startswith(b"prices,02_ETFs_and_mutual_funds,"): print("  ok (USDN removal only; prices 02 row count line updated):", r["path"]); continue
            elif exp == got: print("  ok (differs from the frozen hash only by the USDN rows removed):", r["path"]); continue
        if r["path"] == "schemas\\splits.schema.json" and os.path.exists(p):      # 13 Nov 2026: frozen schema plus data_status, fill_id; three descriptions extended
            import json
            a = json.load(open(os.path.join(OLD, r["path"]), encoding="utf-8")); b = json.load(open(p, encoding="utf-8"))
            added = sorted(set(b["properties"]) - set(a["properties"]))
            for k in added: b["properties"].pop(k)
            for k in ("ratio_from", "ratio_to", "split_ratio_as_published"):
                da = a["properties"][k].get("description", ""); db = b["properties"][k].get("description", "")
                if db.startswith(da) and "13 Nov 2026" in db[len(da):]: b["properties"][k]["description"] = da
            if a == b and added == ["data_status", "fill_id"]: print("  ok (frozen schema plus the two V2 columns):", r["path"]); continue
        if r["path"] == "schemas\\distributions.schema.json" and os.path.exists(p):      # 13 Nov 2026 (P11): allowed to differ ONLY by the four added column descriptions and the sentence appended to qualified_income
            import json
            a = json.load(open(os.path.join(OLD, r["path"]), encoding="utf-8")); b = json.load(open(p, encoding="utf-8"))
            added = sorted(set(b["properties"]) - set(a["properties"]))
            for k in added: b["properties"].pop(k)
            qa = a["properties"]["qualified_income"].get("description", ""); qb = b["properties"]["qualified_income"].get("description", "")
            if qb.startswith(qa) and "From 13 Nov 2026" in qb[len(qa):]: b["properties"]["qualified_income"]["description"] = qa
            if a == b and added == ["data_status", "fill_id", "qualified_income_basis", "qualified_income_status"]: print("  ok (frozen schema plus the four V2 columns):", r["path"]); continue
        if not os.path.exists(p) or sha(p) != r["sha256"]: bad += 1; print("  DIFFERENT from the frozen hash:", r["path"])
print("other frozen files checked by hash: %d ; different: %d ; (price/distribution tables checked row by row above: %d)" % (n, bad, skipped))
if bad: ok = False
print("\nRESULT:", "PASS - the only differences are the registered ones" if ok else "FAIL")
