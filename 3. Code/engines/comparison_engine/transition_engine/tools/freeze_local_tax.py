"""Freeze the LOCAL income taxes that apply to the income a transition creates (gains, conversions, distributions) from our final tax package into reference/local_tax_2026.csv
(17 Nov 2026, the user: 'optional locality input').

    python tools/freeze_local_tax.py PATH_TO/TAX_DATA_FINAL/tax/ENGINE/current_values.csv

What goes in (only what the package states completely; the rest is left out and the engine flags it):
  county_flat   Indiana: the 92 county income-tax rates (LOC-01 `county_income_tax_rate`, 2026, tier 1), on the Indiana tax base.
                Maryland: the county rates the package states as one flat rate (`local_income_tax_rate`, 2025, tier 3); a county the package describes as PROGRESSIVE is left out.
  nyc           New York City resident tax: first bracket 3.078% up to the first upper bound, the top bracket 3.876% from its lower bound with its base tax (tier 3, 2025). The package lacks the middle
                bracket's 3.819% rate, so between the two the engine interpolates between the base taxes and flags it.
  surcharge     Yonkers resident surcharge, 16.75% of the New York State tax.
The columns are the same for every kind: kind,locality,filing_status,lower,upper,rate,base_tax,year,tier,fact_ids,note. Run on the laptop: it reads one CSV and writes one small one."""
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "reference", "local_tax_2026.csv"))


def main(path):
    rows = [r for r in csv.DictReader(open(path, encoding="utf-8-sig", newline="")) if r["recommended"] == "1" and r["topic_id"] == "LOC-01"]
    out = []
    # Indiana counties
    for r in rows:
        if r["jurisdiction"].startswith("IN:") and r["param"] == "county_income_tax_rate" and r["tax_year"] == "2026":
            out.append(["county_flat", r["jurisdiction"], "all", "", "", float(r["value"]), "", r["tax_year"], r["tier"], r["row_id"], "Indiana county income tax, resident rate on the Indiana tax base (county AGI tax)"])
    # Maryland counties: a flat rate only
    for r in rows:
        if r["jurisdiction"].startswith("MD:") and r["param"] == "local_income_tax_rate":
            cond = (r["condition"] or "").lower()
            if "progressive" in cond or "bracket" in cond:
                print("MD left out (progressive):", r["jurisdiction"], r["value"])
                continue
            out.append(["county_flat", r["jurisdiction"], "all", "", "", float(r["value"]), "", r["tax_year"], r["tier"], r["row_id"], "Maryland county income tax on Maryland taxable net income; %s" % (r["condition"] or "")[:120]])
    # New York City
    nyc = [r for r in rows if r["jurisdiction"] == "NY:New York City"]
    groups = {"single": ["single", "mfs"], "mfj": ["mfj", "qss"], "hoh": ["hoh"]}
    for g, fss in groups.items():
        def pick(param, which=None):
            xs = sorted([r for r in nyc if r["param"] == param and r["filing_status"] == g and r["tier"] == "3"], key=lambda r: float(r["value"]))
            return xs
        rates = pick("nyc_bracket_rate")
        lowers = pick("nyc_bracket_lower")
        uppers = pick("nyc_bracket_upper")
        bases = pick("nyc_bracket_base_tax")
        if len(rates) < 3 or len(lowers) < 2 or not uppers or len(bases) < 2:
            print("NYC group", g, "incomplete:", len(rates), len(lowers), len(uppers), len(bases))
            continue
        r1, r_top = float(rates[0]["value"]), float(rates[-1]["value"])
        upper1, lower_top = float(uppers[0]["value"]), float(lowers[-1]["value"])
        base2, base_top = float(bases[0]["value"]), float(bases[-1]["value"])
        ids = "|".join(r["row_id"] for r in (rates[0], rates[-1], uppers[0], lowers[-1], bases[0], bases[-1]))
        for fs in fss:
            out.append(["nyc", "NY:New York City", fs, 0.0, upper1, r1, 0.0, "2025", "3", ids, "first bracket, resident, on the New York taxable income"])
            out.append(["nyc", "NY:New York City", fs, upper1, lower_top, "", base2, "2025", "3", ids, "middle bracket: the package lacks its rate; interpolated between base_tax at the first upper bound and base_tax at the top lower bound; value in base_tax = tax at the first upper bound, rate column empty; the tax at lower_top is in the next row"])
            out.append(["nyc", "NY:New York City", fs, lower_top, "", r_top, base_top, "2025", "3", ids, "top bracket: base tax + rate x (income - lower)"])
    # Yonkers surcharge
    for r in rows:
        if r["jurisdiction"] == "NY:Yonkers" and r["param"] == "yonkers_resident_surcharge_rate":
            out.append(["surcharge", "NY:Yonkers", "all", "", "", float(r["value"]), "", r["tax_year"], r["tier"], r["row_id"], "Yonkers resident surcharge: a share of the New York State tax"])
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["kind", "locality", "filing_status", "lower", "upper", "rate", "base_tax", "year", "tier", "fact_ids", "note"])
        w.writerows(out)
    kinds = {}
    for o in out:
        kinds[o[0]] = kinds.get(o[0], 0) + 1
    print("written %d rows: %s -> %s" % (len(out), kinds, OUT))


if __name__ == "__main__":
    main(sys.argv[1])
