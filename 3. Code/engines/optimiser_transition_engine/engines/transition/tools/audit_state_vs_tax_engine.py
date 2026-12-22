"""CHECK of this engine's STATE tax against the team's state resident calculator (tax_person3), on the same incomes.   python tools/audit_state_vs_tax_engine.py PATH_TO_annual_tax_engine [N_PER_STATE=12] [SEED=1]

Ours (`taxmodel`): state taxable income = federal taxable income (AGI less the FEDERAL standard deduction), capital gains taxed as ordinary income, no state deductions, exemptions or credits (a stated
simplification, docs/04). Theirs (`calculate_state_resident_v1`, 2026): starting income = federal AGI, the STATE's own standard deduction and exemptions, schedule per filing status. Same marginal
construction (random dependents 0-3 and 0-2 people aged 65+): tax(baseline + events) - tax(baseline). Single and married-joint, wages + qualified dividends as the baseline, a gain / ordinary add-on as the events. Social Security and the federal
income tax deduction (a few states) are NOT modelled on either side here. Writes results/audit_state_vs_tax_engine.csv and prints per-state medians."""
import collections
import csv
import os
import random
import statistics
import sys
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
warnings.filterwarnings("ignore")
from transition.taxmodel import Baseline, Events, TaxParams, marginal  # noqa: E402

TP = TaxParams()
FED_TI_STATES = ("CO", "IA", "ND", "SC")


def facts(state, fs, agi, n_dep=0, n65=0):
    return {"schema_version": "state_resident_facts_v1", "state": state, "filing_status": fs, "starting_income": "%.2f" % agi, "federal_agi": "%.2f" % agi, "additions": "0", "subtractions": "0",
            "deduction_method": "standard", "itemized_deduction": "0", "personal_exemptions": 1, "dependent_exemptions": n_dep, "age65_or_blind_count": n65,
            "federal_income_tax_paid": "0", "allowed_nonrefundable_credits": "0", "full_year_resident": True, "eligibility_established": True, "adjustments_complete": True, "credits_complete": True,
            "source_id": "s"}


def net_gain(st, lt, limit=3000.0):
    if st >= 0 and lt >= 0:
        return st, lt, 0.0
    if st < 0 <= lt:
        e = lt + st
        return (0.0, e, 0.0) if e >= 0 else (0.0, 0.0, e)
    if st >= 0 > lt:
        e = st + lt
        return (e, 0.0, 0.0) if e >= 0 else (0.0, 0.0, e)
    return 0.0, 0.0, st + lt


def main():
    root = os.path.abspath(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    sys.path.insert(0, root)
    cwd = os.getcwd()
    os.chdir(root)
    from annual_tax.engine import AnnualTaxEngine
    e = AnnualTaxEngine()
    rng = random.Random(seed)
    rows = []
    states = "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
    for stt in states:
        for fs in ("single", "mfj"):
            for i in range(n):
                wages = round(rng.choice([30000, 80000, 150000, 300000]) * rng.uniform(0.7, 1.3), 2)
                lt = round(rng.choice([0, rng.uniform(5000, 150000), rng.uniform(-8000, 0)]), 2)
                ordinary = round(rng.choice([0, rng.uniform(5000, 90000)]), 2)
                st_g = round(rng.choice([0, rng.uniform(0, 20000)]), 2)
                n_dep, n65 = rng.choice([0, 0, 1, 3]), rng.choice([0, 0, 1, 2 if fs == "mfj" else 1])
                b = Baseline(fs=fs, state=stt, age=45.0, ordinary=wages, pref=0.0, nii=0.0, deduction=TP.std[fs], dependents=n_dep, n65=n65)
                ours = marginal(TP, b, Events(st=st_g, lt=lt, ordinary=ordinary))["state"]
                s_e, l_e, loss = net_gain(st_g, lt)
                agi1 = wages + ordinary + s_e + l_e - (min(-loss, 3000.0) if loss < 0 else 0.0)
                row = {"state": stt, "fs": fs, "n_dep": n_dep, "n65": n65, "wages": wages, "events_agi_increase": round(agi1 - wages, 2), "ours_state": round(ours, 2)}
                try:
                    f0, f1 = facts(stt, fs, wages, n_dep, n65), facts(stt, fs, agi1, n_dep, n65)
                    if stt in FED_TI_STATES:                      # 17 Nov 2026 (D135): these states start from the FEDERAL TAXABLE INCOME, which is what the tax engine expects as `starting_income` for them
                        f0["starting_income"] = "%.2f" % max(0.0, wages - TP.std[fs])
                        f1["starting_income"] = "%.2f" % max(0.0, agi1 - TP.std[fs])
                    r0, r1 = e.calculate_state_resident_v1(f0), e.calculate_state_resident_v1(f1)
                    amt = lambda r: r.get("income_tax_after_credits")
                    if r1.get("status") in ("needs_input", "unsupported") or amt(r1) is None or amt(r0) is None:
                        row.update(status=r1.get("status", "?"), why=";".join(map(str, r1.get("issues", [])))[:120])
                    else:
                        t = float(amt(r1)) - float(amt(r0))
                        row.update(status="ok", theirs_state=round(t, 2), diff=round(ours - t, 2))
                except Exception as ex:
                    row.update(status="error", why="%s: %s" % (type(ex).__name__, str(ex)[:120]))
                rows.append(row)
    os.chdir(cwd)
    out = os.path.join(HERE, "..", "results", "audit_state_vs_tax_engine.csv")
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, sorted({k for r in rows for k in r}))
        w.writeheader()
        w.writerows(rows)
    c = collections.Counter(r["status"] for r in rows)
    print("%d scenarios: %s" % (len(rows), dict(c)))
    ok = [r for r in rows if r["status"] == "ok"]
    by = collections.defaultdict(list)
    for r in ok:
        by[r["state"]].append(r)
    print("state | compared | median(ours - theirs) | max |diff|  (marginal state tax of the events, dollars)")
    for stt in sorted(by, key=lambda s: -max(abs(r["diff"]) for r in by[s]))[:60]:
        v = by[stt]
        print("  %s %3d  median %9.2f  max %9.2f" % (stt, len(v), statistics.median(r["diff"] for r in v), max(abs(r["diff"]) for r in v)))
    tot_o, tot_t = sum(r["ours_state"] for r in ok), sum(r["theirs_state"] for r in ok)
    print("sum over compared rows: ours %.0f, theirs %.0f; rows with |diff| <= $1: %d of %d" % (tot_o, tot_t, sum(1 for r in ok if abs(r["diff"]) <= 1), len(ok)))
    for r in [r for r in rows if r["status"] != "ok"][:6]:
        print("  not compared:", r["state"], r["fs"], r["status"], r.get("why"))


if __name__ == "__main__":
    main()
