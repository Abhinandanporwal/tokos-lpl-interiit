"""INDEPENDENT CHECK of this engine's federal tax arithmetic against the team's annual tax engine (branch tax_person3 of the team repo), on the SAME incomes and events.

    python tools/audit_federal_vs_tax_engine.py PATH_TO_annual_tax_engine [N=300] [SEED=1]

PATH_TO_annual_tax_engine = the folder that holds the `annual_tax` package (a sparse checkout is enough: annual_tax, TAX_DATA_STANDARD/tables, TAX_DATA_STANDARD/schemas, TAX_DATA_STANDARD/_build,
CI_PI, Persona). Nothing is imported from it except `annual_tax.engine.AnnualTaxEngine`, nothing is written into it.

What is compared: the MARGINAL federal tax of a set of events on a baseline, ours `taxmodel.marginal` (fed_ordinary + fed_preferential + niit) against theirs
`calculate_annual_federal_v1(baseline + events) - calculate_annual_federal_v1(baseline)` ('bounded_federal_tax'). One filing status, a baseline of wages and qualified dividends, a short- and a
long-term net gain (loss), other ordinary income, a net investment income add-on. NOT compared (not in their annual federal calculation or not mapped here): state tax, the 10% additional
tax, Social Security taxability, AMT, the age-65 deduction. The NIIT inputs (magi, investment income) are passed from OUR definitions, so the NIIT line checks the formula, not the bases.
Writes results/audit_federal_vs_tax_engine.csv and prints the summary."""
import csv
import os
import random
import sys
import warnings
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
warnings.filterwarnings("ignore")
from transition.taxmodel import Baseline, Events, TaxParams, marginal, tax  # noqa: E402

TP = TaxParams()


def net(st, lt, limit):
    """the netting of taxmodel.tax, to get the AGI"""
    if st >= 0 and lt >= 0:
        return st, lt, 0.0
    if st < 0 <= lt:
        lt_e = lt + st
        return (0.0, lt_e, 0.0) if lt_e >= 0 else (0.0, 0.0, lt_e)
    if st >= 0 > lt:
        st_e = st + lt
        return (st_e, 0.0, 0.0) if st_e >= 0 else (0.0, 0.0, st_e)
    return 0.0, 0.0, st + lt


def facts_for(engine, fs, wages, qd, st, lt, ordinary, nii_in, agi, label):
    ev_date = "2026-06-15"
    events = []
    if abs(st) > 1e-9:
        events.append({"event_id": label + "-st", "scope_id": "r", "owner_id": "o", "account_id": "a", "date": ev_date, "character": "short_term", "adjusted_gain": "%.2f" % st, "source_id": "s"})
    if abs(lt) > 1e-9:
        events.append({"event_id": label + "-lt", "scope_id": "r", "owner_id": "o", "account_id": "a", "date": ev_date, "character": "long_term", "adjusted_gain": "%.2f" % lt, "source_id": "s"})
    return {"schema_version": "annual_federal_facts", "event_year": 2026, "selected_policy_id": engine.policy.selected_federal_bundle.identity, "return_scope_id": "r", "filing_status": fs,
            "coverage": {"start_date": "2026-01-01", "end_date": "2026-12-31", "owners": ["o"], "accounts": ["a"], "income_sources": ["earnings", "capital"], "complete": True, "source_id": "c"},
            "wash_status": {"final": True, "pending": False, "coverage_start": "2025-12-01", "coverage_end": "2027-01-31", "source_id": "w"},
            "capital_events": events, "prior_carryovers": {"short": "0", "long": "0", "source_id": "p"},
            "income": {"noncapital_income": "%.2f" % (wages + qd + ordinary), "adjustments": "0", "qualified_dividends": "%.2f" % qd, "scope_supported": True, "source_id": "i"},
            "deduction": {"method": "basic_standard", "eligible": True, "itemized_amount": None, "source_id": "d"},
            "tax_computation": {"rate_schedule_applicable": True, "worksheet_applicable": True, "source_id": "t"},
            "niit": {"applicability": "applies", "magi": "%.2f" % max(agi, 0.0), "investment_income": "%.2f" % max(nii_in, 0.0), "source_id": "n"},
            "credits": {"nonrefundable_eligible": "0", "source_id": "cr"}, "other_taxes": {"pre_credit": "0", "post_credit_excluding_niit": "0", "complete": True, "source_id": "o"}}


