"""INDEPENDENT CHECK of this engine's collectibles (28% rate gain) arithmetic against the annual tax engine copy (annual_tax_engine_v2), on the SAME incomes and events. Added 18 Nov 2026 (D155).

    python tools/audit_collectibles_vs_tax_engine.py PATH_TO_annual_tax_engine_v2 [N=400] [SEED=1]

Same method as audit_federal_vs_tax_engine.py (marginal federal tax of a set of events on a baseline: ours `taxmodel.marginal` against theirs `calculate_annual_federal_v1(baseline + events) - (baseline)`),
but part of the long-term gain is a COLLECTIBLE: ours `Events(lt=total long-term, coll=the collectible part)`, theirs one long-term event with `collectible: true`. The grid covers: collectible gain
and loss, other long-term gain and loss, short-term gain and loss, qualified dividends, ordinary income, three filing statuses, and incomes near the top of the 24% band (where the 28% cap starts to
matter) and near the 0% limit. Writes results/audit_collectibles_vs_tax_engine.csv and prints the summary. Nothing is written into the tax engine folder."""
import csv
import importlib.util
import os
import random
import sys
import warnings
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
warnings.filterwarnings("ignore")
from transition.taxmodel import Baseline, Events, TaxParams, marginal  # noqa: E402

_spec = importlib.util.spec_from_file_location("audit_federal_vs_tax_engine", os.path.join(HERE, "audit_federal_vs_tax_engine.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
TP = TaxParams()


def theirs(engine, fs, wages, qd, st, lt_plain, coll, ordinary, nii_extra):
    limit = TP.const.get(("capital_loss_ordinary_offset_limit", fs), 3000.0)
    out = []
    for with_events in (False, True):
        s, lp, c, o, ne = (st, lt_plain, coll, ordinary, nii_extra) if with_events else (0.0, 0.0, 0.0, 0.0, 0.0)
        st_e, lt_e, loss = base.net(s, lp + c, limit)
        loss_ded = min(-loss, limit) if loss < 0 else 0.0
        agi = wages + qd + o + st_e + lt_e - loss_ded
        nii_in = qd + st_e + lt_e + ne
        facts = base.facts_for(engine, fs, wages, qd, s, lp, o, nii_in, agi, "e" if with_events else "b")
        if abs(c) > 1e-9:
            facts["capital_events"].append({"event_id": "coll", "scope_id": "r", "owner_id": "o", "account_id": "a", "date": "2026-06-15", "character": "long_term", "adjusted_gain": "%.2f" % c,
                                            "source_id": "s", "collectible": True})
        out.append(engine.calculate_annual_federal_v1(facts))
    return out


def main():
    root = os.path.abspath(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 400
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    sys.path.insert(0, root)
    cwd = os.getcwd()
    os.chdir(root)
    from annual_tax.engine import AnnualTaxEngine
    engine = AnnualTaxEngine()
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        fs = rng.choice(["single", "mfj", "hoh"])
        wages = rng.choice([0, 20000, 60000, 120000, 250000, 450000]) * rng.uniform(0.6, 1.4)
        qd = rng.choice([0, 0, 2000, 15000, 60000])
        if rng.random() < 0.4:                                              # taxable income near the top of the 24% band, a bracket top, or the 0% limit
            tops = [TP.ltcg[fs][0]] + [u for (_, lo_, u, r_) in TP.fed_br[fs] if u]
            wages = max(0.0, rng.choice(tops) + TP.std[fs] - qd + rng.uniform(-9000, 9000))
        st = rng.choice([0, 0, rng.uniform(-8000, 40000), rng.uniform(-100000, 5000)])
        lt_plain = rng.choice([0, rng.uniform(-8000, 60000), rng.uniform(0, 300000), rng.uniform(-60000, 0)])
        coll = rng.choice([rng.uniform(0, 30000), rng.uniform(0, 300000), rng.uniform(-60000, 0), rng.uniform(0, 3000)])
        ordinary = rng.choice([0, 0, rng.uniform(1000, 80000), rng.uniform(80000, 600000)])
        nii_extra = rng.choice([0.0, 0.0, ordinary * rng.random()]) if ordinary else 0.0
        wages, qd, st, lt_plain, coll, ordinary, nii_extra = (round(x, 2) for x in (wages, qd, st, lt_plain, coll, ordinary, nii_extra))
        b = Baseline(fs=fs, state="TX", age=45.0, ordinary=wages, pref=qd, nii=qd, deduction=TP.std[fs])
        ours = marginal(TP, b, Events(st=st, lt=lt_plain + coll, coll=coll, ordinary=ordinary, nii_extra=nii_extra))
        ours_fed = ours["fed_ordinary"] + ours["fed_preferential"] + ours["niit"]
        row = {"i": i, "fs": fs, "wages": wages, "qd": qd, "st": st, "lt_plain": lt_plain, "collectible": coll, "ordinary": ordinary, "nii_extra": nii_extra, "ours_fed": round(ours_fed, 2)}
        try:
            b0, b1 = theirs(engine, fs, wages, qd, st, lt_plain, coll, ordinary, nii_extra)
            if b0.get("bounded_federal_tax") is None or b1.get("bounded_federal_tax") is None:
                row.update(status="refused", why=str((b1.get("issues") or b0.get("issues") or ["?"])[0])[:160])
            else:
                t0, t1 = Decimal(b0["bounded_federal_tax"]), Decimal(b1["bounded_federal_tax"])
                row.update(status="ok", theirs_fed=float(t1 - t0), diff=round(float(t1 - t0) - ours_fed, 2))
        except Exception as e:
            row.update(status="error", why="%s: %s" % (type(e).__name__, str(e)[:160]))
        rows.append(row)
    os.chdir(cwd)
    out = os.path.join(HERE, "..", "results", "audit_collectibles_vs_tax_engine.csv")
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
            print("   worst:", {k: r[k] for k in ("fs", "wages", "qd", "st", "lt_plain", "collectible", "ordinary", "ours_fed", "theirs_fed", "diff")})


if __name__ == "__main__":
    main()
