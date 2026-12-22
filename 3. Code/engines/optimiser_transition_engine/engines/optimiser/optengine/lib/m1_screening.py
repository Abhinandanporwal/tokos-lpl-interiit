"""M1 (version 3) -- full-universe screening + persona-driven criteria.

Every ticker in ASSET_DATA_STANDARD goes through the same steps, and every step writes a log row
(instrument, step, passed, detail), so the report can say exactly why each one was kept or dropped.

  Step 1  Data hygiene      drop duplicates, index levels, quote series, spot coins; funds with no category
  Step 2  History           at least `min_history_months` monthly returns in the window
                            (IBIT is extended with spot BTC returns before its launch -- user decision)
  Step 3  Expense ratio     ER <= `er_cap` (single stocks have none); ER not found -> fail
  Step 4  Liquidity         average daily dollar volume (last 6 months) >= `min_adv_usd` where volume
                            exists; no volume data -> pass, flagged
  Step 5  Tax efficiency    yearly tax drag of distributions at this household's marginal rates (M4);
                            no hard cut (no threshold agreed) -- it feeds the ranking. Yield not found -> fail
  --- persona gates (v3; run BEFORE ranking so each sleeve still gets its best eligible instruments) ---
  Step 6  Exclusions        profile.exclusions -> drop every instrument in the named data folders
  Step 7  Risk tolerance    allowed groups + volatility cap per level (config `risk_table`); bond, cash,
                            TIPS and Treasury sleeves exempt from the cap. One level stricter when years to
                            withdrawal start < `horizon_stricter_years` (retirees included)
  Step 8  Experience        investment_experience -> groups that may not be bought (config `experience_gates`)
  Step 9  Liquidity obj.    if 'liquidity' is an objective: ETFs only (no mutual funds), ADV >= $50M where
                            volume exists
  A gate whose persona field is listed in unknown_fields is SKIPPED and logged (user decision).
  max_tolerable_loss is a portfolio-level limit only (M3 CVaR), never a per-instrument screen.
  --- ranking ---
  Step 10 Correlation       complete-linkage clusters (corr >= `cluster_corr`); best-scored member kept
  Step 11 Shortlist         best `keep_per_sleeve` per sleeve; if a liquidity need falls within
                            `liquidity_need_years`, at least `min_reserve_funds` cash/short-bond instruments kept

Score (lower = better), decimals per year:
    ER x (2 if low_cost) + tax_drag x (2 if tax_efficiency) + 0.10 x vol (if capital_preservation)
    - 0.25 x (yield - tax_drag) (if income) - 0.10 x historical annual return (if growth)
rounded to 1 bp, ties broken by lower volatility. With no objectives this is v2's ER + tax drag.

CI/PI holdings are always carried (they are held today) but may be bought only if shortlisted;
the 401(k) plan-menu funds stay buyable inside the 401(k).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from .synthetic import val
from .universe import CHAR_GROUP

STEP_NAMES = {1: "1 data hygiene", 2: "2 history", 3: "3 expense ratio", 4: "4 liquidity", 5: "5 tax efficiency",
              6: "6 persona: exclusions", 7: "7 persona: risk tolerance", 8: "8 persona: experience",
              9: "9 persona: liquidity objective", 10: "10 correlation cluster", 11: "11 sleeve candidate pool",
              12: "12 persona+CI within-sleeve selection"}
N_STEPS = 12


@dataclass
class ScreeningResult:
    instruments: pd.DataFrame       # shortlist + carried CI/PI/plan funds (what M2/M3 use)
    universe: pd.DataFrame          # every ticker with its measures and final status
    log: pd.DataFrame               # one row per (instrument, step)
    clusters: list
    corr: pd.DataFrame
    funnel: pd.DataFrame            # count surviving each step
    criteria: pd.DataFrame = None   # v3: one row per persona criterion (field, value, known, applied, rule)
    persona_ctx: dict = None        # v3: effective risk level, objectives, gate settings
    step12: pd.DataFrame = None     # v3.1: one row per (candidate, sleeve, bucket) with every term's contribution
    step12_ctx: dict = None         # v3.1: H, tier, N, bracket, flags used by step 12


def _group_of(r) -> str:
    if r.kind == "stock":
        return "single_reits" if r.sleeve == "us_real_estate" else "single_stocks"
    if r.kind == "crypto" or r.sleeve == "bitcoin":
        return "crypto"
    if r.sleeve == "us_dollar":
        return "currency_etfs"
    return "funds"


def char_group(sleeve: str, kind: str) -> str:
    if kind == "stock":
        return "reit" if sleeve == "us_real_estate" else "single_stock"
    if sleeve.startswith("sector_") or sleeve.startswith("us_") and sleeve not in CHAR_GROUP:
        return "us_equity"
    return CHAR_GROUP.get(sleeve, "us_equity")


def split_yield(row, syn) -> dict:
    """Per $ of value: yearly distributions by tax character (data split when available, else synthetic shares)."""
    shares = val(syn, "distribution_character_shares")
    tsh = val(syn, "treasury_interest_share")
    y = 0.0 if np.isnan(row.dist_yield) else row.dist_yield
    grp = char_group(row.sleeve, row.kind)
    sh = shares.get(grp, {})
    split = row.dist_split if isinstance(row.dist_split, dict) else {}
    if split:
        inc, q, lt, st = split["income"], split["qualified"], split["lt_gain"], split["st_gain"]
        how = "character from data"
    else:
        inc, lt, st = y, 0.0, 0.0
        q = inc * sh.get("qualified_share_of_income", 0.0)
        how = "character SYNTHETIC by group"
    exempt = inc * sh.get("tax_exempt_share_of_income", 0.0)
    rest = inc - exempt - q
    treas_share = tsh.get(row.instrument, tsh.get(f"sleeve:{row.sleeve}", 0.0))
    treas = rest * treas_share
    other = rest - treas
    is_div = grp in ("us_equity", "intl_equity", "reit", "single_stock", "multi_asset", "gold", "commodities", "currency")
    return {"total": y, "qualified": q, "nonqual_div": other if is_div else 0.0, "interest": 0.0 if is_div else other,
            "treasury_interest": treas, "tax_exempt": exempt, "lt_dist": lt, "st_dist": st, "how": how, "group": grp}


# optengine: tax_drag_of moved to interfaces/tax.py (TaxModel.drag; PROMPT rule 4); passed in as `drag`


def _clusters(R: pd.DataFrame, thr: float, min_overlap: int) -> tuple[np.ndarray, pd.DataFrame]:
    if R.shape[1] < 2:      #  audit: scipy's linkage cannot cluster 0 or 1 instrument; each is its own cluster
        return np.arange(1, R.shape[1] + 1), pd.DataFrame(np.eye(R.shape[1]), index=R.columns, columns=R.columns)
    corr = R.corr(min_periods=min_overlap).fillna(0.0)
    C = corr.to_numpy(copy=True)
    np.fill_diagonal(C, 1.0)
    corr = pd.DataFrame(C, index=corr.index, columns=corr.columns)
    D = 1.0 - np.clip(C, -1, 1)
    D = (D + D.T) / 2
    np.fill_diagonal(D, 0.0)
    Z = linkage(squareform(D, checks=False), method="complete")
    return fcluster(Z, t=1.0 - thr, criterion="distance"), corr


def _groups(kind: str, sleeve: str, cfg: dict) -> set:
    """Gate groups an instrument belongs to."""
    g = set()
    if kind == "stock":
        g.add("single_reits" if sleeve == "us_real_estate" else "single_stocks")
    if kind == "crypto" or sleeve == "bitcoin":
        g.add("crypto")
    if sleeve == "us_dollar":
        g.add("currency_etfs")
    if sleeve in cfg["silver_commodity_sleeves"]:
        g.add("silver_commodities")
    return g


def persona_context(intake, cfg: dict) -> dict:
    """Resolve the persona fields into the settings each gate uses; unknown fields switch a gate off."""
    hh = intake.household
    pr = hh["preferences"]
    ctx = {"criteria": []}

    def crit(field_, value, known, applied, rule, note=""):
        ctx["criteria"].append({"criterion": field_, "persona_value": value, "known": known, "applied": applied,
                                "rule": rule, "note": note})

    # exclusions
    ex = pr["exclusions"]
    ctx["excluded_domains"] = set(ex["value"].values()) if ex["known"] else set()
    crit("profile.exclusions", ", ".join(ex["value"]) or "none stated", ex["known"], bool(ctx["excluded_domains"]),
         "drop every instrument in the named data folders",
         "" if ex["known"] else "skipped: field unknown")
    # risk tolerance + horizon
    rt = pr["risk_tolerance"]
    order = cfg["risk_order"]
    ytw = hh.get("years_to_withdrawal")
    ctx["risk_level"] = None
    if rt["known"]:
        lvl = rt["value"]
        stricter = (pr["withdrawal_start_age"]["known"] and ytw is not None and ytw < cfg["horizon_stricter_years"])
        eff = order[max(order.index(lvl) - 1, 0)] if stricter else lvl
        ctx["risk_level"] = eff
        r = cfg["risk_table"][eff]
        crit("risk.tolerance", lvl, True, True,
             f"level used: {eff}; vol cap {'none' if r['vol_cap'] is None else format(r['vol_cap'], '.0%')} "
             f"(bond/cash/TIPS/Treasury sleeves exempt); single stocks {'yes' if r['single_stocks'] else 'no'}, "
             f"crypto {'yes' if r['crypto'] else 'no'}, silver/commodities {'yes' if r['silver_commodities'] else 'no'}")
        crit("retirement.withdrawal_start_age (horizon)", f"{ytw:.1f} years to withdrawals" if ytw is not None else "n/a",
             pr["withdrawal_start_age"]["known"], bool(stricter),
             f"one risk level stricter if < {cfg['horizon_stricter_years']} years (retirees included)",
             "applied" if stricter else "not triggered")
    else:
        crit("risk.tolerance", rt["value"], False, False, "risk table", "skipped: field unknown")
        crit("retirement.withdrawal_start_age (horizon)", ytw, pr["withdrawal_start_age"]["known"], False,
             "modifies the risk level", "skipped: risk tolerance unknown")
    # max tolerable loss
    ml = pr["max_tolerable_loss"]
    crit("risk.max_tolerable_loss", ml["value"], ml["known"], False, "portfolio-level only: M3 CVaR95 limit, no M1 screen",
         "M3 keeps L=" + str(hh["L"]) + (" (placeholder, flagged unverified)" if not ml["known"] else ""))
    # experience
    ie = pr["investment_experience"]
    ctx["experience_blocked"] = set(cfg["experience_gates"][ie["value"]]) if ie["known"] else set()
    crit("profile.investment_experience", ie["value"], ie["known"], ie["known"],
         f"cannot buy: {', '.join(sorted(cfg['experience_gates'][ie['value']])) or 'no restriction'}",
         "" if ie["known"] else "skipped: field unknown (listed in unknown_fields)")
    # objectives
    ob = pr["investment_objectives"]
    objs = set(ob["value"]) if ob["known"] else set()
    ctx["objectives"] = objs
    rules = cfg["objective_rules"]
    for o in rules:
        crit(f"profile.investment_objectives: {o}", "stated" if o in objs else "not stated", ob["known"], o in objs,
             {"low_cost": "ER counted 2x in score", "tax_efficiency": "tax drag counted 2x in score",
              "capital_preservation": "+0.10 x volatility in score", "income": "-0.25 x after-tax yield in score",
              "growth": "-0.10 x historical annual return in score",
              "liquidity": "ETFs only; ADV >= $50M where volume exists",
              "legacy": "no screening effect (step-up is an M3/M4 tax matter); logged only"}[o])
    # liquidity needs
    ln = pr["liquidity_needs"]
    ctx["reserve_needed"] = ln["known"] and hh["near_liquidity_need"] > 0
    crit("liquidity.needs", f"{hh['near_liquidity_need']:,.0f} due within {cfg['liquidity_need_years']}y "
         f"({len(ln['value'])} need(s) in total)", ln["known"], ctx["reserve_needed"],
         f"keep >= {cfg['min_reserve_funds']} instruments in {', '.join(cfg['reserve_sleeves'])}; M3 holds the amount there "
         f"(taxable; retirement accounts if primary >= {cfg['retirement_access_age']})")
    ctx["criteria"] = pd.DataFrame(ctx["criteria"])
    return ctx


def gate_check(t, kind, sleeve, domain, vol, volume_data, adv, is_etf, ctx, cfg) -> dict:
    """Result of each persona gate for one instrument: {step: (passed, detail)} (None = gate off)."""
    out = {}
    grp = _groups(kind, sleeve, cfg)
    # 6 exclusions
    if ctx["excluded_domains"]:
        ok = domain not in ctx["excluded_domains"]
        out[6] = (ok, f"data folder {domain}" + ("" if ok else " is excluded by the client"))
    # 7 risk tolerance
    if ctx["risk_level"]:
        r = cfg["risk_table"][ctx["risk_level"]]
        why = []
        if grp & {"single_stocks", "single_reits"} and not r["single_stocks"]:
            why.append("single stocks not allowed")
        if "crypto" in grp and not r["crypto"]:
            why.append("crypto not allowed")
        if "silver_commodities" in grp and not r["silver_commodities"]:
            why.append("silver/commodities not allowed")
        exempt = sleeve in cfg["vol_cap_exempt_sleeves"]
        # v4 D1 (owner): risk is judged on the whole book against the CI (risk_rule), not by a per-fund volatility cap
        # from the bridge label; the label still sets single-stock / crypto / commodity access
        d1 = bool(cfg.get("v4", {}).get("risk_rule_d1"))
        if not d1 and r["vol_cap"] is not None and not exempt and not (vol <= r["vol_cap"]):
            why.append(f"vol {vol:.1%} > cap {r['vol_cap']:.0%}")
        d = f"{ctx['risk_level']}: " + ("; ".join(why) if why else
                                         f"vol {vol:.1%}" + (" (sleeve exempt from cap)" if exempt else ""))
        out[7] = (not why, d)
    # 8 experience
    if ctx["experience_blocked"] is not None and ctx["experience_blocked"]:
        hit = grp & ctx["experience_blocked"]
        out[8] = (not hit, f"blocked group(s): {', '.join(sorted(hit))}" if hit else "allowed")
    # 9 liquidity objective
    if "liquidity" in ctx["objectives"]:
        rule = cfg["objective_rules"]["liquidity"]
        why = []
        if kind == "fund" and not is_etf and t != "CASH_SWEEP":     # the bank cash sweep is not a mutual fund
            why.append("mutual fund (ETFs only)")
        if volume_data and not (adv >= rule["min_adv_usd"]):
            why.append(f"ADV {adv/1e6:,.1f}M < {rule['min_adv_usd']/1e6:.0f}M")
        out[9] = (not why, "; ".join(why) if why else ("ETF/exchange-traded" + ("" if volume_data else "; no volume data")))
    return out


def score_of(er, drag, vol, yld, hist, objs, cfg) -> float:
    rules = cfg["objective_rules"]
    er_m = rules["low_cost"]["er_mult"] if "low_cost" in objs else 1.0
    dr_m = rules["tax_efficiency"]["drag_mult"] if "tax_efficiency" in objs else 1.0
    s = er * er_m + drag * dr_m
    if "capital_preservation" in objs:
        s += rules["capital_preservation"]["vol_coef"] * vol
    if "income" in objs:
        s -= rules["income"]["aftertax_yield_coef"] * (yld - drag)
    if "growth" in objs:
        s -= rules["growth"]["hist_return_coef"] * hist
    return s


def run_m1(intake, master: pd.DataFrame, monthly: pd.DataFrame, px: pd.DataFrame, rates: dict, syn: dict,
           cfg: dict, ref: dict | None = None, price_fn=None, fed_rate=None, *, drag_fn, deposits: dict | None = None) -> ScreeningResult:
    deposits = deposits or {}   # optengine D9: DEP_<holding_id> instruments, carried like held contracts (never bought)
    log = []
    u = master.copy()
    ci_inst = set(intake.lots.instrument) | set(intake.pi_holdings.instrument)   # optengine: no advisor PIs (v4.3 _pi_union removed)
    plan_menu = set()       # v3.1 user decision: any screened fund may be bought in the 401(k)
    ctx = persona_context(intake, cfg)
    etf_list = set(ref["fd_etf"].index) if ref is not None else set()

    def note(t, step, ok, detail):
        log.append({"instrument": t, "step": STEP_NAMES[step], "passed": bool(ok), "detail": detail})

    alive = pd.Series(True, index=u.instrument)

    # Step 1
    for _, r in u.iterrows():
        if r.kind == "excluded":
            ok, d = False, r.sleeve_source
        elif not r.sleeve:
            ok, d = False, f"no category/sector found ({r.sleeve_source})"
        elif _group_of(r) not in cfg["include_groups"]:
            ok, d = False, f"group '{_group_of(r)}' excluded by configuration (include_groups)"
        else:
            ok, d = True, f"{r.kind}; sleeve {r.sleeve} ({r.sleeve_source})"
        note(r.instrument, 1, ok, d)
        alive[r.instrument] = ok

    # Step 2
    n_months = monthly.notna().sum()
    u["history_months"] = u.instrument.map(n_months).fillna(0).astype(int)
    for _, r in u[alive.values].iterrows():
        ok = r.history_months >= cfg["min_history_months"]
        d = f"{r.history_months} months"
        if r.instrument == "IBIT":
            d += " (spot BTC before launch: user decision)"
        note(r.instrument, 2, ok, d + ("" if ok else f" < {cfg['min_history_months']}"))
        alive[r.instrument] = ok

    # Step 3
    for _, r in u[alive.values].iterrows():
        if r.kind == "stock":
            ok, d = True, "single stock: no expense ratio"
        elif np.isnan(r.expense_ratio):
            ok, d = False, "expense ratio not found in data or web lookup"
        else:
            ok = r.expense_ratio <= cfg["er_cap"]
            d = f"{r.expense_ratio:.4%} ({r.er_source})" + ("" if ok else f" > cap {cfg['er_cap']:.2%}")
        note(r.instrument, 3, ok, d)
        alive[r.instrument] = ok

    # Step 4
    asof = pd.Timestamp(cfg["asset_window_end"])
    rec = px[(px.date > asof - pd.DateOffset(months=6)) & (px.date <= asof)]
    has_vol = rec.groupby("product_id").volume.apply(lambda s: s.notna().mean() > 0.5)
    adv = (rec.close * rec.volume).groupby(rec.product_id).mean()
    u["adv_usd"] = u.instrument.map(adv)
    u["volume_data"] = u.instrument.map(has_vol).fillna(False).astype(bool)
    for _, r in u[alive.values].iterrows():
        if not r.volume_data:
            ok, d = True, "no volume data: passed, flagged (mutual funds trade at NAV)"
        else:
            ok = r.adv_usd >= cfg["min_adv_usd"]
            d = f"avg daily $ volume {r.adv_usd/1e6:,.1f}M" + ("" if ok else f" < {cfg['min_adv_usd']/1e6:.0f}M")
        note(r.instrument, 4, ok, d)
        alive[r.instrument] = ok

    # Step 5
    splits, drags = {}, {}
    for _, r in u.iterrows():
        s = split_yield(r, syn)
        splits[r.instrument] = s
        drags[r.instrument] = drag_fn(s)   # optengine: TaxModel.drag
    u["tax_drag"] = u.instrument.map(drags)
    for _, r in u[alive.values].iterrows():
        if np.isnan(r.dist_yield):
            ok, d = False, "distribution / dividend yield not found: tax drag cannot be ranked"
        else:
            ok = True
            d = f"yield {r.dist_yield:.2%} ({r.yield_source}); tax drag {r.tax_drag:.3%}/yr ({splits[r.instrument]['how']})"
        note(r.instrument, 5, ok, d)
        alive[r.instrument] = ok

    # measures used by the gates and the score
    vol = monthly.std() * np.sqrt(12)
    nm = monthly.notna().sum()
    hist = ((1 + monthly.fillna(0)).prod() ** (12 / nm.replace(0, np.nan)) - 1)
    u["volatility"] = u.instrument.map(vol)
    u["hist_return"] = u.instrument.map(hist)
    u["is_etf"] = u.instrument.isin(etf_list) | u.volume_data
    er0 = u.expense_ratio.where(u.kind != "stock", 0.0).fillna(0.0)
    u["annual_cost"] = er0 + u.tax_drag.fillna(0.0)
    u["score"] = [score_of(e, d, v, (0.0 if np.isnan(y) else y), (0.0 if np.isnan(h) else h), ctx["objectives"], cfg)
                  for e, d, v, y, h in zip(er0, u.tax_drag.fillna(0.0), u.volatility.fillna(0.0), u.dist_yield,
                                           u.hist_return)]
    u["rank_key"] = list(zip(u.score.round(4), u.volatility))

    # Steps 6-9: persona gates (each gate that is switched on writes a log row for every survivor)
    gates = {}
    for _, r in u.iterrows():
        gates[r.instrument] = gate_check(r.instrument, r.kind, r.sleeve, r.domain, r.volatility, r.volume_data,
                                         r.adv_usd, r.is_etf, ctx, cfg)
    for step in (6, 7, 8, 9):
        for t in [t for t in u.instrument if alive[t]]:
            if step in gates[t]:
                ok, d = gates[t][step]
                note(t, step, ok, d)
                alive[t] = ok
    u["persona_gate_pass"] = [all(v[0] for v in gates[t].values()) for t in u.instrument]

    # Step 10
    surv = [t for t in u.instrument if alive[t]]
    labels, corr = _clusters(monthly[surv], cfg["cluster_corr"], cfg["min_history_months"])
    cl = pd.Series(labels, index=surv)
    uu = u.set_index("instrument")
    clusters = []
    for c, members in cl.groupby(cl):
        mem = list(members.index)
        best = min(mem, key=lambda t: uu.loc[t, "rank_key"])
        if len(mem) > 1:
            clusters.append({"cluster": int(c), "members": mem, "kept": best})
        for t in mem:
            ok = t == best
            d = (f"cluster of {len(mem)}: kept {best} (score {uu.loc[best, 'score']:.3%}, vol {uu.loc[best, 'volatility']:.1%})"
                 if len(mem) > 1 else "no near-duplicate")
            note(t, 10, ok, d if ok or len(mem) == 1 else f"near-duplicate of {best} (corr >= {cfg['cluster_corr']}); {d}")
            alive[t] = ok

    # Step 11 (v3.1): candidate pool of K per sleeve, ranked by the v3 base score
    K = cfg["step12"]["pool_size_K"]
    post_cluster = [t for t in surv if alive[t]]
    survdf = uu.loc[post_cluster]
    pool = {}
    for sl, g in survdf.groupby("sleeve"):
        g = g.assign(k=g.rank_key).sort_values("k")
        keep = list(g.index[:K])
        pool[sl] = keep
        for i, t in enumerate(g.index):
            ok = t in keep
            note(t, 11, ok, f"pool rank {i+1} of {len(g)} in {sl} (base score {g.loc[t, 'score']:.3%}, vol {g.loc[t, 'volatility']:.1%})"
                 + ("" if ok else f"; outside the pool of {K}"))
            alive[t] = ok
    # a held fund that passed every screen and gate competes in its sleeve (term C2 needs the incumbent in the pool)
    passed_1_9 = {t for t in u.instrument if t in uu.index and all(
        r for r in lg_pass(log, t, range(1, 10)))}
    for t in sorted(set(intake.lots.instrument)):
        if t in uu.index and t in passed_1_9 and uu.loc[t, "sleeve"]:
            sl = uu.loc[t, "sleeve"]
            if t not in pool.setdefault(sl, []):
                pool[sl].append(t)
                note(t, 11, True, f"held in the CI: added to the {sl} pool so it can compete in step 12 (term C2)")
                alive[t] = True
    reserve_added = []
    if ctx["reserve_needed"]:
        _etf = lambda t: bool(cfg.get("reserve_excludes_etfs")) and t in uu.index and bool(uu.loc[t, "is_etf"])     # an ETF is not cash (4 Dec 2026)
        have = [t for sl in cfg["reserve_sleeves"] for t in pool.get(sl, []) if not _etf(t)]
        cand = sorted([t for t in post_cluster if uu.loc[t, "sleeve"] in cfg["reserve_sleeves"] and t not in have and not _etf(t)],
                      key=lambda t: uu.loc[t, "rank_key"])
        while len(have) < cfg["min_reserve_funds"] and cand:
            t = cand.pop(0)
            pool.setdefault(uu.loc[t, "sleeve"], []).append(t)
            have.append(t)
            reserve_added.append(t)
            note(t, 11, True, f"added: liquidity need within {cfg['liquidity_need_years']}y requires >= "
                              f"{cfg['min_reserve_funds']} cash instruments (deposits, money-market funds)")
            alive[t] = True
    ctx["reserve_added"] = reserve_added

    # Step 12 (v3.1): persona + CI within-sleeve selection
    from .step12 import within_sleeve_selection
    sel, breakdown, s12ctx = within_sleeve_selection(pool, uu, intake, monthly, rates, price_fn, fed_rate, ctx, cfg)
    s12ctx["pool"] = {k: list(v) for k, v in pool.items()}
    s12ctx["selection"] = sel
    selected_any = {t for (sl, b), ts in sel.items() for t in ts}
    for sl, ts in pool.items():
        for t in ts:
            rows_t = breakdown[breakdown.instrument == t] if "instrument" in breakdown.columns else breakdown.iloc[0:0]      # D-010: an empty step-12 table has no columns
            if rows_t.empty:
                note(t, 12, False, rows_reason(s12ctx, t))
                alive[t] = False
                continue
            wins = [f"{r.bucket} (rank {int(r['rank'])}, S {r.final_score:.3%})" for _, r in rows_t.iterrows() if r.selected]
            note(t, 12, bool(wins), "selected for " + ", ".join(wins) if wins else
                 "not in the top N for any bucket: " + ", ".join(f"{r.bucket} rank {int(r['rank'])}" for _, r in rows_t.iterrows()))
            alive[t] = bool(wins)
    short = sorted(selected_any)
    # liquidity reserve: reserve funds stay buyable in taxable even if step 12 ranked them lower
    for t in reserve_added:
        if t not in short:
            short.append(t)

    # final status
    lg = pd.DataFrame(log)
    last_fail = lg[~lg.passed & ~lg.instrument.isin(short)].groupby("instrument").step.first()
    u["status"] = np.where(u.instrument.isin(short), "shortlisted", "dropped")
    u["dropped_at"] = u.instrument.map(last_fail).where(u.status == "dropped", "").fillna("")

    # instruments for M2/M3: shortlist + CI/PI holdings + plan menu (carried; buyable only if every gate passes)
    carry = list(dict.fromkeys(short + [t for t in sorted(ci_inst | plan_menu) if t not in short]))
    # v4 fix M12: a CI / PI ticker with no asset data, no annuity terms and no proxy rule stops the run with a clear message
    blends = getattr(intake, "blends", {}) or {}        #  X5a: CI labelled-proxy blends (held only)
    unknown = [t for t in carry if t not in uu.index and t not in intake.annuities and t not in deposits
               and t not in cfg["proxy_domains"] and t not in blends]
    if unknown:
        from .m0_intake import IntakeError
        raise IntakeError(f"CI / PI instruments {', '.join(unknown)} are not in ASSET_DATA_V2 and have no proxy rule: "
                          "add their price history (and distributions) to the asset data, or a proxy rule in "
                          "config['proxy_domains']")
    rows = []
    vf = val(syn, "vfifx_proxy_weights")
    for t in carry:
        va_legs = {}
        if t in uu.index:
            r = uu.loc[t]
            sleeve, kind, er, dom = r.sleeve, r.kind, (0.0 if r.kind == "stock" else r.expense_ratio), r.domain
            gres = gates[t]
        elif t in intake.annuities:      # v3.1: annuity held in the CI or PI (no price data; crediting rate)
            a = intake.annuities[t]
            va_legs, va_er = va_market_row(a, uu)                      #  O4: a held variable annuity moves with its sub-accounts' funds
            idx_er = a.get("index_contract_charge") if (a.get("index_terms") is not None and a.get("index_term_years") == 1) else None   #  O5: a modelled indexed contract pays its contract charges
            sleeve, kind, dom, gres = "annuity", "annuity", "10", {}
            er = va_er if va_legs else (float(idx_er) if idx_er is not None else float(a["expense_ratio"]))
        elif t in deposits:              # optengine D9: own deposit / CD (own rate, no market exposure)
            sleeve, kind, er, dom, gres = "cash", "deposit", 0.0, "05", {}
        elif t in blends:                #  X5a: sleeve / domain of the blend's largest component; an individual security
            top = max(blends[t]["weights"], key=blends[t]["weights"].get)       # has no expense ratio
            sleeve, kind, er, dom, gres = uu.sleeve.get(top, ""), "proxy_blend", 0.0, uu.domain.get(top, ""), {}
        else:   # CI proxies with no data of their own
            sleeve = {"VFIFX": "target_date", "CASH_SWEEP": "cash"}[t]
            kind, er, dom = "fund", np.nan, cfg["proxy_domains"][t]
            gres = None
        if t in ("VFIFX", "CASH_SWEEP"):
            er = float(intake.lots.loc[intake.lots.instrument == t, "expense_ratio"].iloc[0])
            sleeve = {"VFIFX": "target_date", "CASH_SWEEP": "cash"}[t]
            dom = cfg["proxy_domains"][t]
            gres = gate_check(t, kind, sleeve, dom, vol.get(t, np.nan), False, np.nan, t == "VFIFX", ctx, cfg)
        gate_ok = all(v[0] for v in gres.values())
        if t in intake.annuities or t in deposits or t in blends:
            gate_ok = True      # held / proposed contract: not bought by the optimizer (no annuity in the universe)
        gate_why = "; ".join(f"{STEP_NAMES[k]}: {v[1]}" for k, v in gres.items() if not v[0])
        elig = sorted({b for (sl_, b), ts in sel.items() if t in ts})
        if t in reserve_added and "taxable" not in elig:
            elig.append("taxable")
        if not gate_ok or t in deposits or t in blends:   # D9 deposit / X5a blend: kept or sold, never bought
            elig = []
        beta = ({k: w for k, w in vf.items()} if t == "VFIFX" else dict(blends[t]["weights"]) if t in blends
                else (dict(va_legs) if va_legs else ({} if (t in intake.annuities or t in deposits) else {t: 1.0})))
        rows.append({"instrument": t, "sleeve": sleeve, "kind": kind, "domain": dom, "expense_ratio": er,
                     "is_ci_holding": t in set(intake.lots.instrument), "is_pi_holding": t in set(intake.pi_holdings.instrument),
                     "shortlisted": t in short, "in_plan_menu": True, "is_annuity": t in intake.annuities,
                     # v3.2 (master plan, funds only): single stocks may be held or sold, never bought
                     "eligible_accounts": elig,
                     "buy_allowed": bool(elig) and not (cfg.get("funds_only_buys", True) and kind == "stock"),
                     "persona_gate_pass": gate_ok,
                     "persona_block_reason": gate_why, "beta": beta,
                     "is_stock": kind == "stock", "is_crypto": sleeve == "bitcoin",
                     "is_reserve": sleeve in cfg["reserve_sleeves"] and not (bool(cfg.get("reserve_excludes_etfs")) and t in uu.index and bool(uu.loc[t, "is_etf"])),
                     "volatility": vol.get(t, np.nan), "annual_cost": uu.annual_cost.get(t, np.nan),
                     "score": uu.score.get(t, np.nan),
                     "tax_drag": uu.tax_drag.get(t, np.nan), "dist_yield": uu.dist_yield.get(t, np.nan)})
    inst = pd.DataFrame(rows)
    funnel = []
    n = len(u)
    funnel.append({"step": "0 tickers in asset data", "surviving": n, "active": True})
    for k in range(1, N_STEPS + 1):
        sub = lg[lg.step == STEP_NAMES[k]]
        if sub.empty:           # gate switched off: everybody carries through
            funnel.append({"step": STEP_NAMES[k] + " (not applied)", "surviving": funnel[-1]["surviving"], "active": False})
        else:
            funnel.append({"step": STEP_NAMES[k], "surviving": int(sub.passed.sum()),
                           "active": True})
    funnel = pd.DataFrame(funnel)
    u["char_split"] = u.instrument.map(splits)
    return ScreeningResult(instruments=inst, universe=u, log=lg, clusters=clusters, corr=corr, funnel=funnel,
                           criteria=ctx["criteria"], persona_ctx={k: v for k, v in ctx.items() if k != "criteria"},
                           step12=breakdown, step12_ctx=s12ctx)


def va_market_row(a: dict, uu) -> tuple[dict, float | None]:
    """ O4: the market row of a held variable annuity: -> ({ticker: weight} over the fund mix the contract holds, restricted to tickers that have data here and renormalised; the expense ratio the optimiser subtracts), or ({}, None).
    The expense ratio = the contract charges (M&E, administration, rider, and the sub-account fee when the allocation is the package's default) + the funds' own expense ratios when the allocation is the client's:
    the optimiser subtracts an expense ratio from every fund's expected return, so the annuity is charged what the same funds held directly would be, plus the contract charges (checked by tests/test_annuities.py)."""
    bl = a.get("va_blend")
    if not bl or a.get("va_contract_charge") is None:
        return {}, None
    legs = {k: float(w) for k, w in bl.items() if k in uu.index and float(w) > 0}
    tot = sum(legs.values())
    if tot <= 0:
        return {}, None
    legs = {k: w / tot for k, w in legs.items()}
    er_legs = 0.0 if a.get("va_unknown_allocation") else sum(w * float(uu.expense_ratio.get(k, 0.0) or 0.0) for k, w in legs.items())
    return legs, float(a["va_contract_charge"]) + er_legs


def lg_pass(log: list, t: str, steps) -> list:
    """Pass flags of instrument t for the given steps (a step with no row for t counts as passed)."""
    names = {STEP_NAMES[k] for k in steps}
    return [r["passed"] for r in log if r["instrument"] == t and r["step"] in names]


def rows_reason(s12ctx: dict, t: str) -> str:
    return s12ctx.get("removed", {}).get(t, "no eligible bucket")
