"""A6: goals-based dynamic programming over the A1 frontier (v4.3 m3_plugins/goals_dp.py; spec section 7 "A6"; Das, Ostrov,
Radhakrishnan, Srivastav). State = (year, after-tax real wealth), action = one of K frontier books (+ the CI), value =
probability that spending is met every year to the horizon:

    V_T(w) = 1        V_t(w) = max_k (1/N) sum_i V_{t+1}((w - c_t)(1 + r_{k,i}))     (0 if w < c_t), on 300 wealth points
    Day 0: k* = argmax_k E[V_1((W0 - one_time_k - c_0)(1 + r_k))]

Returns its Day-0 book as the PI plus the policy map (decision D8, `schemas/policy_map.v1.json`): year x wealth grid -> the
equity share of the book the policy picks, with the frontier books and the spending. Its own P(solvent) is labelled
"internal (optimistic, not comparable with simulation)". The wealth measure and the equity share (v4.3 imported them from
m6_simulator: to_book.e0, at_wealth) are part of the engine here (spec section 3). Spending c_t follows v4.3 M6's rule
(health costs per owner S9, client inflation, other income, lump-sum liquidity needs); contributions are not in it (O5).
"""
from __future__ import annotations

import numpy as np

from ..config import get, to_v43_view
from ..contracts import Recipe
from ..lib.costs import fee_rate_of_positions
from ..lib.social_security import income as social_security_income, missing_claim_age_note
from ..lib.synthetic import val
from ._common import candidate, defensive_sleeves, equity_share_notes, growth_share

NAME = "a6_goals_dp"
KIND = "goals_dp"
NEEDS = "the A1 grid frontier and the household's cash-flow profile"
P_LABEL = "internal (optimistic, not comparable with simulation)"


def applies(ctx):
    return True, ""


def frontier(core, ci_eval, grid_ok, K):
    """Up to K non-dominated grid books (return up, CVaR down) that meet the loss limit, plus the CI."""
    pts = [{"label": "CI (retain)", "positions": core.ci_positions(), "eval": ci_eval, "one_time": 0.0, "sol": None}]
    for s in grid_ok:
        ev = s["eval"]
        if ev["meets_risk_limit"]:
            pts.append({"label": ev["portfolio"], "positions": s["positions"], "eval": ev,
                        "one_time": float(ev["one_time_total"]), "sol": s})
    keep = []
    for p in pts:
        r, c = p["eval"]["expected_after_tax_return"], p["eval"]["CVaR95_pct"]
        dom = any(q is not p and q["eval"]["expected_after_tax_return"] >= r - 1e-9 and q["eval"]["CVaR95_pct"] <= c + 1e-9 and
                  (q["eval"]["expected_after_tax_return"] > r + 1e-7 or q["eval"]["CVaR95_pct"] < c - 1e-7) for q in pts)
        if not dom:
            keep.append(p)
    keep.sort(key=lambda p: p["eval"]["CVaR95_pct"])
    if len(keep) > K:
        idx = np.unique(np.linspace(0, len(keep) - 1, K).round().astype(int))
        keep = [keep[i] for i in idx]
    if not any(p["sol"] is None for p in keep):          # the CI is always an action
        keep.insert(0, pts[0])
    return keep


def real_returns(core, positions, n_scen, infl):
    """Real one-year after-tax return per scenario of a book (same net-of-fee, net-of-drag formula as the evaluation)."""
    mi, prob = core.mi, core.prob
    R = mi.scen_eval[:n_scen]
    idx = {t: k for k, t in enumerate(mi.instruments)}
    fee = fee_rate_of_positions(positions, core.ci_positions(), prob.fee_ci or {}, prob.fee_new).to_dict()
    W = np.zeros(R.shape[0])
    v_after = 0.0
    for (t, a), v in positions.items():
        if v <= 0:
            continue
        k = mi.kappa[a]
        net = R[:, idx[t]] - mi.er[t] - fee.get((t, a), 0.0) - (mi.drag[t] if a == "taxable" else 0.0)
        W += k * v * (1 + net)
        v_after += k * v
    return (W / v_after) / (1 + infl) - 1.0


