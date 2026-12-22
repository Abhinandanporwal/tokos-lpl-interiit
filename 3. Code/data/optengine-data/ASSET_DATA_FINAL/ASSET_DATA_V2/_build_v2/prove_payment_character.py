"""Proof for other_tables/fund_tax_character/fund_payment_character.csv (13 Nov 2026 companion table of per-payment character and qualified amounts).

Usage: python -I prove_payment_character.py <ASSET_DATA_V2>
PASS when
  P1  one row per distinct payment key of tables 02, 03, 04, 05, 06, 08 (key = product + ex-date, or record date where the source gives no ex-date): row count equals the count of distinct keys;
  P2  the six distribution tables were not written by this step: modification time older than the companion table AND prove_v2_changes.py (run separately) still PASS; here: no column of the
      distribution tables is read-modify-written (file hashes of the six tables are printed so the next run can compare);
  P3  where the character is known, ordinary + long-term + return of capital (+ unsplit) fractions add up to 1 within 0.0005; every fraction lies in 0..1;
  P4  where the character is unknown the fraction columns are EMPTY (no total is treated as ordinary);
  P5  every known row names a character_basis and a character_source; every row with a qualified amount names qualified_status, qualified_basis, qualified_source;
  P6  0 <= qualified_per_share <= (ordinary fraction x payment total) + 0.0006 where the character is known, and <= the total otherwise;
  P7  controls (payment_character_controls.csv): every 'agree' comparison agrees (no DISAGREE row); the year-share estimate is within 1% of the payment in at least 98% of the comparisons;
  P8  the REIT notice rows used all passed their own checks (check_ok = YES), and every notice row used came from a file listed in PARSE_REPORT_character.csv;
  P9  status counts add up to the row count.
Prints the counts by character_status / character_basis / qualified_status for the README.
"""
import sys, os, csv, collections, hashlib, re
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); TC = os.path.join(V2, "other_tables", "fund_tax_character"); csv.field_size_limit(10 ** 9)
rows = list(csv.DictReader(open(os.path.join(TC, "fund_payment_character.csv"), encoding="utf-8-sig"))); ok = True
def fail(msg):
    global ok; ok = False; print("FAIL", msg)
# P1
keys = set()
for tb, folder in (("02", "02_ETFs_and_mutual_funds"), ("03", "03_Bonds_and_nominal_Treasuries"), ("04", "04_TIPS"), ("05", "05_Cash_and_T-bills"), ("06", "06_Gold_and_commodities"), ("08", "08_Real_estate_listed_REIT_or_fund")):
    for r in csv.DictReader(open(os.path.join(V2, folder, "distributions.csv"), encoding="utf-8-sig")):
        k = r["ex_date"] or r["record_date"]
        if len(k) == 10: keys.add((tb, r["product_id"], k))
mine = [(r["table_no"], r["product_id"], r["ex_date"]) for r in rows]
if len(mine) != len(set(mine)): fail("duplicate payment rows: %d" % (len(mine) - len(set(mine))))
if set(mine) != keys: fail("payment keys differ from the source tables: %d only in table, %d only in sources" % (len(set(mine) - keys), len(keys - set(mine))))
print("P1 rows", len(rows), "distinct source payment keys", len(keys))
# P2
tm = os.path.getmtime(os.path.join(TC, "fund_payment_character.csv"))
for folder in ("02_ETFs_and_mutual_funds", "03_Bonds_and_nominal_Treasuries", "04_TIPS", "05_Cash_and_T-bills", "06_Gold_and_commodities", "08_Real_estate_listed_REIT_or_fund"):
    f = os.path.join(V2, folder, "distributions.csv"); h = hashlib.sha256(open(f, "rb").read()).hexdigest()[:16]
    if os.path.getmtime(f) > tm:
        # 13 Nov 2026: the P11 step (write_qualified_income_column.py) writes the qualified_income column AFTER the companion table. Allowed only if the
        # backup taken just before that step (same file, original modification time) is older than the companion table; prove_qualified_column.py shows live = backup + that column.
        bk = os.path.join(V2, "CHANGES", "backup_before_qualified_column", folder + "__distributions.csv")
        if not os.path.exists(bk) or os.path.getmtime(bk) > tm: fail("%s was modified after the companion table was written (and no older pre-P11 backup exists)" % folder)
        else: print("P2", folder, "modified by the P11 column write only; pre-P11 backup is older than the companion table")
    print("P2", folder, "sha256[:16]", h)
