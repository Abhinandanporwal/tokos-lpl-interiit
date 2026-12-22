"""P11 (user decision 13 Nov 2026): write the per-payment qualified amount into the `qualified_income` column of the distribution tables.

  python -I write_qualified_income_column.py <ASSET_DATA_V2>            (dry run: counts only)
  python -I write_qualified_income_column.py <ASSET_DATA_V2> --write

Source of every value: other_tables/fund_tax_character/fund_payment_character.csv (one row per payment, built and proved on 13 Nov).
Rules
- A payment = product + ex-date (record date where the source gives no ex-date), exactly the key of the companion table.
- A value is written ONLY where the companion table holds one (qualified_status per_payment_issuer / computed_from_year_share / zero_by_share).
  Where it is unknown the cell stays EMPTY (never 0). The 72 values the tables already held are not changed.
- Several sources can describe the same payment, and one source can print it on several rows (income row, gain rows). The value is
  written on ONE row per source: the row that already holds a value, else the row with the largest income (or total) amount. The other
  rows of that source for that payment get the status 'on_another_row_of_this_payment'. So for any ONE source, the sum of
  qualified_income over the rows of a payment is the payment's qualified amount.
- A source whose own total for the payment differs from the payment total the companion value was computed on gets no value
  (status 'not_written_source_total_differs').
- Two columns are added at the end of every distributions.csv: qualified_income_status, qualified_income_basis (the labelled basis of
  the value, e.g. share_x_components:nearest_published_year, travels with it). Table 01 (single stocks) gets the status
  'not_assessed_single_stock' on every row and no value.
Backups (file copies with their original modification time) go to CHANGES/backup_before_qualified_column/ before anything is written.
"""
import csv, os, shutil, sys, collections
csv.field_size_limit(10 ** 9)
V2 = sys.argv[1]; WRITE = "--write" in sys.argv
T = [("01", "01_Equities_and_indices"), ("02", "02_ETFs_and_mutual_funds"), ("03", "03_Bonds_and_nominal_Treasuries"), ("04", "04_TIPS"),
     ("05", "05_Cash_and_T-bills"), ("06", "06_Gold_and_commodities"), ("08", "08_Real_estate_listed_REIT_or_fund")]
NEWCOLS = ["qualified_income_status", "qualified_income_basis"]
COMPS = ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit")
comp = {(r["table_no"], r["product_id"], r["ex_date"]): r
        for r in csv.DictReader(open(os.path.join(V2, "other_tables", "fund_tax_character", "fund_payment_character.csv"), encoding="utf-8-sig"))}

def fl(x):
    x = (x or "").strip()
    try: return float(x)
    except ValueError: return None

def source_total(rows):
    s = 0.0; seen = False
    for r in rows:
        t = fl(r["total_per_share"])
        if t is None:
            parts = [fl(r[c]) for c in COMPS]; parts = [p for p in parts if p is not None]
            if parts: t = sum(parts)
        if t is not None: s += t; seen = True
    return s if seen else None