def need_profile(hh, syn, cfg=None, infl=0.025):
    """c_t: after-tax spending to fund from the portfolio each year (real dollars), as v4.3's M6 spending rule (A20-A23)."""
    v4 = (cfg or {}).get("v4", {})
    T = int(np.ceil(hh["horizon_age"] - hh["age_primary"]))
    wsa = hh.get("withdrawal_start_age") or hh["retirement_age_primary"]
    need0 = float(hh.get("income_need_after_tax") or hh["income_need"])
    surv = hh.get("survivor_spending_fraction")
    if surv is None:
        surv = val(syn, "m5_m6_persona_gaps")["survivor_spending_fraction"]
    ssp, sss = float(hh.get("ss_primary") or 0), float(hh.get("ss_spouse") or 0)
    cp_, cs_ = hh.get("ss_claim_age_primary"), hh.get("ss_claim_age_spouse")
    has_sp = hh.get("age_spouse") is not None
    gap = (hh["age_primary"] - hh["age_spouse"]) if has_sp else None
    lives = []
    if hh.get("life_expectancy_primary") is not None:
        lives.append(float(hh["life_expectancy_primary"]))
    if has_sp and hh.get("life_expectancy_spouse") is not None:
        lives.append(float(hh["life_expectancy_spouse"]) + gap)
    first = min(lives) if lives else None
    who_first = None
    if has_sp and hh.get("life_expectancy_spouse") is not None and hh.get("life_expectancy_primary") is not None:
        who_first = "primary" if float(hh["life_expectancy_primary"]) <= float(hh["life_expectancy_spouse"]) + gap else "spouse"
    # owner S9 (15 Nov 2026): income_need already includes health costs when need_includes_health is on (v4.3 issue: A6
    # added them again; CHANGES.md "v4.3 issues")
    hc = ((hh.get("health_costs") or {}) if v4.get("need_adjustments") and not v4.get("need_includes_health") else {})
    client = hh.get("client_inflation_rate") if v4.get("need_adjustments") else None
    c = np.zeros(T)
    for t in range(T):
        age = hh["age_primary"] + t
        dead = first is not None and age >= first
        if dead and not has_sp:
            continue
        if age < wsa:
            continue
        age_s = (age - gap) if has_sp else None
        ss = social_security_income(hh, age, gap if has_sp else None)
        if dead and has_sp and ss > 0:
            primary_started = cp_ is not None and age >= float(cp_)
            spouse_started = cs_ is not None and age_s >= float(cs_)
            ss = max(ssp if primary_started else 0.0, sss if spouse_started else 0.0)
        oi_amt = 0.0
        if v4.get("other_income"):
            for oi in hh.get("other_income") or []:
                amt, ow = float(oi.get("annual_amount") or 0.0), oi.get("owner") or "primary"
                a_own = age_s if ow == "spouse" else age
                gone = dead and who_first == ow
                if amt <= 0 or a_own is None or gone or a_own < float(oi.get("start_age") or 0.0) or (
                        oi.get("end_age") is not None and a_own >= float(oi["end_age"])):
                    continue
                oi_amt += amt if oi.get("inflation_indexed") else amt / (1.0 + infl) ** t
        need = need0 * (surv if dead else 1.0)
        h_amt = float((hc.get("annual_before_medicare") if age < 65 else hc.get("annual_after_medicare")) or 0.0)
        grow = ((1.0 + float(client)) / (1.0 + infl)) ** t if client is not None else 1.0
        c[t] = max((need + h_amt) * grow - ss - oi_amt, 0.0)
    if v4.get("liquidity_events"):
        for nd in hh.get("liquidity_needs") or []:
            k = int(round(float(nd["years_from_now"])))
            if 0 <= k < T:
                c[k] += float(nd["amount"])
    return c


def embedded_gain(core) -> float:
    lots = core.prob.lots
    tx = lots[lots.account_bucket == "taxable"]
    return float((tx.value - tx.basis.fillna(tx.value)).clip(lower=0).sum()) if len(tx) else 0.0


def realised_addback(core, p, emb) -> float:
    """Q-S2: W0 is already net of lt_rate x ALL embedded taxable gain; an option that realises gain G pays its exact tax inside
    `one_time`, so the embedded tax on G must come back: wealth_k = W0 - one_time_k + lt_rate x min(G_k, embedded) - c_0."""
    td = (p["sol"] or {}).get("tax_detail") or {}
    g = max(float(td.get("realised_st", 0.0)) + float(td.get("realised_lt", 0.0)), 0.0)
    return float(core.rates.get("lt_gain", 0.0)) * min(g, emb)