def theirs(engine, fs, wages, qd, st, lt, ordinary, nii_extra):
    limit = TP.const.get(("capital_loss_ordinary_offset_limit", fs), 3000.0)
    out = []
    for with_events in (False, True):
        s, l, o, ne = (st, lt, ordinary, nii_extra) if with_events else (0.0, 0.0, 0.0, 0.0)
        st_e, lt_e, loss = net(s, l, limit)
        loss_ded = min(-loss, limit) if loss < 0 else 0.0
        agi = wages + qd + o + st_e + lt_e - loss_ded                      # qd is inside wages+qd (ordinary includes the qualified dividends once)
        nii_in = qd + st_e + lt_e + ne
        res = engine.calculate_annual_federal_v1(facts_for(engine, fs, wages, qd, s, l, o, nii_in, agi, "e" if with_events else "b"))
        out.append(res)
    return out


def main():
    root = os.path.abspath(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    sys.path.insert(0, root)
    cwd = os.getcwd()
    os.chdir(root)                                                         # the engine reads its tables relative to its own folder
    from annual_tax.engine import AnnualTaxEngine
    engine = AnnualTaxEngine()
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        fs = rng.choice(["single", "mfj", "hoh"])
        wages = rng.choice([0, 20000, 60000, 120000, 250000, 450000]) * rng.uniform(0.6, 1.4)
        qd = rng.choice([0, 0, 2000, 15000, 60000])
        if rng.random() < 0.35:                                            # targeted: taxable income within a few thousand dollars of the 0% long-term gain limit or of a bracket top
            tops = [TP.ltcg[fs][0]] + [u for (_, lo_, u, _r) in TP.fed_br[fs] if u]
            wages = max(0.0, rng.choice(tops) + TP.std[fs] - qd + rng.uniform(-6000, 6000))
        st = rng.choice([0, 0, rng.uniform(-8000, 40000), rng.uniform(-100000, 5000)])
        lt = rng.choice([0, rng.uniform(-8000, 60000), rng.uniform(0, 400000), rng.uniform(-60000, 0)])
        ordinary = rng.choice([0, 0, rng.uniform(1000, 80000), rng.uniform(80000, 600000)])
        nii_extra = rng.choice([0.0, 0.0, ordinary * rng.random()]) if ordinary else 0.0
        wages, qd, st, lt, ordinary, nii_extra = (round(x, 2) for x in (wages, qd, st, lt, ordinary, nii_extra))
        b = Baseline(fs=fs, state="TX", age=45.0, ordinary=wages, pref=qd, nii=qd, deduction=TP.std[fs])
        ours = marginal(TP, b, Events(st=st, lt=lt, ordinary=ordinary, nii_extra=nii_extra))
        ours_fed = ours["fed_ordinary"] + ours["fed_preferential"] + ours["niit"]
        row = {"i": i, "fs": fs, "wages": wages, "qd": qd, "st": st, "lt": lt, "ordinary": ordinary, "nii_extra": nii_extra, "ours_fed": round(ours_fed, 2)}
        try:
            b0, b1 = theirs(engine, fs, wages, qd, st, lt, ordinary, nii_extra)
            if b0.get("bounded_federal_tax") is None or b1.get("bounded_federal_tax") is None:
                row.update(status="refused", why=str((b1.get("issues") or b0.get("issues") or ["?"])[0])[:160])
            else:
                t0, t1 = Decimal(b0["bounded_federal_tax"]), Decimal(b1["bounded_federal_tax"])
                row.update(status="ok", theirs_fed=float(t1 - t0), diff=round(float(t1 - t0) - ours_fed, 2))
        except Exception as e:                                             # report, never hide
            row.update(status="error", why="%s: %s" % (type(e).__name__, str(e)[:160]))
        rows.append(row)
    os.chdir(cwd)
    out = os.path.join(HERE, "..", "results", "audit_federal_vs_tax_engine.csv")
    keys = sorted({k for r in rows for k in r})
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    ok = [r for r in rows if r["status"] == "ok"]
    print("%d scenarios: %d compared, %d refused/errored" % (len(rows), len(ok), len(rows) - len(ok)))
    for r in [r for r in rows if r["status"] != "ok"][:5]:
        print("   not compared:", r["status"], r.get("why"))
    if ok:
        d = sorted(abs(r["diff"]) for r in ok)
        print("|ours - theirs| marginal federal tax: median $%.2f, p90 $%.2f, max $%.2f; within $1 on %d of %d, within $10 on %d" % (d[len(d) // 2], d[int(0.9 * (len(d) - 1))], d[-1], sum(1 for x in d if x <= 1), len(d), sum(1 for x in d if x <= 10)))
        for r in sorted(ok, key=lambda r: -abs(r["diff"]))[:8]:
            print("   worst:", {k: r[k] for k in ("fs", "wages", "qd", "st", "lt", "ordinary", "nii_extra", "ours_fed", "theirs_fed", "diff")})


if __name__ == "__main__":
    main()
