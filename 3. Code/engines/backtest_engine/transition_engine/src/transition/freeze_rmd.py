"""Freeze the IRS Uniform Lifetime Table (Pub. 590-B Table III) from TAX_DATA_STANDARD/tables/rmd_tables.csv into reference/rmd_uniform_lifetime.csv.
Two sources in that table: the loop edition (2025, ages 72-120, 'uniform_lifetime_denominator') and the tax team's 2026 rows (ages 72-100, 'uniform_lifetime_table').
Both are kept and cross-checked age by age; the output records whether they agree. Run: python freeze_rmd.py <path to TAX_DATA_STANDARD.zip>
Only the Uniform Lifetime Table is frozen. The joint-life table (spouse sole beneficiary and more than 10 years younger) is NOT used: the beneficiary is not in the CI (limitation)."""
import csv
import io
import os
import re
import sys
import zipfile

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "rmd_uniform_lifetime.csv")


def main(zip_path):
    z = zipfile.ZipFile(zip_path)
    rows = list(csv.DictReader(io.StringIO(z.read("TAX_DATA_STANDARD/tables/rmd_tables.csv").decode("utf-8-sig"))))
    loop, team = {}, {}
    for r in rows:
        if r["param"] == "uniform_lifetime_denominator":
            m = re.search(r"age (\d+)\s*$", r["condition"])
            loop[int(m.group(1))] = float(r["value_num"])
        elif r["param"] == "uniform_lifetime_table":
            team[int(r["condition"].split()[-1])] = float(r["value_num"])
    ages = sorted(set(loop) | set(team))
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["age", "divisor", "source", "cross_check"])
        for a in ages:
            if a in loop and a in team:
                chk = "agree" if abs(loop[a] - team[a]) < 1e-9 else "DISAGREE loop=%s team=%s" % (loop[a], team[a])
            else:
                chk = "single_source"
            v = loop.get(a, team.get(a))
            w.writerow([a, v, "loop_2025+tax_team_2026" if (a in loop and a in team) else ("loop_2025" if a in loop else "tax_team_2026"), chk])
    bad = [a for a in ages if a in loop and a in team and abs(loop[a] - team[a]) > 1e-9]
    print("ages %d-%d, %d rows, disagreements: %s" % (ages[0], ages[-1], len(ages), bad))


if __name__ == "__main__":
    main(sys.argv[1])