def at_wealth_today(core) -> float:
    """The CI's after-tax real wealth: kappa-weighted value less the tax on the taxable account's embedded gain at the
    long-term rate (v4.3 M6 at_wealth, moved into the engine)."""
    lots = core.prob.lots
    tx = lots[lots.account_bucket == "taxable"]
    emb = float((tx.value - tx.basis.fillna(tx.value)).clip(lower=0).sum()) if len(tx) else 0.0
    return float(core.prob.w0_pre) - emb * float(core.rates.get("lt_gain", 0.0))


def equity_share(core, positions, used: dict | None = None) -> float:
    """Growth share of the liquid book, look-through via the market model's base weights (v4.3 m6_simulator.to_book.e0,
    moved into the engine): annuity contracts and positions <= $0.50 left out."""
    dfn = defensive_sleeves(core.cfg)
    uu = core.screen.universe.set_index("instrument")
    inst = core.screen.instruments.set_index("instrument")
    sleeve_of = lambda b: uu.sleeve.get(b, inst.sleeve.get(b, ""))
    B = core.mi.B
    g = liquid = 0.0
    for (t, b), v in positions.items():
        if v <= 0.5 or t in core.intake.annuities:
            continue
        row = B.loc[t]
        for base_t, w in row[row != 0].items():
            amt = v * w
            liquid += amt
            g += amt * growth_share(sleeve_of(base_t), dfn, core, used)
    return g / liquid if liquid else 0.0


def solve_dp(R, c, grid):
    """Backward induction. R: K real-return vectors. Returns (V list of T+1 arrays, policy (T, nW) of book indices)."""
    K, T, nW = len(R), len(c), len(grid)
    V = np.ones(nW)
    Vs = [None] * (T + 1)
    Vs[T] = V
    policy = np.zeros((T, nW), dtype=int)
    for t in range(T - 1, -1, -1):
        w_after = grid - c[t]
        feasible = w_after >= 0
        wa = np.maximum(w_after, 0.0)[:, None]
        best = np.full(nW, -1.0)
        arg = np.zeros(nW, dtype=int)
        for k in range(K):
            wn = wa * (1.0 + R[k][None, :])
            vk = np.interp(wn.ravel(), grid, V).reshape(wn.shape).mean(axis=1)
            vk = np.where(feasible, vk, 0.0)
            upd = vk > best
            best, arg = np.where(upd, vk, best), np.where(upd, k, arg)
        V = best
        Vs[t], policy[t] = V, arg
    return Vs, policy