BK = os.path.join(V2, "CHANGES", "backup_before_qualified_column")
log = []; stat = collections.Counter(); per_table = collections.OrderedDict()
for tb, folder in T:
    path = os.path.join(V2, folder, "distributions.csv")
    raw = open(path, "rb").read(); nl = "\r\n" if b"\r\n" in raw[:400000] else "\n"
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh); cols = list(rd.fieldnames); rows = list(rd)
    if any(c in cols for c in NEWCOLS): raise SystemExit("%s already has the new columns: nothing done" % path)
    c = collections.Counter()
    for r in rows: r["qualified_income_status"] = ""; r["qualified_income_basis"] = ""
    if tb == "01":
        for r in rows:
            r["qualified_income_status"] = "not_assessed_single_stock"; c["not_assessed_single_stock"] += 1
            if (r["qualified_income"] or "").strip(): raise SystemExit("table 01 holds a qualified value: unexpected")
    else:
        pay = collections.OrderedDict()
        for r in rows:
            k = r["ex_date"] or r["record_date"]
            if len(k) != 10: raise SystemExit("row without a date key in %s" % folder)
            pay.setdefault((tb, r["product_id"], k), []).append(r)
        for key, rs in pay.items():
            cr = comp.get(key)
            if cr is None: raise SystemExit("payment missing from the companion table: %s" % (key,))
            q = cr["qualified_per_share"]
            if q == "":
                for r in rs:
                    if (r["qualified_income"] or "").strip(): raise SystemExit("existing value on a payment the companion calls unknown: %s" % (key,))
                    r["qualified_income_status"] = "unknown"; c["unknown"] += 1
                c["payments_unknown"] += 1
                continue
            qv = float(q); ctot = fl(cr["total_per_share_in_our_table"]); wrote_any = False
            by_src = collections.OrderedDict()
            for r in rs: by_src.setdefault(r["source_file"], []).append(r)
            for src, srows in by_src.items():
                held = [r for r in srows if (r["qualified_income"] or "").strip()]
                st = source_total(srows)
                if held:
                    if len(held) > 1 or abs(float(held[0]["qualified_income"]) - qv) > 0.00005: raise SystemExit("existing value disagrees with the companion: %s" % (key,))
                    target = held[0]; target["qualified_income_status"] = "as_collected"; target["qualified_income_basis"] = cr["qualified_basis"]; c["as_collected"] += 1
                else:
                    tol = max(0.0051, 0.002 * abs(ctot)) if ctot is not None else None
                    # a zero qualified amount (bond, Treasury, money-market funds: zero share) does not depend on the payment total, so the total test is skipped for it
                    if qv != 0 and (st is None or ctot is None or abs(st - ctot) > tol or qv > st + 0.0006):
                        for r in srows: r["qualified_income_status"] = "not_written_source_total_differs"; c["not_written_source_total_differs"] += 1
                        continue
                    amt = lambda r: (fl(r["income"]) if fl(r["income"]) is not None else (fl(r["total_per_share"]) or 0.0))
                    target = max(srows, key=amt)          # first row wins a tie (max keeps the first maximum)
                    target["qualified_income"] = q; target["qualified_income_status"] = cr["qualified_status"]; target["qualified_income_basis"] = cr["qualified_basis"]
                    c[cr["qualified_status"]] += 1
                    log.append([tb, key[1], key[2], src, target["source_row"], q, cr["qualified_status"], cr["qualified_basis"]])
                wrote_any = True
                for r in srows:
                    if r is not target: r["qualified_income_status"] = "on_another_row_of_this_payment"; c["on_another_row_of_this_payment"] += 1
            c["payments_with_value_written_or_held" if wrote_any else "payments_with_value_but_no_source_row_written"] += 1
    if any(r["qualified_income_status"] == "" for r in rows): raise SystemExit("a row without a status in " + folder)
    per_table[folder] = c; stat.update(c)
    print("%-38s rows %6d | %s" % (folder, len(rows), dict(sorted(c.items()))))
    if WRITE:
        os.makedirs(BK, exist_ok=True)
        bk = os.path.join(BK, folder + "__distributions.csv")
        if os.path.exists(bk): raise SystemExit("backup already exists: " + bk)
        shutil.copy2(path, bk)
        tmp = path + ".tmp_p11"
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols + NEWCOLS, lineterminator=nl); w.writeheader(); w.writerows(rows)
        os.replace(tmp, path)
print("TOTAL", dict(sorted(stat.items())))
if WRITE:
    with open(os.path.join(V2, "CHANGES", "qualified_income_column_written.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(["table_no", "product_id", "payment_date_key", "source_file", "source_row", "qualified_income_written", "qualified_income_status", "qualified_income_basis"]); w.writerows(log)
    with open(os.path.join(V2, "CHANGES", "qualified_income_column_counts.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(["table_folder", "label", "count"])
        for folder, c in per_table.items():
            for k, v in sorted(c.items()): w.writerow([folder, k, v])
    print("WRITTEN: tables updated, backups in", BK, "| log rows", len(log))
else:
    print("DRY RUN: nothing written; values that would be written:", len(log))