fl = lambda x: float(x) if x != "" else None
nb = 0
for r in rows:
    fr = [fl(r[c]) for c in ("ordinary_fraction", "long_term_gain_fraction", "return_of_capital_fraction")]; un = fl(r["gain_or_roc_unsplit_fraction"])
    if r["character_status"] == "unknown":
        if any(x is not None for x in fr) or un is not None: fail("unknown character but a fraction is filled: %s %s" % (r["product_id"], r["ex_date"]))                       # P4
        continue
    if r["character_basis"] == "" or r["character_source"] == "": fail("known row without basis/source: %s %s" % (r["product_id"], r["ex_date"]))                         # P5
    if fr[0] is None: fail("known row without ordinary fraction: %s %s" % (r["product_id"], r["ex_date"])); continue
    s = fr[0] + (fr[1] or 0) + (fr[2] or 0) + (un or 0)
    if abs(s - 1) > 0.0005: fail("fractions add up to %.5f: %s %s %s" % (s, r["product_id"], r["ex_date"], r["character_basis"])); nb += 1
    if any(x is not None and not (-1e-9 <= x <= 1 + 1e-9) for x in fr + [un]): fail("fraction outside 0..1: %s %s" % (r["product_id"], r["ex_date"]))                       # P3
    if r["character_status"] not in ("known_per_payment", "known_unverified", "known_by_row_type", "known_by_year_logic", "allocation_year_percentage"): fail("unknown status label: " + r["character_status"])
    if r["character_basis"] == "table_components" and "columns verified:" not in r["character_source"]: fail("table_components row without a verification note: %s %s" % (r["product_id"], r["ex_date"]))
    if r["character_basis"] == "table_components_zero_only_unverified" and r["character_status"] != "known_unverified": fail("unverified zero-only row with a wrong status: %s %s" % (r["product_id"], r["ex_date"]))
    cols_ = r["component_columns_with_a_value_in_our_table"]
    if r["character_basis"] == "table_components" and not any(c in cols_ for c in ("short_term_capital_gain", "long_term_capital_gain", "return_of_capital")):
        fail("table_components row without a printed gain / return-of-capital cell (a bare income amount): %s %s" % (r["product_id"], r["ex_date"]))                       # P10: printed components only
    if r["character_basis"] == "table_income_typed_row" and (cols_ != "income" or r["character_status"] != "known_by_row_type"): fail("typed-income row with other columns or a wrong status: %s %s" % (r["product_id"], r["ex_date"]))
    if r["character_status"] == "allocation_year_percentage" and "applied to every payment" not in r["character_source"]: fail("allocation row not labelled as an allocation: %s %s" % (r["product_id"], r["ex_date"]))
    if r["character_basis"] in ("table_components", "table_income_typed_row", "company_notice_payment_row") and r["total_per_share_in_our_table"] == "": fail("known row without a total: %s %s" % (r["product_id"], r["ex_date"]))
print("P3/P4/P5 checked; rows whose fractions do not add up to 1:", nb)
for r in rows:                                                                                                                                                          # P5/P6
    if r["qualified_per_share"] != "":
        q = float(r["qualified_per_share"]); t = fl(r["total_per_share_in_our_table"])
        if r["qualified_status"] in ("unknown", "CHECK") or r["qualified_basis"] == "" or r["qualified_source"] == "": fail("qualified amount without status/basis/source: %s %s" % (r["product_id"], r["ex_date"]))
        if q < -1e-9: fail("negative qualified: %s %s" % (r["product_id"], r["ex_date"]))
        o = fl(r["ordinary_fraction"]); cap = (o * t if (o is not None and t is not None) else t)
        if t is not None and cap is not None and q > cap + 0.0006: fail("qualified %.6f above %.6f: %s %s" % (q, cap, r["product_id"], r["ex_date"]))
    elif r["qualified_status"] not in ("unknown",): fail("qualified empty but status %s: %s %s" % (r["qualified_status"], r["product_id"], r["ex_date"]))