def build(ctx, deps) -> list:
    core, ci_eval = deps.core, deps.ci_eval
    st = get(ctx.config, f"strategies.{NAME}")
    hh = core.intake.household
    if st.get("tax", "average") != "average":
        deps.notes.append(f"config tax = {st['tax']!r} is not implemented: the DP uses the average tax rate")
    infl = float(val(ctx.data.synthetic["extra"], "goals_dp_inflation"))
    no_claim_note = missing_claim_age_note(hh)
    if no_claim_note:
        deps.notes.append(no_claim_note)
    c = need_profile(hh, ctx.data.synthetic["main"], to_v43_view(ctx.config), infl)
    if len(c) == 0 or c.sum() <= 0:
        return deps.skip("A6 skipped: no spending to fund from the portfolio before the horizon")
    grid_ok = [s for s in ctx.a1_grid()["solutions"] if "eval" in s]
    fr = frontier(core, ci_eval, grid_ok, int(st["n_portfolios"]))
    if len(fr) < 2:
        return deps.skip("A6 skipped: the frontier has a single portfolio (nothing to choose between)")
    R = [real_returns(core, p["positions"], int(st["n_scen"]), infl) for p in fr]
    W0 = at_wealth_today(core)
    emb = embedded_gain(core)
    grid = np.linspace(0.0, float(st["wealth_max_mult"]) * W0, int(st["n_wealth"]))
    Vs, policy = solve_dp(R, c, grid)
    d0 = []
    for p, r in zip(fr, R):
        w = W0 - p["one_time"] + realised_addback(core, p, emb) - c[0]
        d0.append(0.0 if w < 0 else float(np.interp(w * (1.0 + r), grid, Vs[1]).mean()))
    ci_i = next(i for i, p in enumerate(fr) if p["sol"] is None)
    #  sweep fix X1: the day-0 book must meet the hard caps (owner O4); a CI above a stock / crypto / fund cap stays in
    # the DP as the comparison but is not a day-0 action (A6 then starts from the best grid book that meets them)
    from ..core.check_book import check_book
    ci_caps = [f for f in check_book(core, {"positions": core.ci_positions(), "sells": {}, "buys": {}, "tax": 0.0, "cost": 0.0})
               if "cap broken" in f]
    # the loss limit L is hard too (owner O4): a CI above it stays in the DP as the comparison, never as the day-0 book
    ci_breaks = ci_caps + ([] if ci_eval["meets_risk_limit"] else ["CVaR above the loss limit L"])
    allowed = np.array([not (i == ci_i and ci_breaks) for i in range(len(fr))])
    if not allowed.any():
        return deps.skip("A6 skipped: the CI breaks a hard limit (" + "; ".join(ci_breaks) + ") and no grid book meets the loss limit")
    k_star = int(np.argmax(np.where(allowed, d0, -np.inf)))
    labels = [p["label"] for p in fr]
    used: dict = {}
    e = np.array([equity_share(core, p["positions"], used) for p in fr])
    syn = tuple(equity_share_notes(used))
    deps.notes += ["policy-map equity share, " + x for x in syn]
    share = e[policy]
    best = fr[k_star]
    if best["sol"] is None:                              # start from the CI: no trades today
        sol = {"positions": core.ci_positions(), "tax_exact": 0.0, "trade_cost": 0.0, "sells": {}, "buys": {},
               "tax_detail": {}, "m4_iterations": [], "solver_info": {}}
        gm_, mm_ = None, None
    else:
        s0 = best["sol"]
        sol = {k: s0[k] for k in ("positions", "tax_exact", "trade_cost", "sells", "buys", "tax_detail", "m4_iterations",
                                  "cash_for_taxes_used", "pot_costs", "settlement", "closed_accounts", "tax_loop_converged")
               if k in s0}
        sol["solver_info"] = dict(s0.get("solver_info", {}))
        gm_, mm_ = s0.get("gamma"), s0.get("m")
    from ..core.solver import same_book
    same_as = [o.label for o in deps.others if same_book(sol["positions"], o.positions, float(core.cfg["dedupe_l1_share"]))]
    flags = [f"goals-based DP over {len(fr)} frontier portfolios ({int(st['n_wealth'])} wealth points, {int(st['n_scen'])} "
             f"scenarios, inflation {infl:.1%} SYNTHETIC); a simulation can follow its policy year by year (equity share by wealth)",
             f"Day-0 book: {labels[k_star]}" + (f" (same book as {', '.join(same_as)}; the yearly policy differs)" if same_as else ""),
             f"DP P(solvent) {d0[k_star]:.1%} (CI {d0[ci_i]:.1%}): {P_LABEL} (independent yearly returns, fixed "
             f"{infl:.1%} inflation, average tax rate)",
             "pre-retirement contributions are not in the DP's spending (owner O5)",
             "day-0 wealth of a book = W0 (after-tax wealth, net of lt tax on all embedded gain) - tax - cost + lt rate x gain the "
             "book realises (that gain's embedded tax is paid as tax, not deducted twice)"] + (
                [f"the CI is not a day-0 action: it breaks a hard limit ({'; '.join(ci_breaks)})"] if ci_breaks else [])
    extras = {"policy_map": {"schema": "policy_map.v1", "years": len(c), "wealth_grid": grid.tolist(),
                             "equity_share": share.tolist(), "books": labels, "equity_share_by_book": e.tolist(),
                             "spending": c.tolist(), "inflation": infl, "w0": W0, "day0_book": labels[k_star],
                             "p_solvent_day0": {"value": d0[k_star], "ci": d0[ci_i], "label": P_LABEL}}}
    return [candidate(core, ci_eval, "A6 goals-DP", NAME, KIND, sol,
                      Recipe(mode="goals_dp", gamma=gm_, m=mm_, extra={"day0_book": labels[k_star]}),
                      flags=flags + list(syn) + ([no_claim_note] if no_claim_note else []), extras=extras, synthetic=syn)]
