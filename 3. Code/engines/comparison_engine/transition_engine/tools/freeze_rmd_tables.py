"""Freeze the two life-expectancy tables of the RMD rules from our final tax package into reference/ (17 Nov 2026, the user: 'joint-life RMD' and 'inherited-IRA RMD').

    python tools/freeze_rmd_tables.py PATH_TO/TAX_DATA_FINAL/tax/ENGINE/current_values.csv

Reads the `recommended` RET-02 rows: single_life_expectancy_age_N (26 CFR 1.401(a)(9)-9, Table 1: 121 ages) and joint_last_survivor_expectancy_ages_A_B (Table 3: the Joint and Last Survivor
table, first age = row, second age = column). Writes reference/rmd_single_life.csv (age, expectancy, row_id) and reference/rmd_joint_life.csv (age_a, age_b, expectancy, row_id). The joint table is
symmetric (checked here); the pairs the package lacks are filled from the mirrored pair and said so in the output. Run on the laptop: it only reads one CSV and writes two small ones."""
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.abspath(os.path.join(HERE, "..", "reference"))


def main(path):
    single, joint = {}, {}
    for r in csv.DictReader(open(path, encoding="utf-8-sig", newline="")):
        if r["recommended"] != "1" or r["topic_id"] != "RET-02":
            continue
        m = re.fullmatch(r"single_life_expectancy_age_(\d+)", r["param"])
        if m:
            single[int(m.group(1))] = (float(r["value"]), r["row_id"])
            continue
        m = re.fullmatch(r"joint_last_survivor_expectancy_ages_(\d+)_(\d+)", r["param"])
        if m:
            joint[(int(m.group(1)), int(m.group(2)))] = (float(r["value"]), r["row_id"])
    asym = [(a, b) for (a, b), (v, _) in joint.items() if (b, a) in joint and abs(joint[(b, a)][0] - v) > 1e-9]
    missing = [(a, b) for a in range(121) for b in range(121) if (a, b) not in joint]
    filled = [(a, b) for (a, b) in missing if (b, a) in joint]
    print("single life ages: %d | joint pairs: %d | asymmetric pairs: %d | missing pairs: %d (mirror available for %d)" % (len(single), len(joint), len(asym), len(missing), len(filled)))
    with open(os.path.join(REF, "rmd_single_life.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["age", "expectancy", "row_id"])
        for a in sorted(single):
            w.writerow([a, single[a][0], single[a][1]])
    with open(os.path.join(REF, "rmd_joint_life.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["age_a", "age_b", "expectancy", "row_id"])
        for (a, b) in sorted(joint):
            w.writerow([a, b, joint[(a, b)][0], joint[(a, b)][1]])
        for (a, b) in filled:
            w.writerow([a, b, joint[(b, a)][0], "mirror of %d_%d" % (b, a)])
    print("missing pairs without a mirror (not written):", [p for p in missing if p not in filled][:12])
    print("written:", os.path.join(REF, "rmd_single_life.csv"), os.path.join(REF, "rmd_joint_life.csv"))


if __name__ == "__main__":
    main(sys.argv[1])
