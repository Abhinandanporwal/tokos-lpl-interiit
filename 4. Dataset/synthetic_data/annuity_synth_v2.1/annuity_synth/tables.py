"""Reference tables for ANY date (default: latest curve date in the data). The tables are printed outputs of the
functions for the grids in catalogue.json reference_grids; engines should call the functions for other values.
    python -m annuity_synth tables [--date YYYY-MM-DD] [--out DIR]"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

BANDS = ("low", "base", "high")


def _w(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(["" if v is None else (f"{v:.6f}" if isinstance(v, float) else v) for v in r])
    return path


def _rng(pair):
    return range(int(pair[0]), int(pair[1]) + 1)


def build(s, date: str | None = None, out: Path | None = None, history: bool = True) -> list[Path]:
    from . import maths
    d = date or s.market.latest_date
    out = Path(out) if out else s.cfg.dir.parent / "reference_tables"
    day = out / d
    g = s.cfg.c["reference_grids"]
    m, cfg = s.mortality, s.cfg
    written = []

    # ---------------- longevity
    rows = []
    for (basis, sex), q in sorted(m.q.items()):
        lx = 100000.0
        for x in _rng(g["mortality_ages"]):
            rows.append([basis, sex, x, float(q[x]), lx, maths.life_expectancy(q, x)])
            lx *= 1 - q[x]
    written.append(_w(day / "01_mortality_qx_period.csv", ["basis", "sex", "age", "qx", "lx_radix_100000", "period_life_expectancy"], rows))
    written.append(_w(day / "01_mortality_improvement.csv", ["age", "annual_improvement"], [[x, float(m.ai[x])] for x in _rng(g["mortality_ages"])]))
    written.append(_w(day / "01_mortality_fit.csv", ["basis", "sex", "A", "B", "theta"], [[b, sx, a, f"{bb:.6e}", t] for (b, sx), (a, bb, t) in sorted(m.fit.items())]))
    rules = cfg.a["mortality"]["health_multipliers"]["rules"]
    healths = [("none", 1.0)] + [(r["persona_flag"], r["multiplier"]["base"]) for r in rules]
    yr = int(d[:4])
    rows = []
    for basis in ("population", "annuitant"):
        for sex in ("male", "female", "unisex"):
            for hn, mult in healths:
                for a in _rng(g["cohort_ages"]):
                    S = m.survival(basis, sex, a, yr, mult)
                    qs = {t: a + int(np.argmax(S <= t)) for t in (0.5, 0.25, 0.10, 0.05)}
                    rows.append([basis, sex, hn, mult, a, float(S[1:].sum() + 0.5), qs[0.5], qs[0.25], qs[0.10], qs[0.05]])
    written.append(_w(day / "01_cohort_life_expectancy.csv", ["basis", "sex", "health", "hazard_multiplier", "age", "cohort_life_expectancy",
                                                               "age_survival_50pct", "age_survival_25pct", "age_survival_10pct", "age_survival_5pct"], rows))
    from .longevity import Household
    rows = []
    for a1 in _rng(g["joint_primary_ages"]):
        for gap in [None] + list(_rng(g["joint_age_gaps"])):
            h = Household(valuation_date=d, primary_age=a1, spouse_age=None if gap is None else a1 + gap)
            hz = {b: s.longevity.horizon(h, b) for b in ("short", "base", "long")}
            S = s.longevity.household_survival(h)
            rows.append([a1, "" if gap is None else gap, float(S[1:].sum() + 0.5), hz["short"], hz["base"], hz["long"], " ".join(map(str, s.longevity.checkpoints(h)))])
    written.append(_w(day / "01_planning_horizon_grid.csv", ["primary_age", "spouse_minus_primary", "last_survivor_expectancy", "horizon_short_25pct",
                                                              "horizon_base_10pct", "horizon_long_5pct", "default_checkpoints"], rows))

    # ---------------- income annuities
    ip = s.income
    rows = []
    for sex in ("male", "female", "unisex"):
        for a in _rng(g["spia_ages"]):
            for n in g["spia_period_certain"]:
                for c in g["spia_cola"]:
                    rows.append([sex, a, n, c] + [ip.payout_rate(d, a, sex, certain_years=n, cola=c, band=b) for b in BANDS])
    for n in [x for x in g["spia_period_certain"] if x]:
        rows.append(["any", "any", n, "period_certain_only"] + [ip.payout_rate(d, 65, None, option="period_certain", certain_years=n, band=b) for b in BANDS])
    written.append(_w(day / "02_spia_payout_rates.csv", ["sex", "issue_age", "period_certain_years", "cola", "payout_low", "payout_base", "payout_high"], rows))
    rows = []
    for pair in (("male", "female"), ("unisex", "unisex")):
        for a in _rng(g["spia_ages"]):
            for gap in g["joint_spouse_gaps"]:
                for sp in g["joint_survivor_percents"]:
                    rows.append([pair[0], pair[1], a, a + gap, sp] + [ip.payout_rate(d, a, pair[0], joint_age=a + gap, joint_sex=pair[1], survivor_pct=sp, band=b) for b in BANDS])
    written.append(_w(day / "02_spia_joint_payout_rates.csv", ["annuitant_sex", "spouse_sex", "annuitant_age", "spouse_age", "survivor_percent", "payout_low", "payout_base", "payout_high"], rows))
    rows = []
    for sex in ("male", "female", "unisex"):
        for a in _rng(g["dia_purchase_ages"]):
            for dfr in g["dia_deferrals"]:
                if a + dfr > g["dia_max_start_age"]:
                    continue
                for db in ("none", "return_of_premium"):
                    rows.append([sex, a, dfr, a + dfr, db, "yes" if a + dfr <= g["qlac_max_start_age"] else "no"] +
                                [ip.payout_rate(d, a, sex, defer_years=dfr, death_benefit=db, band=b) for b in BANDS])
    written.append(_w(day / "02_dia_payout_rates.csv", ["sex", "purchase_age", "deferral_years", "income_start_age", "death_benefit", "qlac_start_ok",
                                                         "payout_low", "payout_base", "payout_high"], rows))

    # ---------------- variable annuities, GLWB
    er = s.market.expense_ratios()
    written.append(_w(day / "03_va_subaccount_proxies.csv", ["category", "blend", "blend_expense_ratio", "missing_prices"],
                      [[c, " ".join(f"{t}:{w:g}" for t, w in b.items()), s.va.blend_expense_ratio(b), " ".join(s.va.proxies_available()[c])] for c, b in s.va.cats.items()]))
    written.append(_w(day / "03_va_share_classes.csv", ["share_class", "mortality_and_expense", "administrative", "subaccount", "total_before_riders", "surrender"],
                      [[k, v["mortality_and_expense"], v["administrative"], v["subaccount"], v["mortality_and_expense"] + v["administrative"] + v["subaccount"],
                        " ".join(f"{x:g}" for x in v["surrender"]) or "none"] for k, v in s.va.classes.items()]))
    rows = []
    for fam in s.glwb.fam:
        for a in _rng(g["glwb_ages"]):
            rows.append([fam, a, s.glwb.withdrawal_rate(a, False, fam), s.glwb.withdrawal_rate(a, True, fam), s.glwb.fam[fam]["fee"], s.glwb.fam[fam]["rollup_simple"], s.glwb.fam[fam]["rollup_years"]])
    written.append(_w(day / "04_glwb_withdrawal_rates.csv", ["family", "age_first_withdrawal", "rate_single", "rate_joint", "fee", "rollup_simple", "rollup_years"], rows))

    # ---------------- indexed
    rows = []
    for name in s.indexed.strategies:
        t = s.indexed.solve_terms(d, name)
        st = t["strategy"]
        rows.append([name, st["family"], st["method"], st["term_years"], t["cap"], t["participation"], t["spread"], st.get("buffer"), st.get("floor"),
                     st.get("premium_bonus"), t["budget"], t["asset_yield"], t["margin"], t["risk_free"], t["dividend_yield"], t["vol"]])
    written.append(_w(day / "05_index_strategy_terms.csv", ["strategy", "family", "method", "term_years", "cap", "participation", "spread", "buffer", "floor",
                                                             "premium_bonus", "option_budget", "asset_yield", "margin", "risk_free_cont", "dividend_yield", "implied_vol"], rows))

    # ---------------- fixed
    fx = s.fixed
    written.append(_w(day / "06_fixed_new_money_spread.csv", ["term_years", "spread_over_treasury"], [[t, v] for t, v in fx.new_money_spreads().items()]))
    written.append(_w(day / "06_fixed_rates.csv", ["item", "low", "base", "high"],
                      [["renewal_rate"] + [fx.renewal_rate(d, b) for b in BANDS], ["nonforfeiture_rate", fx.nonforfeiture_rate(d), fx.nonforfeiture_rate(d), fx.nonforfeiture_rate(d)]]))
    rows = []
    for typ, e in s.cfg.c["exit_schedules"].items():
        if typ.startswith("_"):
            continue
        for i, r in enumerate(e.get("schedule") or []):
            rows.append([typ, i + 1, 0.0, r, r, "yes" if e.get("mva") else "no"])
    written.append(_w(day / "07_default_exit_schedules.csv", ["annuity_type", "contract_year", "favours", "base", "against", "mva"], rows))

    # ---------------- histories (whole data range; independent of `date`)
    if history:
        hist = out / "history"
        rows = []
        for md in s.market.month_starts():
            ds = md.isoformat()
            for sex in ("male", "female", "unisex"):
                for a in g["history_ages"]:
                    for n in g["history_period_certain"]:
                        rows.append([ds, s.market.curve(ds)[0], sex, a, n, s.market.par(ds, 10), ip.payout_rate(ds, a, sex, certain_years=n)])
        written.append(_w(hist / "spia_payout_rate_monthly.csv", ["month", "curve_date", "sex", "issue_age", "period_certain_years", "treasury_10y", "payout_base"], rows))
        rows = []
        for md in s.market.month_starts():
            for name in s.indexed.strategies:
                r = s.indexed.credited_return(md.isoformat(), name)
                if r is None:
                    continue
                t = r["terms"]
                rows.append([md.isoformat(), name, t["strategy"]["term_years"], t["cap"], t["participation"], t["spread"], t["budget"], t["vol"], t["dividend_yield"],
                             r["end"], r["index_return"], r["credited"]])
        written.append(_w(hist / "index_strategy_terms_and_credits_monthly.csv", ["term_start", "strategy", "term_years", "cap", "participation", "spread", "option_budget",
                                                                                     "implied_vol", "dividend_yield", "term_end", "index_price_return", "credited"], rows))
    return written
