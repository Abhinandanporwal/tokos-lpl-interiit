"""Compare the engine's frozen FEDERAL tax parameters (reference/tax_params_2026.csv) with the final tax bundle (TAX_DATA_FINAL/tax/ENGINE/current_values.csv, the `recommended` 2026 rows).
    python tools/compare_tax_bundle.py <path to current_values.csv>
Prints every federal parameter the engine uses, the value in the bundle (row id, tier) and whether they agree. Nothing is written. Run it again whenever the bundle changes."""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "..", "reference", "tax_params_2026.csv")
FS = ("single", "mfj", "mfs", "hoh", "qss")


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main(path):
    cv = [r for r in csv.DictReader(open(path, encoding="utf-8-sig", newline="")) if r["jurisdiction"] == "FED" and r["tax_year"] == "2026" and r["recommended"] == "1"]
    ref = list(csv.DictReader(open(REF, encoding="utf-8", newline="")))
    by = {}
    for r in cv:
        by.setdefault(r["param"], []).append(r)
    bad = ok = 0

    def say(good, text):
        nonlocal bad, ok
        ok += good
        bad += (not good)
        print(("   ok   " if good else " DIFFER ") + text)

    print("== ordinary brackets (every upper bound and rate of the engine against the bundle's rows of that filing status)")
    for fs in FS:
        mine = sorted([r for r in ref if r["kind"] == "fed_bracket" and r["filing_status"] == fs], key=lambda r: int(r["idx"]))
        ups = {(x["filing_status"], f(x["value"])) for x in by.get("bracket_upper", [])} | {(x["filing_status"], f(x["value"])) for x in by.get("bracket_lower", [])}
        rates = {(x["filing_status"], round(f(x["value"]), 4)) for x in by.get("bracket_rate", [])}
        for r in mine:
            up = f(r["upper"])
            if up is not None:
                say((fs, up) in ups, "%s bracket top %.0f" % (fs, up))
            say((fs, round(f(r["rate"]), 4)) in rates, "%s rate %.2f" % (fs, f(r["rate"])))
    print("== standard deduction")
    names = {"single": "standard_deduction_single", "mfj": "standard_deduction_married_filing_jointly", "mfs": "standard_deduction_married_filing_separately", "hoh": "standard_deduction_head_of_household"}
    for r in [x for x in ref if x["kind"] == "fed_std_ded"]:
        rows = by.get(names.get(r["filing_status"], "standard_deduction"), []) if r["filing_status"] in names else [x for x in by.get("standard_deduction", []) if x["filing_status"] == "qss"]
        v = f(r["value"])
        say(any(f(x["value"]) == v for x in rows), "%s standard deduction %.0f (bundle: %s)" % (r["filing_status"], v, [(x["row_id"], "t" + x["tier"], x["value"]) for x in rows][:2]))
    print("== long-term gain stack (0% / 15% ceilings)")
    z, fi = by.get("ltcg_zero_rate_max_taxable_income", []), by.get("ltcg_fifteen_rate_max_taxable_income", [])
    for r in [x for x in ref if x["kind"] == "fed_ltcg"]:
        fs = r["filing_status"]
        say(any(x["filing_status"] == fs and f(x["value"]) == f(r["lower"]) for x in z), "%s 0%% ceiling %.0f" % (fs, f(r["lower"])))
        say(any(x["filing_status"] == fs and f(x["value"]) == f(r["upper"]) for x in fi), "%s 15%% ceiling %.0f" % (fs, f(r["upper"])))
    print("== net investment income tax")
    th = by.get("niit_threshold", [])
    for r in [x for x in ref if x["kind"] == "fed_niit"]:
        fs = r["filing_status"]
        rows = [x for x in th if x["filing_status"] == fs] or ([x for x in th if x["filing_status"] == "mfj"] if fs == "qss" else [])
        say(any(f(x["value"]) == f(r["value"]) for x in rows), "%s threshold %.0f (bundle: %s)" % (fs, f(r["value"]), [(x["row_id"], "t" + x["tier"], x["value"]) for x in rows][:2]))
    print("== Social Security taxability bases")
    lo = {"single": "ss_lower_single", "mfj": "ss_lower_married_filing_jointly", "mfs": "ss_lower_married_filing_separately", "hoh": "ss_lower_head_of_household"}
    hi = {"single": "ss_upper_single", "mfj": "ss_upper_married_filing_jointly", "mfs": "ss_upper_married_filing_separately", "hoh": "ss_upper_head_of_household"}
    for r in [x for x in ref if x["kind"] == "fed_ss"]:
        fs = r["filing_status"]
        if fs not in lo:
            continue
        a = [f(x["value"]) for x in by.get(lo[fs], [])]
        b = [f(x["value"]) for x in by.get(hi[fs], [])]
        say(f(r["lower"]) in a and f(r["upper"]) in b, "%s base %.0f / adjusted base %.0f (bundle: %s / %s)" % (fs, f(r["lower"]), f(r["upper"]), a, b))
    print("== constants")
    for r in [x for x in ref if x["kind"] == "fed_const"]:
        p = r["param"]
        want = f(r["value"])
        rows = by.get(p, [])
        say(any(f(x["value"]) == want for x in rows) if rows else None, "%s %s = %s (bundle rows: %s)" % (p, r["filing_status"], r["value"], [(x["filing_status"], x["value"]) for x in rows][:4])) if rows else print(" NO ROW  %s %s = %s (not in the bundle under this name)" % (p, r["filing_status"], r["value"]))
    print("\nagree %d, differ %d" % (ok, bad))


if __name__ == "__main__":
    main(sys.argv[1])