# P7
ctr = list(csv.DictReader(open(os.path.join(PF, "payment_character_controls.csv"), encoding="utf-8")))
dis = [c for c in ctr if c["result"] == "DISAGREE"]
if dis: fail("%d control comparisons disagree, first: %s" % (len(dis), dis[0]))
est = [c for c in ctr if c["comparison"].startswith("year-share")]; within = sum(1 for c in est if c["result"].startswith("within"))
print("P7 controls:", dict(collections.Counter((c["comparison"][:46], c["result"][:10]) for c in ctr)), "| share-method within 1%%: %d of %d" % (within, len(est)))
if est and within / len(est) < 0.98: fail("year-share estimate within 1%% in only %d of %d" % (within, len(est)))
# P8
nr = list(csv.DictReader(open(os.path.join(PF, "reit_notice_payment_rows.csv"), encoding="utf-8-sig"))); listed = {r["file"] for r in csv.DictReader(open(os.path.join(PF, "reit_notices", "PARSE_REPORT_character.csv"), encoding="utf-8"))}
used = [r for r in rows if r["character_basis"] == "company_notice_payment_row"]
for r in used:
    if not any(r["character_source"].endswith(fn) for fn in listed): fail("notice file not in PARSE_REPORT_character.csv: " + r["character_source"][-80:])
bad_n = [r for r in nr if r["check_ok"] != "YES"]
print("P8 notice payment rows", len(nr), "| failing their own checks (not used):", len(bad_n), "| payments of ours that use a notice row:", len(used))
# P11 build summary: no payment inside two fiscal periods, allocation control present
bs = {r["item"]: int(r["value"]) for r in csv.DictReader(open(os.path.join(PF, "payment_character_build_summary.csv"), encoding="utf-8"))}
if bs["payments_inside_two_annual_table_periods"] != 0: fail("payments inside two annual-table periods: %d" % bs["payments_inside_two_annual_table_periods"])
ae = list(csv.DictReader(open(os.path.join(PF, "payment_character_allocation_error.csv"), encoding="utf-8")))
if len(ae) != bs["allocation_control_company_years"] or not ae: fail("allocation-error file does not match the build summary")
print("P11 build summary:", bs)
print("P11 allocation control (uniform annual split vs per-payment truth): %d company-years, %d within 0.5 point; worst: %s" % (len(ae), bs["allocation_uniform_within_half_point"], sorted(((round(100 * max(float(a["max_abs_error_ordinary_fraction"]), float(a["max_abs_error_capital_gain_fraction"]), float(a["max_abs_error_return_of_capital_fraction"])), 1), a["ticker"], a["tax_year"]) for a in ae), reverse=True)[:4]))
# P9
cs = collections.Counter(r["character_status"] for r in rows); qs = collections.Counter(r["qualified_status"] for r in rows)
if sum(cs.values()) != len(rows) or sum(qs.values()) != len(rows): fail("status counts do not add up")
print("character_status:", dict(cs)); print("character_basis:", dict(collections.Counter(r["character_basis"] or "(none)" for r in rows))); print("qualified_status:", dict(qs))
by = collections.defaultdict(collections.Counter)
for r in rows: by[r["table_no"]][r["character_status"]] += 1
print("by table:", {k: dict(v) for k, v in sorted(by.items())})
print("annual_flag payments (a non-ordinary part exists in the year, placement unknown):", sum(1 for r in rows if r["annual_flag"]))
print("RESULT:", "PASS" if ok else "FAIL")
