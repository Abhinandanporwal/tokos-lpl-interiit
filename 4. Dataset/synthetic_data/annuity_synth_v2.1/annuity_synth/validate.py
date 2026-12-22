"""Property checks that must hold for ANY input, run on inputs found in the data (not chosen by hand):
dates = earliest / latest curve and the lowest / highest 10-year-yield dates; records = every persona file found under
the data root; test CIs = every case applied to every eligible client of every client set.
    python -m annuity_synth validate [--report FILE]"""
from __future__ import annotations

import datetime as dt
import glob
import json
import random
from pathlib import Path

import numpy as np


def _records(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    return d if isinstance(d, list) else list(d.values())


def run(s, report: Path | None = None) -> tuple[int, int, list]:
    C = []

    def check(name, ok, detail=""):
        C.append((name, bool(ok), str(detail)))

    a = s.cfg.a
    m = s.mortality
    mk = s.market
    # ---------------- mortality
    for (basis, sex), (A, B, th) in m.fit.items():
        t = a["mortality"]["targets"][basis][sex]
        e65, e85 = m.period_life_expectancy(basis, sex, 65), m.period_life_expectancy(basis, sex, 85)
        check(f"mortality {basis}/{sex} reproduces its two targets", abs(e65 - t["e65"]) < 1e-4 and abs(e85 - t["e85"]) < 1e-4, f"e65 {e65:.3f}, e85 {e85:.3f}")
        q = m.q[(basis, sex)]
        check(f"q(x) strictly rises from 30 to 104 ({basis}/{sex})", np.all(np.diff(q[30:105]) > 0))
    for basis in ("population", "annuitant"):
        qm, qf, qu = m.q[(basis, "male")], m.q[(basis, "female")], m.q[(basis, "unisex")]
        check(f"unisex between female and male ({basis})", np.all((qu[30:111] >= np.minimum(qm, qf)[30:111] - 1e-12) & (qu[30:111] <= np.maximum(qm, qf)[30:111] + 1e-12)))
    yr = m.base_year
    check("cohort life expectancy exceeds period (improvement), every sex at 65",
          all(m.cohort_life_expectancy("annuitant", sx, 65, yr) > m.period_life_expectancy("annuitant", sx, 65) for sx in ("male", "female", "unisex")))
    check("annuitant outlives population at every age 40-95 (unisex)",
          all(m.cohort_life_expectancy("annuitant", "unisex", x, yr) > m.cohort_life_expectancy("population", "unisex", x, yr) for x in range(40, 96)))

    # ---------------- longevity on every record found
    root = mk.root
    files = []
    for pat in s.cfg.c["data_map"]["persona_files_glob"]:
        files += [Path(p) for p in glob.glob(str(root / pat), recursive=True)]
    n = bad = 0
    shorter = []
    for f in sorted(set(files)):
        for p in _records(f):
            n += 1
            try:
                h = s.household(p)
                hz = {b: s.longevity.horizon(h, b) for b in ("short", "base", "long")}
                cps = s.longevity.checkpoints(h)
                if not (h.primary_age < hz["short"] <= hz["base"] <= hz["long"] <= a["planning"]["max_age"]["value"]) or not cps or cps[-1] != hz["base"] and not h.stated_checkpoints:
                    bad += 1
            except Exception as e:  # noqa: BLE001
                bad += 1
    check("every persona record found gets a horizon (short <= base <= long, above its age) and checkpoints ending at the horizon",
          n > 0 and bad == 0, f"{n} records in {len(set(files))} files, {bad} failures")
    from .longevity import Household
    vd = mk.latest_date
    for age in range(50, 91, 10):
        healthy = Household(vd, age)
        sick = Household(vd, age, flags={r["persona_flag"]: True for r in a["mortality"]["health_multipliers"]["rules"][:1]})
        shorter.append(s.longevity.horizon(sick) <= s.longevity.horizon(healthy))
    check("an impaired-health flag never lengthens the horizon (ages 50-90)", all(shorter))
    check("a couple's horizon is never earlier than the single primary's (ages 50-90, gaps -10..+10)",
          all(s.longevity.horizon(Household(vd, x, x + g)) >= s.longevity.horizon(Household(vd, x)) for x in range(50, 91, 5) for g in range(-10, 11, 5)))
    h = Household(vd, 65)
    check("lifetime success: 1 when money never runs out, 0 when it runs out at once, monotone in between",
          abs(s.longevity.lifetime_success(h, [None] * 10) - 1) < 1e-9 and s.longevity.lifetime_success(h, [65] * 10) < 1e-9
          and s.longevity.lifetime_success(h, [85] * 10) < s.longevity.lifetime_success(h, [95] * 10))

    # ---------------- pricing properties on data-chosen dates
    lo, hi = mk.low_and_high_rate_dates(10)
    dates = sorted({mk.first_date, mk.latest_date, lo, hi})
    ip = s.income
    for d in dates:
        r = {(sx, x): ip.payout_rate(d, x, sx) for sx in ("male", "female", "unisex") for x in range(50, 91)}
        check(f"[{d}] payout rises with age, every sex", all(r[(sx, x + 1)] > r[(sx, x)] for sx in ("male", "female", "unisex") for x in range(50, 90)))
        check(f"[{d}] female < unisex < male at every age", all(r[("female", x)] < r[("unisex", x)] < r[("male", x)] for x in range(50, 91)))
        check(f"[{d}] low < base < high band (65 unisex)", ip.payout_rate(d, 65, band="low") < ip.payout_rate(d, 65) < ip.payout_rate(d, 65, band="high"))
        check(f"[{d}] guarantees and COLAs lower the payout (65 unisex)",
              ip.payout_rate(d, 65, certain_years=10) < r[("unisex", 65)] and ip.payout_rate(d, 65, cola=0.03) < ip.payout_rate(d, 65, cola=0.02) < r[("unisex", 65)])
        check(f"[{d}] joint 100% < joint 50% and joint 100% < single (65/65)",
              ip.payout_rate(d, 65, joint_age=65) < ip.payout_rate(d, 65, joint_age=65, survivor_pct=0.5) and ip.payout_rate(d, 65, joint_age=65) < r[("unisex", 65)])
        dia = [ip.payout_rate(d, 60, defer_years=k) for k in (5, 10, 15, 20)]
        check(f"[{d}] deferred payout rises with deferral; return of premium lowers it (60)",
              all(x < y for x, y in zip(dia, dia[1:])) and ip.payout_rate(d, 60, defer_years=20, death_benefit="return_of_premium") < dia[-1])
        for name in s.indexed.strategies:
            t = s.indexed.solve_terms(d, name)
            if t is None:
                continue
            st = t["strategy"]
            maxcap = a["index_crediting"]["max_cap_per_year_of_term"] * st["term_years"]
            ok = (t["cap"] is None or 0 <= t["cap"] <= maxcap) and (t["participation"] is None or t["participation"] >= 0)
            check(f"[{d}] {name}: terms within bounds", ok, f"cap {t['cap']}, participation {t['participation']}, spread {t['spread']}")
        tb10, tb20 = s.indexed.solve_terms(d, "RILA_BUFFER10_1Y"), s.indexed.solve_terms(d, "RILA_BUFFER20_1Y")
        if tb10 and tb20 and tb10["cap"] is not None and tb20["cap"] is not None:
            check(f"[{d}] deeper buffer buys a lower cap", tb20["cap"] <= tb10["cap"])
        f7, fb = s.indexed.solve_terms(d, "FIA_CAP_1Y"), s.indexed.solve_terms(d, "FIA_BONUS5_CAP_1Y")
        if f7 and fb:
            check(f"[{d}] a premium bonus costs cap", fb["cap"] <= f7["cap"])
        check(f"[{d}] renewal rate >= guaranteed minimum; low <= base <= high",
              s.fixed.renewal_rate(d, "low") <= s.fixed.renewal_rate(d) <= s.fixed.renewal_rate(d, "high") and s.fixed.renewal_rate(d, "low") >= a["fixed_and_mva"]["gmir_default"]["value"])
    check("payout rate higher on the highest-rate date than on the lowest-rate date (65 unisex)", ip.payout_rate(hi, 65) > ip.payout_rate(lo, 65), f"{lo} vs {hi}")
    tl, th_ = s.indexed.solve_terms(lo, "FIA_CAP_1Y"), s.indexed.solve_terms(hi, "FIA_CAP_1Y")
    if tl and th_:
        check("FIA cap higher on the highest-rate date than on the lowest-rate date", th_["cap"] > tl["cap"], f"{tl['cap']:.4f} vs {th_['cap']:.4f}")
    rb = a["income_annuity_pricing"]["review_bounds_life_only_65"]["value"]
    check(f"[review] life-only payout at 65 on {mk.latest_date} inside the plausibility bounds",
          rb["male"][0] <= ip.payout_rate(mk.latest_date, 65, "male") <= rb["male"][1] and rb["female"][0] <= ip.payout_rate(mk.latest_date, 65, "female") <= rb["female"][1],
          f"male {ip.payout_rate(mk.latest_date, 65, 'male'):.4f}, female {ip.payout_rate(mk.latest_date, 65, 'female'):.4f}")
    # credits obey their rules on every completed monthly term
    viol = tot = 0
    for md in mk.month_starts():
        for name in s.indexed.strategies:
            rr = s.indexed.credited_return(md.isoformat(), name)
            if not rr or rr["credited"] is None:
                continue
            tot += 1
            t, c, R = rr["terms"], rr["credited"], rr["index_return"]
            st = t["strategy"]
            lo_ = (st.get("floor", 0.0) if st["family"] == "fixed_indexed" else (st["floor"] if st["method"] == "floor" else -1.0))
            if c < lo_ - 1e-9 or (t["cap"] is not None and c > t["cap"] + 1e-9) or (st["family"] == "fixed_indexed" and c < -1e-12):
                viol += 1
    check("every completed term's credit respects its floor and cap (all strategies, all months)", tot > 0 and viol == 0, f"{tot} terms, {viol} violations")
    # MVA sign on random contracts
    rnd = random.Random(a["validation"]["random_seed"])
    bad = 0
    for _ in range(a["validation"]["random_mva_cases"]):
        iss = mk.nom_dates[rnd.randrange(len(mk.nom_dates))]
        g = rnd.choice([3, 5, 7, 10])
        mv = s.fixed.mva_factor(iss, g, mk.latest_date)
        if mv["remaining_years"] > 0 and (mv["factor"] < 0) != (mv["i"] < mv["j"] + mv["k"]):
            bad += 1
    check("MVA is negative exactly when today's rate plus k exceeds the issue rate (random contracts)", bad == 0, f"{a['validation']['random_mva_cases']} contracts")
    miss = {c: v for c, v in s.va.proxies_available().items() if v}
    check("every VA proxy ticker has prices in the asset data", not miss, miss)
    er = mk.expense_ratios()
    check("every VA proxy ticker has an expense ratio in the cost data", all(er.get(t) is not None for b in s.va.cats.values() for t in b))
    for fam in s.glwb.fam:
        rates = [s.glwb.withdrawal_rate(x, False, fam) for x in range(55, 96)]
        check(f"GLWB {fam}: withdrawal rate never falls with age; joint below single",
              all(x <= y for x, y in zip(rates, rates[1:])) and all(s.glwb.withdrawal_rate(x, True, fam) < s.glwb.withdrawal_rate(x, False, fam) for x in range(55, 96)))

    # ---------------- test CIs: every case x every eligible client of every client set, schema + rules
    from .cases import CaseBuilder
    cb = CaseBuilder(s)
    dm = s.cfg.c["data_map"]
    total = {"pass": 0, "fail": 0, "not applicable": 0}
    fails = []
    for cif in sorted(glob.glob(str(root / dm["client_set_ci_glob"]), recursive=True)):
        pf = Path(cif).with_name("all_personas.json")
        if not pf.exists():
            continue
        pers = {p["persona_id"]: p for p in _records(pf)}
        _, res = cb.build(_records(Path(cif)), pers, validate=True)
        for r in res:
            total[r["status"]] += 1
            if r["status"] == "fail":
                fails.append(r)
    check("every test case applied to every eligible client passes the CI schema and rules", total["pass"] > 0 and total["fail"] == 0,
          f"{total['pass']} pass, {total['fail']} fail, {total['not applicable']} not applicable (case needs a spouse); first failures: {fails[:2]}")
    # complete_contract runs on every generated case
    errs = 0
    built, _ = cb.build(_records(Path(sorted(glob.glob(str(root / dm['client_set_ci_glob']), recursive=True))[0])),
                        {p["persona_id"]: p for p in _records(Path(sorted(glob.glob(str(root / dm['client_set_ci_glob']), recursive=True))[0]).with_name("all_personas.json"))},
                        validate=False, max_templates=None)
    pers_all = {}
    for pf in glob.glob(str(root / "client_sets/**/all_personas.json"), recursive=True):
        pers_all.update({p["persona_id"]: p for p in _records(Path(pf))})
    for ci in built:
        acct = next(x for x in ci["accounts"] if x["account_type"].startswith("annuity"))
        try:
            s.contracts.complete_contract(acct, acct["holdings"][0], ci["valuation_date"], pers_all.get(ci["persona_id"]))
        except Exception as e:  # noqa: BLE001
            errs += 1
            if errs == 1:
                first = repr(e)
    check("complete_contract returns terms for every generated test contract", errs == 0, f"{len(built)} contracts, {errs} errors" + (f": {first}" if errs else ""))

    ok = sum(1 for c in C if c[1])
    if report:
        lines = ["# Validation report", "", f"Generated {dt.date.today().isoformat()} by `python -m annuity_synth validate` on data root `{root.name}` "
                 f"(curves {mk.first_date} to {mk.latest_date}). **{ok} of {len(C)} checks pass.** Every check is a property that must hold for any input; "
                 "the inputs (dates, records, clients) are the ones found in the data.", "", "| Result | Check | Detail |", "|---|---|---|"]
        lines += [f"| {'PASS' if o else '**FAIL**'} | {n_} | {d_.replace('|', '/')[:400]} |" for n_, o, d_ in C]
        Path(report).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ok, len(C), C
