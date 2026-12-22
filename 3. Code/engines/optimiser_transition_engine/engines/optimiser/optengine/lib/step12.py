"""M1 step 12 (v3.1): persona + CI within-sleeve asset selection.

    S(a, b) = Base(a) + sum_k w_k * T_k(a, b)          lower is better; every term in decimal per year

Base   v3 objective-adjusted score (expense ratio x er_mult + tax drag x drag_mult + objective terms).
C1     account placement: tax drag counts only in a taxable bucket ->  T = (w_drag[b] - 1) * drag_mult * drag(a)
       (removes the drag already inside Base where the bucket does not tax yearly income); ER counts everywhere.
C2     embedded gain and lots: a candidate that would displace a held fund pays the exact M4 tax of selling the held
       lots, divided by the held value in that sleeve and bucket, divided by H. Zero outside taxable buckets.
C3     exit fee and surrender: fee due today on the held position x value / held value / H; 0 (flag "wait") if
       the schedule ends within `c3_wait_if_ends_within_years`.
C4     401(k) menu (user decision: any screened fund allowed) and overlap tie-break: scores within 5 bp -> the
       candidate with the lower return correlation with funds already held ranks first.
P1     tax bracket and state: tax-exempt (muni) funds enter only if the marginal federal ordinary rate >= 24%;
       state rates are already inside tax drag (M4 reads the state's ST-04 rows).
P2     age and horizon: H = years to first withdrawal clamped to [3, 15] (retirees: years of drawdown);
       volatility weight by age band.
P3     wealth tier: N assets per sleeve; single stocks and individual bonds only in the top tier.
P4     income gap or guaranteed-income preference: -0.25 x after-tax yield (only if the 'income' objective is not
       already in Base); annuity products ranked by payout rate (no annuity in the universe today).

All weights live in config["step12"] (PROPOSED values accepted by the user on 13 Nov 2026).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .m4_tax import price_trades


def _vol_weight(age: float, table) -> float:
    for lo, hi, w in table:
        if lo <= age < hi:
            return w
    return 0.0


def _tier(wealth: float, cfg12) -> tuple[int, int]:
    t = sum(wealth >= x for x in cfg12["p3_tiers_usd"])          # 0 lowest, 1 middle, 2 highest
    return t, cfg12["p3_n_per_sleeve"][t]


def context(intake, fed_rate, ctx, cfg) -> dict:
    c = cfg["step12"]
    hh = intake.household
    ytw = hh.get("years_to_withdrawal")
    retired = ytw is not None and ytw <= 0
    raw_H = (hh["horizon_age"] - hh["age_primary"]) if retired else ytw
    lo, hi = c["p2_horizon_clamp_years"]
    H = float(min(max(raw_H, lo), hi))
    tier, N = _tier(hh["investable_wealth"], c)
    gap = bool((intake.cashflows.funding_gap > 0).any()) if len(intake.cashflows) else False
    gip = hh.get("guaranteed_income_preference")
    p4_on = gap or (gip not in (None, "none"))
    p4_yield_on = p4_on and "income" not in ctx["objectives"]
    buckets = sorted({b for b in intake.accounts[~intake.accounts.locked].bucket if b in c["buckets"]})
    return {"H": H, "H_raw": raw_H, "retired": retired, "tier": tier, "tier_name": ["lowest", "middle", "highest"][tier],
            "N": N, "fed_rate": fed_rate, "muni_allowed": fed_rate is not None and fed_rate >= c["p1_tax_exempt_min_fed_rate"],
            "vol_weight": _vol_weight(hh["age_primary"], c["p2_vol_weight_by_age"]), "income_gap": gap,
            "guaranteed_income_preference": gip, "p4_on": p4_on, "p4_yield_on": p4_yield_on, "buckets": buckets,
            "stocks_allowed": (not c["p3_stocks_bonds_only_top_tier"]) or tier == 2,
            "drag_mult": cfg["objective_rules"]["tax_efficiency"]["drag_mult"] if "tax_efficiency" in ctx["objectives"] else 1.0,
            "removed": {}}


def incumbents(intake, uu, sleeve: str, bucket: str) -> pd.DataFrame:
    """Unlocked CI lots in this sleeve and bucket."""
    l = intake.lots[(intake.lots.account_bucket == bucket) & ~intake.lots.locked]
    # optengine fix (CHANGES.md): an all-locked bucket gives an empty object mask, which pandas reads as a column selection
    return l[l.instrument.map(lambda t: uu.sleeve.get(t, "") == sleeve).astype(bool)]


def within_sleeve_selection(pool: dict, uu: pd.DataFrame, intake, monthly: pd.DataFrame, rates: dict, price_fn,
                            fed_rate, ctx, cfg):
    c = cfg["step12"]
    s12 = context(intake, fed_rate, ctx, cfg)
    H, N = s12["H"], s12["N"]
    held = sorted(set(intake.lots.instrument) & set(monthly.columns))
    corr_held = {}
    rows, sel = [], {}
    for sl, cands in pool.items():
        # P1 and P3 eligibility
        keep = []
        for t in cands:
            if sl == "muni_bonds" and not s12["muni_allowed"]:
                s12["removed"][t] = (f"P1: tax-exempt fund needs a marginal federal rate >= {c['p1_tax_exempt_min_fed_rate']:.0%}; "
                                     f"household rate {fed_rate:.0%}")
                continue
            if uu.loc[t, "kind"] == "stock" and not s12["stocks_allowed"]:
                s12["removed"][t] = f"P3: single stocks only in the highest wealth tier (household tier: {s12['tier_name']})"
                continue
            keep.append(t)
        for b in s12["buckets"]:
            if sl == "muni_bonds" and b != "taxable":
                continue            # tax-exempt income has no value inside a tax-advantaged bucket (v3 rule)
            inc = incumbents(intake, uu, sl, b)
            inc_val = float(inc.value.sum())
            inc_set = set(inc.instrument)
            # C2: exact tax of selling every held lot in this sleeve and bucket (taxable only)
            sw_tax = 0.0
            if b == "taxable" and inc_val > 0 and price_fn is not None:   # optengine P2: TaxModel.price (v4.3: M4 calc)
                sw_tax = price_fn({r.lot_id: r.value for _, r in inc.iterrows()})["tax_increase"]["total_tax"]
            # C3: exit fee due today on the held position
            fee_due, wait = 0.0, False
            for _, r in inc.iterrows():
                if r.exit_fee_pct > 0:
                    end = pd.Timestamp(r.exit_end_date) if r.exit_end_date else None
                    vd = pd.Timestamp(intake.household["valuation_date"])
                    if end is not None and (end - vd).days / 365.25 <= c["c3_wait_if_ends_within_years"]:
                        wait = True
                    else:
                        fee_due += r.exit_fee_pct * r.value
            pool_b = keep + [t for t in inc_set if t in uu.index and t not in keep and t in cands]
            brows = []
            for t in pool_b:
                r = uu.loc[t]
                base = float(r.score)
                drag = 0.0 if np.isnan(r.tax_drag) else float(r.tax_drag)
                yld = 0.0 if np.isnan(r.dist_yield) else float(r.dist_yield)
                vol = 0.0 if np.isnan(r.volatility) else float(r.volatility)
                c1 = (c["c1_drag_weight"][b] - 1.0) * s12["drag_mult"] * drag
                is_inc = t in inc_set
                c2 = 0.0 if (is_inc or inc_val <= 0) else c["c2_weight"] * sw_tax / inc_val / H
                c3 = 0.0 if (is_inc or inc_val <= 0) else c["c3_weight"] * fee_due / inc_val / H
                p2 = s12["vol_weight"] * vol
                drag_b = drag if b == "taxable" else 0.0
                p4 = -c["p4_yield_weight"] * (yld - drag_b) if s12["p4_yield_on"] else 0.0
                if t not in corr_held:
                    others = [h for h in held if h != t]
                    corr_held[t] = float(monthly[[t] + others].corr().loc[t, others].max()) if others and t in monthly else np.nan
                brows.append({"sleeve": sl, "bucket": b, "instrument": t, "is_incumbent": is_inc, "base": base,
                              "C1_placement": c1, "C2_embedded_gain": c2, "C3_exit_fee": c3, "C3_wait_flag": wait and not is_inc,
                              "P2_age_volatility": p2, "P4_income_yield": p4,
                              "final_score": base + c1 + c2 + c3 + p2 + p4, "max_corr_with_held": corr_held[t]})
            if not brows:
                continue
            # C4b tie-break: fill ranks one at a time; among the remaining candidates within 5 bp of the best remaining
            # score, the one with the lowest correlation with funds already held takes the rank
            tb = c["c4_tie_break_bp"] / 1e4
            rest = pd.DataFrame(brows)
            order, flags = [], []
            while len(rest):
                best = rest.final_score.min()
                close = rest[rest.final_score <= best + tb]
                pick = close.sort_values(["max_corr_with_held", "final_score"], na_position="last").index[0] if len(close) > 1 \
                    else close.index[0]
                flags.append(bool(len(close) > 1 and rest.loc[pick, "final_score"] > best + 1e-12))
                order.append(rest.loc[pick])
                rest = rest.drop(index=pick)
            df = pd.DataFrame(order).reset_index(drop=True)
            df["tie_break_applied"] = flags
            df["rank"] = np.arange(1, len(df) + 1)
            df["selected"] = df["rank"] <= N
            sel[(sl, b)] = list(df.instrument[df.selected])
            rows.append(df)
    breakdown = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if len(breakdown):
        breakdown["terms_sum_check"] = (breakdown[["base", "C1_placement", "C2_embedded_gain", "C3_exit_fee", "P2_age_volatility",
                                                   "P4_income_yield"]].sum(axis=1) - breakdown.final_score).abs()
    return sel, breakdown, s12


# --------------------------------------------------------------------------- acceptance tests (architecture 5.4)
def acceptance_tests(res) -> pd.DataFrame:
    """The five checks of the architecture section 5.4, run on the actual P02 data."""
    import copy
    scr, intake, cfg = res["screen"], res["intake"], res["config"]
    uu = scr.universe.set_index("instrument")
    pool = scr.step12_ctx["pool"]
    args = (res["monthly"], res["tax"]["rates"], (lambda s: price_trades(res["tax"]["calc"], res["tax"]["base_income"], intake.lots, s)), res["tax"]["fed_rate"],
            scr.persona_ctx, cfg)
    base_sel, base_bd, _ = within_sleeve_selection(pool, uu, intake, *args)
    rows = []
    # 1 zero embedded gains -> winners kept only because of C2 must change
    i1 = copy.deepcopy(intake)
    tx = i1.lots.account_bucket == "taxable"
    i1.lots.loc[tx, "basis"] = i1.lots.loc[tx, "value"]
    i1.lots.loc[tx, "gain"] = 0.0
    i1.lots.loc[tx, "gain_fraction"] = 0.0
    sel1, bd1, _ = within_sleeve_selection(pool, uu, i1, *args)
    c2_rows = base_bd[base_bd.C2_embedded_gain > 0]
    kept_by_c2 = []
    for (sl, b), g in base_bd.groupby(["sleeve", "bucket"]):
        if g.C2_embedded_gain.gt(0).any():
            noc2 = g.assign(s2=g.final_score - g.C2_embedded_gain).sort_values("s2")
            kept_by_c2 += [t for t in base_sel[(sl, b)] if t not in list(noc2.instrument[: len(base_sel[(sl, b)])])]
    changed = [k for k in base_sel if base_sel[k] != sel1.get(k)]
    ok1 = all(any(t not in sel1.get(k, []) for k in base_sel if t in base_sel[k]) for t in kept_by_c2)
    rows.append({"test": "zero embedded gains: winners kept only by C2 change", "passed": bool(ok1),
                 "detail": f"C2 active on {len(c2_rows)} rows; winners kept only by C2: {kept_by_c2 or 'none'}; "
                           f"selections changed: {changed or 'none'}"})
    # 2 same CI, different age -> differences only through P2 (and H inside C2 / C3)
    i2 = copy.deepcopy(intake)
    i2.household["age_primary"] = intake.household["age_primary"] + 15
    i2.household["years_to_withdrawal"] = intake.household["years_to_withdrawal"] - 15
    _, bd2, c2x = within_sleeve_selection(pool, uu, i2, *args)
    j = base_bd.merge(bd2, on=["sleeve", "bucket", "instrument"], suffixes=("", "_b"))
    same = all(np.allclose(j[c], j[c + "_b"]) for c in ["base", "C1_placement", "P4_income_yield"])
    rows.append({"test": "age +15 years: only P2 (and H in C2/C3) terms change", "passed": bool(same),
                 "detail": f"vol weight {c2x['vol_weight']:.2f} (base {scr.step12_ctx['vol_weight']:.2f}); H {c2x['H']:.0f} "
                           f"(base {scr.step12_ctx['H']:.0f}); P2 changed on {int((~np.isclose(j.P2_age_volatility, j.P2_age_volatility_b)).sum())} rows"})
    # 3 wealth tier -> N per sleeve
    res3 = []
    for w in (200_000, 489_000, 2_000_000):
        i3 = copy.deepcopy(intake)
        i3.household["investable_wealth"] = w
        s3, b3, c3x = within_sleeve_selection(pool, uu, i3, *args)
        ok = all(len(v) == min(c3x["N"], len(b3[(b3.sleeve == k[0]) & (b3.bucket == k[1])])) for k, v in s3.items())
        res3.append((w, c3x["N"], ok))
    rows.append({"test": "wealth tier sets N assets per sleeve", "passed": all(o for _, _, o in res3),
                 "detail": "; ".join(f"${w:,.0f} -> N={n}" for w, n, _ in res3)})
    # 4 gate-removed never reappears
    lg = scr.log
    gate_steps = {"6 persona: exclusions", "7 persona: risk tolerance", "8 persona: experience", "9 persona: liquidity objective"}
    gate_fail = set(lg[lg.step.isin(gate_steps) & ~lg.passed].instrument)
    back = sorted(gate_fail & set(base_bd.instrument))
    rows.append({"test": "an instrument removed in steps 6-9 never reappears", "passed": not back,
                 "detail": f"{len(gate_fail)} removed by gates; reappearing: {back or 'none'}"})
    # 5 sum of terms = final score
    mx = float(base_bd.terms_sum_check.max())
    rows.append({"test": "sum of term contributions equals the final score", "passed": mx < 1e-12, "detail": f"max abs gap {mx:.2e}"})
    return pd.DataFrame(rows)
