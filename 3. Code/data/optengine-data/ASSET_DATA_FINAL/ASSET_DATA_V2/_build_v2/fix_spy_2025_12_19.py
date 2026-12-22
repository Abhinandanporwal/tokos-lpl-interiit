"""Correction of 13 Nov 2026 (found by the final review): SPY 2025-12-19.

Cause: the SPY December payments are printed by one source on three rows (Dividend, Short-term capital gain, Long-term capital gain); the gain rows carry total 0.
build_payment_character.py took the total of the first row after sorting (a gain row, 0), so the companion table says total 0.000000 and qualified 0.000000, although the
issuer's own per-payment figure (State Street ICI 2025 file, Box 1b 1.993368 of Box 1a 1.993368) says the whole payment is qualified.
Fix, for this one payment only: companion row total_per_share_in_our_table = 1.993368, qualified_per_share = 1.993368, note added; every live row of that payment that was
written with qualified_income 0.000000 gets 1.993368. Backups in CHANGES/backup_before_spy_fix/.
The five other SPY December payments (2020-2024) have the same total-0 flaw but are 'unknown' in the companion table (EMPTY in the distribution tables): left empty, listed in the limitations file.

  python -I fix_spy_2025_12_19.py <ASSET_DATA_V2>
"""
import csv, os, sys, shutil
csv.field_size_limit(10 ** 9)
V2 = sys.argv[1]; KEY = ("02", "SPY", "2025-12-19"); Q = "1.993368"
BK = os.path.join(V2, "CHANGES", "backup_before_spy_fix"); os.makedirs(BK, exist_ok=True)
# companion table
cp = os.path.join(V2, "other_tables", "fund_tax_character", "fund_payment_character.csv")
raw = open(cp, "rb").read(); nl = "\r\n" if b"\r\n" in raw[:200000] else "\n"
with open(cp, encoding="utf-8-sig", newline="") as fh:
    rd = csv.DictReader(fh); cols = list(rd.fieldnames); rows = list(rd)
hit = [r for r in rows if (r["table_no"], r["product_id"], r["ex_date"]) == KEY]
if len(hit) != 1: raise SystemExit("companion row not found exactly once")
r = hit[0]
if r["qualified_per_share"] != "0.000000" or r["total_per_share_in_our_table"] != "0.000000": raise SystemExit("already fixed or unexpected values")
shutil.copy2(cp, os.path.join(BK, "fund_payment_character.csv"))
r["total_per_share_in_our_table"] = Q; r["qualified_per_share"] = Q
r["notes"] = (r["notes"] + "; " if r["notes"] else "") + "corrected 13 Nov: the table had total 0 and qualified 0 (a capital-gain row with total 0 was read as the payment total); the issuer's Box 1b = Box 1a = 1.993368"
with open(cp, "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=cols, lineterminator=nl); w.writeheader(); w.writerows(rows)
print("companion table corrected")
# live distribution table
dp = os.path.join(V2, "02_ETFs_and_mutual_funds", "distributions.csv")
raw = open(dp, "rb").read(); nl = "\r\n" if b"\r\n" in raw[:200000] else "\n"
with open(dp, encoding="utf-8-sig", newline="") as fh:
    rd = csv.DictReader(fh); cols = list(rd.fieldnames); rows = list(rd)
n = 0
for r in rows:
    if r["product_id"] == "SPY" and (r["ex_date"] or r["record_date"]) == KEY[2] and r["qualified_income"] == "0.000000" and r["qualified_income_status"] == "per_payment_issuer":
        r["qualified_income"] = Q; n += 1
if n < 1: raise SystemExit("no live row to correct")
shutil.copy2(dp, os.path.join(BK, "02_ETFs_and_mutual_funds__distributions.csv"))
with open(dp, "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=cols, lineterminator=nl); w.writeheader(); w.writerows(rows)
print("live rows corrected:", n)
