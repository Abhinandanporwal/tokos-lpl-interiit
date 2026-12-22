"""Freeze the 2026 IRMAA bands (Part B full coverage and Part D) from our final tax package into reference/irmaa_2026.csv (17 Nov 2026, the user: 'IRMAA as an info line outside the total').

    python tools/freeze_irmaa.py PATH_TO/TAX_DATA_FINAL/tax/ENGINE/current_values.csv

Reads the `recommended` HLT-01 rows of tax year 2026 (tier 1): for single and married-joint filers and for married-separate filers who lived with the spouse, per MAGI band: the monthly
income-related adjustment of Part B (full coverage) and of Part D, and the band's lower bound (exclusive 'greater than', or inclusive for the top band). Writes
reference/irmaa_2026.csv: coverage, filing_status, band, lower, lower_inclusive, monthly_adjustment, row_ids. Run on the laptop (one CSV in, one small CSV out)."""
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "reference", "irmaa_2026.csv"))


def main(path):
    rows = [r for r in csv.DictReader(open(path, encoding="utf-8-sig", newline="")) if r["recommended"] == "1" and r["topic_id"] == "HLT-01" and r["tax_year"] == "2026"]
    table = {}
    for r in rows:
        p, cond = r["param"], r["condition"] or ""
        m = re.search(r"MAGI band row (\d+)", cond)
        if not m:
            continue
        band = int(m.group(1))
        if p == "irmaa_partb_income_related_adjustment" and "Part B full coverage" in cond:
            cov, key = "B", "adj"
        elif p == "irmaa_partd_income_related_adjustment":
            cov, key = "D", "adj"
        elif p == "irmaa_partb_magi_lower_bound" and "Part B full coverage" in cond:
            cov, key = "B", "lower"
        elif p == "irmaa_partd_magi_lower_bound":
            cov, key = "D", "lower"
        else:
            continue
        fs = r["filing_status"]
        if fs not in ("single", "mfj", "mfs"):
            continue
        d = table.setdefault((cov, fs, band), {"ids": []})
        d[key] = float(r["value"])
        if key == "lower":
            d["inclusive"] = "inclusive" in cond.lower() and "greater than or equal" in cond.lower()
        d["ids"].append(r["row_id"])
    out = []
    for (cov, fs, band), d in sorted(table.items()):
        if "adj" not in d:
            continue
        out.append([cov, fs, band, d.get("lower", 0.0 if band == 1 else ""), int(bool(d.get("inclusive"))), d["adj"], "|".join(d["ids"])])
    bad = [o for o in out if o[3] == ""]
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["coverage", "filing_status", "band", "lower", "lower_inclusive", "monthly_adjustment", "row_ids"])
        w.writerows(out)
    print("written %d band rows -> %s | bands without a lower bound: %d" % (len(out), OUT, len(bad)))
    for cov in ("B", "D"):
        for fs in ("single", "mfj", "mfs"):
            print(cov, fs, [(o[2], o[3], o[5]) for o in out if o[0] == cov and o[1] == fs])


if __name__ == "__main__":
    main(sys.argv[1])
