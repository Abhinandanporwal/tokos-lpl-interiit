"""M2 (version 2) -- capital-market inputs for the screened shortlist.

  * Monthly total returns of every instrument M3 may hold, on their common window (logged).
  * Ledoit-Wolf constant-correlation covariance on the "base" instruments (those with their own data);
    derived instruments (VFIFX blend, cash sweep) are linear maps: Sigma_ext = B Sigma B'.
  * Black-Litterman. Market weights are public market sizes by broad asset class (reference/market_weights.json,
    each with its source). Each class is represented by a proxy fund; every other instrument gets its
    equilibrium return from its covariance with that market portfolio (Pi = lambda * Sigma * w_mkt), so
    sector sleeves, single stocks and factor funds need no weights of their own. If a proxy sleeve has no
    shortlisted fund (e.g. REIT funds lost to REIT stocks), the best fund of that sleeve that passed screens
    1-5 is added as a proxy-only, non-buyable instrument.
  * Views as in version 1 (bond, TIPS, US equity building blocks from data; relative intl view synthetic).
  * Yearly tax drag per instrument from the M1 character split and the M4 marginal rates.
  * Bootstrapped one-year scenarios, mean-adjusted to the BL means.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .io_utils import latest
from .synthetic import val

DERIVED = {"VFIFX", "CASH_SWEEP"}


@dataclass
class MarketInputs:
    base_assets: list
    instruments: list
    monthly_base: pd.DataFrame
    B: pd.DataFrame
    sigma_base: pd.DataFrame
    sigma: pd.DataFrame
    lw_delta: float
    rf: float
    bl: dict
    mu: pd.Series
    er: pd.Series
    yields: pd.DataFrame
    drag: pd.Series
    mu_after: pd.DataFrame
    kappa: dict
    scen: np.ndarray
    scen_eval: np.ndarray
    proxy_only: list = field(default_factory=list)
    backfill: pd.DataFrame = None
    window: tuple = ("", "")
    log: list = field(default_factory=list)


def ledoit_wolf_constant_correlation(X: np.ndarray) -> tuple[np.ndarray, float]:
    """Ledoit & Wolf (2004): Sigma = delta*F + (1-delta)*S with a constant-correlation target F."""
    T, N = X.shape
    Xc = X - X.mean(axis=0)
    S = Xc.T @ Xc / T
    sd = np.sqrt(np.diag(S))
    R = S / np.outer(sd, sd)
    rbar = (R.sum() - N) / (N * (N - 1))
    F = rbar * np.outer(sd, sd)
    np.fill_diagonal(F, np.diag(S))
    Y = Xc ** 2
    pi_mat = Y.T @ Y / T - S ** 2
    pi_hat = pi_mat.sum()
    theta = (Xc ** 3).T @ Xc / T - np.diag(S)[:, None] * S
    ratio = np.sqrt(np.outer(1 / np.diag(S), np.diag(S)))          # sqrt(s_jj / s_ii)
    term = ratio * theta + ratio.T * theta.T
    np.fill_diagonal(term, 0.0)
    rho_hat = np.trace(pi_mat) + rbar / 2.0 * term.sum()
    gamma_hat = ((F - S) ** 2).sum()
    delta = float(max(0.0, min(1.0, (pi_hat - rho_hat) / gamma_hat / T)))
    return delta * F + (1 - delta) * S, delta


def stationary_bootstrap(T: int, n: int, horizon: int, mean_block: float, rng) -> np.ndarray:
    p = 1.0 / mean_block
    idx = np.empty((n, horizon), dtype=int)
    idx[:, 0] = rng.integers(0, T, n)
    for h in range(1, horizon):
        new = rng.random(n) < p
        idx[:, h] = np.where(new, rng.integers(0, T, n), (idx[:, h - 1] + 1) % T)
    return idx


def one_year_scenarios(mb: pd.DataFrame, mu_base: pd.Series, B: pd.DataFrame, n: int, block: float, seed: int):
    X = mb.values
    target = (1 + mu_base.values) ** (1 / 12) - 1
    Xi = (X - X.mean(axis=0) + target) @ B.values.T
    idx = stationary_bootstrap(len(X), n, 12, block, np.random.default_rng(seed))
    return np.prod(1 + Xi[idx], axis=1) - 1


def backfill_short_histories(monthly: pd.DataFrame, base: list, screen, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """User decision (12 Nov 2026): before a shorter-history instrument's first month, use its sleeve benchmark
    fund scaled by beta, plus a resampled residual from the overlap so idiosyncratic risk is kept.

    benchmark = the fund in the same sleeve, with data for the whole window and that passed screens 1-4, with the
    highest correlation over the overlap. r_t = alpha + beta * r_bench,t + e_t (e drawn from overlap residuals)."""
    R = monthly.copy()
    R = R.loc[R.notna().mean(axis=1) >= 0.5].loc[lambda d: d.index >= d.index[0]]
    R = R.loc[R.index[0]:]
    u = screen.universe.set_index("instrument")
    passed4 = set(screen.log[(screen.log.step == "4 liquidity") & screen.log.passed].instrument)
    start = R.index[0]
    full = [c for c in R.columns if R[c].first_valid_index() == start and R[c].notna().all()]
    rng = np.random.default_rng(cfg["seed"] + 7)
    rows = []
    for t in base:
        f = R[t].first_valid_index()
        if f is None or f == start:
            continue
        sl = u.sleeve.get(t, "")
        pool = [c for c in full if c in u.index and u.loc[c, "sleeve"] == sl and u.loc[c, "kind"] == "fund"
                and c in passed4 and c != t]
        if not pool:
            rows.append({"instrument": t, "first_month": f"{f:%Y-%m}", "benchmark": "", "beta": np.nan,
                         "months_filled": 0, "note": f"no full-history fund in sleeve {sl}: not backfilled"})
            continue
        ov = R.loc[f:, [t] + pool].dropna()
        bench = ov[pool].corrwith(ov[t]).idxmax()
        x, y = ov[bench].values, ov[t].values
        beta = float(np.cov(x, y, ddof=0)[0, 1] / np.var(x))
        alpha = float(y.mean() - beta * x.mean())
        resid = y - alpha - beta * x
        miss = R.index[R.index < f]
        R.loc[miss, t] = alpha + beta * R.loc[miss, bench].values + rng.choice(resid, size=len(miss), replace=True)
        rows.append({"instrument": t, "first_month": f"{f:%Y-%m}", "benchmark": bench, "beta": beta,
                     "corr_overlap": float(np.corrcoef(x, y)[0, 1]), "months_filled": len(miss),
                     "note": "backfilled (beta x sleeve fund + resampled residual)"})
    return R, pd.DataFrame(rows)


def choose_proxies(screen, market_weights: dict) -> tuple[dict, list, list]:
    """class -> instrument. Prefers a shortlisted fund, then a carried fund, then the best fund that passed
    screens 1-5 (added as proxy-only)."""
    inst = screen.instruments
    u = screen.universe.set_index("instrument")
    passed5 = set(screen.log[(screen.log.step == "5 tax efficiency") & screen.log.passed].instrument)
    out, proxy_only, notes = {}, [], []
    for cls, spec in market_weights["classes"].items():
        sl = spec["proxy_sleeve"]
        cand = inst[(inst.sleeve == sl) & (inst.kind != "stock")]
        short = cand[cand.shortlisted]
        if len(short):
            t = short.sort_values("annual_cost").instrument.iloc[0]
            how = "shortlisted fund"
        elif len(cand):
            t = cand.instrument.iloc[0]
            how = "carried CI/plan fund"
        else:
            pool = u[(u.sleeve == sl) & (u.kind != "stock") & u.index.isin(passed5)]
            if pool.empty:
                notes.append(f"{cls}: no fund in sleeve {sl}; class left out of the market portfolio")
                continue
            t = min(pool.index, key=lambda x: (round(pool.loc[x, "annual_cost"], 4), pool.loc[x, "volatility"]))
            proxy_only.append(t)
            how = "proxy-only (passed screens 1-5, not buyable)"
        out[cls] = t
        notes.append(f"{cls} ({spec['value_tn']:.2f} tn) -> {t} [{how}]")
    return out, proxy_only, notes


def run_m2(screen, monthly: pd.DataFrame, series: dict, rates: dict, tau_ret: float, market_weights: dict,
           syn: dict, cfg: dict, annuities: dict | None = None, *, drag_fn, deposits: dict | None = None) -> MarketInputs:
    """annuities: {instrument: facts} from M0 (v3.1). An annuity has no market exposure: its B row is zero and its
    return is the contract crediting rate (base case set by the user: config['annuity']['crediting_rate_base'])."""
    log = []
    annuities = annuities or {}
    deposits = deposits or {}   # optengine D9: {DEP_<holding_id>: {"r12":...}}: zero exposure, own 12-month return
    crediting = cfg["annuity"]["crediting_rate_base"]
    proxies, proxy_only, pnotes = choose_proxies(screen, market_weights)
    inst_df = screen.instruments
    instruments = list(inst_df.instrument) + [t for t in proxy_only if t not in set(inst_df.instrument)]
    #  X5a: a held CI labelled-proxy blend is a derived instrument like VFIFX (its beta = the blend weights)
    blends = {t: b for t, b in zip(inst_df.instrument, inst_df.beta) if t in set(inst_df.instrument[inst_df.kind == "proxy_blend"])}
    base = [t for t in instruments if t not in DERIVED and t not in annuities and t not in deposits and t not in blends]
    vf = val(syn, "vfifx_proxy_weights")
    cash_proxy = val(syn, "cash_sweep_proxy")["return_series"]
    va_rows = {t: dict(b) for t, b in zip(inst_df.instrument, inst_df.beta) if t in annuities and b}      #  O4: held variable annuities that move with their sub-accounts' funds
    # v3.2: the cash proxy (SGOV) may not be shortlisted; without it B gains a column sigma_base lacks
    for k in list(vf) + ([cash_proxy] if "CASH_SWEEP" in instruments else []) + [k for b in blends.values() for k in b] + [k for b in va_rows.values() for k in b]:
        if k not in base:
            base.append(k)

    # backfill shorter histories (user decision), then the common window
    R, backfill = backfill_short_histories(monthly, base, screen, cfg)
    R = R[base]
    start = max(R[c].first_valid_index() for c in base)
    mb = R.loc[start:].dropna()
    short = [c for c in base if monthly[c].first_valid_index() == start]
    log.append(f"Common window {mb.index[0]:%Y-%m} to {mb.index[-1]:%Y-%m} ({len(mb)} months); "
               f"set by {', '.join(short)}")

    B = pd.DataFrame(0.0, index=instruments, columns=base)
    for t in instruments:
        if t == "VFIFX":
            for k, w in vf.items():
                B.loc[t, k] = w
        elif t == "CASH_SWEEP":
            B.loc[t, cash_proxy] = 1.0
        elif t in blends:
            for k, w in blends[t].items():
                B.loc[t, k] = w
        elif t in va_rows:          #  O4: a variable annuity has the market exposure of the funds it holds (its contract charges are the expense ratio the optimiser subtracts)
            for k, w in va_rows[t].items():
                B.loc[t, k] = w
        elif t in annuities or t in deposits:
            pass                    # zero row: no market exposure
        else:
            B.loc[t, t] = 1.0

    S_m, delta = ledoit_wolf_constant_correlation(mb.values)
    # v3.3 guard: `B.loc[t, k] = w` silently ADDS a column when k is not in `base` (pandas), which later shows up as a
    # matrix-size mismatch (bug 7). Fail here, with the names, instead.
    if list(B.columns) != list(base):
        raise ValueError(f"M2: exposure matrix B has columns not in the base set: {sorted(set(B.columns) - set(base))}")
    sigma_base = pd.DataFrame(S_m * 12, index=base, columns=base)
    sigma = pd.DataFrame(B.values @ sigma_base.values @ B.values.T, index=instruments, columns=instruments)
    log.append(f"Ledoit-Wolf constant-correlation shrinkage delta = {delta:.3f} ({len(base)} base instruments)")

    rf_pct, rf_date = latest(series["treasury"], "treasury_par_yield_curve:par_3mo_pct")
    rf = rf_pct / 100
    log.append(f"r_f = 3-month Treasury par yield {rf_pct:.2f}% on {rf_date} [DATA]")

    # ---------------- Black-Litterman over all base instruments, cash excluded
    cash_like = [t for t in base if inst_df.set_index("instrument").sleeve.get(t, "") == "cash"]
    risky = [t for t in base if t not in cash_like]
    S = sigma_base.loc[risky, risky].values
    w = pd.Series(0.0, index=risky)
    for cls, t in proxies.items():
        if t in w.index:
            w[t] += market_weights["classes"][cls]["value_tn"]
    w = w / w.sum()
    lam = val(syn, "market_risk_premium") / float(w.values @ S @ w.values)
    pi = pd.Series(lam * S @ w.values, index=risky)

    # views
    bv = val(syn, "bl_views")
    y5, d5 = latest(series["treasury"], "treasury_par_yield_curve:par_5yr_pct")
    ry5, dr5 = latest(series["tips"], "treasury_real_yield_curve:real_5yr_pct")
    be5, db5 = latest(series["tips"], "breakeven_inflation:T5YIE_pct")
    u = screen.universe.set_index("instrument")
    us_eq, agg = proxies.get("us_equity"), proxies.get("us_taxable_bonds")
    tips_t = (inst_df[(inst_df.sleeve == "tips") & inst_df.shortlisted].sort_values("annual_cost").instrument.tolist() or [None])[0]
    intl_t = "VXUS" if "VXUS" in risky else proxies.get("intl_developed")
    rows, q, conf, tbl = [], [], [], []

    def add(name, wts, value, c, how):
        p = pd.Series(0.0, index=risky)
        for k, x in wts.items():
            p[k] = x
        rows.append(p.rename(name))
        q.append(value)
        conf.append(c)
        tbl.append({"view": name, "Q_excess": value, "confidence": c, "how": how})

    if agg:
        add(f"{agg} (US bonds)", {agg: 1}, y5 / 100 - rf, bv["confidence"]["BND"],
            f"5-yr Treasury {y5:.2f}% ({d5}) - 3-mo bill {rf*100:.2f}% [DATA]; confidence SYNTHETIC")
    if tips_t:
        add(f"{tips_t} (TIPS)", {tips_t: 1}, ry5 / 100 + be5 / 100 - rf, bv["confidence"]["SCHP"],
            f"5-yr real {ry5:.2f}% ({dr5}) + 5-yr breakeven {be5:.2f}% ({db5}) - bill [DATA]; confidence SYNTHETIC")
    if us_eq:
        dy = u.dist_yield.get(us_eq, np.nan)
        g = bv["us_real_earnings_growth"]
        add(f"{us_eq} (US equity)", {us_eq: 1}, dy + g + be5 / 100 - rf, bv["confidence"]["VTI"],
            f"{us_eq} 12-m yield {dy*100:.2f}% [DATA] + real growth {g*100:.1f}% [SYNTHETIC] + breakeven - bill")
    if us_eq and intl_t:
        add(f"{intl_t} minus {us_eq}", {intl_t: 1, us_eq: -1}, bv["intl_minus_us_excess_return"],
            bv["confidence"]["VXUS_minus_VTI"], "relative view, value and confidence SYNTHETIC")
    P = pd.DataFrame(rows)
    Qs = pd.Series(q, index=P.index)
    cs = pd.Series(conf, index=P.index)
    tau = cfg["bl_tau"]
    Pm = P[risky].values
    omega = np.diag([(1 - c) / c * tau * float(p @ S @ p) for p, c in zip(Pm, cs.values)])
    tS_inv = np.linalg.inv(tau * S)
    M = np.linalg.inv(tS_inv + Pm.T @ np.linalg.inv(omega) @ Pm)
    mu_ex = pd.Series(M @ (tS_inv @ pi.values + Pm.T @ np.linalg.inv(omega) @ Qs.values), index=risky)
    bl = {"lambda": lam, "w_mkt": w, "pi": pi, "mu_excess": mu_ex, "P": P, "Q": Qs, "confidence": cs,
          "views_table": pd.DataFrame(tbl), "proxies": proxies, "proxy_notes": pnotes}
    log.append(f"Black-Litterman: lambda = {lam:.2f}, tau = {tau}; market portfolio on {len(proxies)} class proxies")

    mu_base = pd.Series(rf, index=base)
    mu_base[risky] = rf + mu_ex
    #: sleeves with no cash flows take the decider's long-run average, not the market prior's premium (config market_model.expected_return_anchors)
    anchors = cfg.get("expected_return_anchors") or {}
    by_domain = anchors.get("_by_domain") or {}
    sleeve_of = {t: (sl or by_domain.get(str(dom), "")) for t, sl, dom in zip(u.index, u.sleeve.fillna(""), u.domain.fillna(""))}
    sleeve_of.update({t: sl for t, sl in zip(inst_df.instrument, inst_df.sleeve.fillna("")) if sl})
    anchored = {}
    for t in risky:
        a = anchors.get(sleeve_of.get(t, "")) if not str(sleeve_of.get(t, "")).startswith("_") else None
        if not a:
            continue
        if a["rule"] == "cash":
            mu_base[t] = rf
        elif a["rule"] == "real_compound":
            mu_base[t] = (1 + a["value"]) * (1 + be5 / 100) - 1 + 0.5 * float(sigma_base.loc[t, t])
        else:
            raise ValueError(f"M2: unknown expected_return_anchors rule {a['rule']!r} for sleeve {sleeve_of.get(t)!r}")
        anchored[t] = (sleeve_of.get(t), a["rule"], float(rf + mu_ex[t]), float(mu_base[t]))
    if anchored:
        log.append("Expected-return anchors (V15, as the decider): " + "; ".join(
            f"{t} ({sl}, {rule}) {before:.2%} -> {after:.2%}" for t, (sl, rule, before, after) in anchored.items()))
    bl["anchored"] = anchored
    mu = pd.Series(B.values @ mu_base.values, index=instruments)
    for t in annuities:
        if t in va_rows:
            continue                                                            #  O4: its expected return is its funds' (B @ mu_base above)
        mu[t] = (annuities[t] or {}).get("r_expected", crediting)              #  O4: a fixed annuity's own expected crediting (synthetic package), else the base constant
    for t, d in deposits.items():
        mu[t] = d["r12"]
    if deposits:
        log.append("Deposits (D9): " + "; ".join(f"{t} {d['r12']:.2%}" for t, d in deposits.items()) + " (own rate until maturity, "
                   "then the FDIC national rate for the CD term; no market exposure)")
    if annuities:
        _own = {t: a["r_expected"] for t, a in annuities.items() if (a or {}).get("r_expected") is not None}
        log.append(f"Annuities {', '.join(annuities)}: crediting rate {crediting:.2%} (user decision: base case 0%, 4% in the M7 tornado); "
                   "no market exposure" + ("; V13 (fixed annuities, synthetic package): own expected crediting " + ", ".join(f"{t} {r:.2%}" for t, r in _own.items()) if _own else ""))

    # ---------------- costs, tax drag, after-tax returns
    er = pd.Series({t: (inst_df.set_index("instrument").expense_ratio.get(t, np.nan)) for t in instruments})
    for t in proxy_only:
        er[t] = u.expense_ratio.get(t, np.nan)
    # v3.2: a fund whose expense ratio is found nowhere gets its sleeve's median (SYNTHETIC, logged), never 0
    miss = [t for t in er.index if pd.isna(er[t]) and t not in annuities and t not in deposits and t != "CASH_SWEEP"]
    if miss:
        sl = inst_df.set_index("instrument").sleeve
        known = pd.Series({t: er[t] for t in er.index if pd.notna(er[t])})
        for t in miss:
            peers = known[[k for k in known.index if sl.get(k) == sl.get(t)]]
            er[t] = float(peers.median()) if len(peers) else float(known.median())
        log.append(f"Expense ratio not found for {', '.join(miss)}: sleeve median used (SYNTHETIC)")
    er = er.fillna(0.0)
    splits = {}
    for t in instruments:
        if t == "VFIFX":
            parts = [u.char_split[k] for k in vf]
            splits[t] = {k: sum(wt * p[k] for wt, p in zip(vf.values(), parts)) for k in
                         ["total", "qualified", "nonqual_div", "interest", "treasury_interest", "tax_exempt", "lt_dist", "st_dist"]}
        elif t in blends:
            parts = {k: u.char_split[k] for k in blends[t]}
            splits[t] = {c: sum(w * parts[k][c] for k, w in blends[t].items()) for c in
                         ["total", "qualified", "nonqual_div", "interest", "treasury_interest", "tax_exempt", "lt_dist", "st_dist"]}
        elif t in annuities:
            splits[t] = {k: 0.0 for k in ["total", "qualified", "nonqual_div", "interest", "treasury_interest", "tax_exempt",
                                          "lt_dist", "st_dist"]}
        elif t in deposits:              # bank interest, fully ordinary
            splits[t] = {**{k: 0.0 for k in ["qualified", "nonqual_div", "treasury_interest", "tax_exempt", "lt_dist",
                                             "st_dist"]}, "total": deposits[t]["r12"], "interest": deposits[t]["r12"]}
        elif t == "CASH_SWEEP":
            s0 = dict(u.char_split[val(syn, "cash_sweep_proxy")["return_series"]])
            s0["interest"] += s0["treasury_interest"]      # a bank sweep pays bank interest, not Treasury interest
            s0["treasury_interest"] = 0.0
            splits[t] = s0
        else:
            splits[t] = u.char_split[t]
    yields = pd.DataFrame(splits).T
    drag = pd.Series({t: drag_fn(splits[t]) for t in instruments})   # optengine: TaxModel.drag
    fee = 0.0      # v3.2: advisory fees are charged per position (kept vs moved dollars) in M3/M6, not here
    mu_after = pd.DataFrame({"taxable": mu - er - fee - drag, "tax_deferred": mu - er - fee, "tax_free": mu - er - fee,
                             "nq_annuity": mu - er - fee})
    # kappa = after-tax value of $1 in each bucket. nq_annuity: gain above basis taxed at tau_ret on withdrawal; a contract
    # bought today has basis = value, so kappa = 1 at purchase (gains are taxed in M6 as they arise).
    kappa = {"taxable": 1.0, "tax_deferred": 1.0 - tau_ret, "tax_free": 1.0, "nq_annuity": 1.0}

    scen = one_year_scenarios(mb, mu_base, B, cfg["n_scen_grid"], cfg["block_mean_months"], cfg["seed"])
    scen_eval = one_year_scenarios(mb, mu_base, B, cfg["n_scen_eval"], cfg["block_mean_months"], cfg["seed"] + 1)
    idx_notes = []
    for t in annuities:
        k = instruments.index(t)
        if t in va_rows:
            continue                                                            #  O4: the scenarios already carry its funds' returns through its row of B
        a_ = annuities[t] or {}
        if a_.get("index_terms") is not None and a_.get("index_term_years") == 1 and us_eq in instruments:      #  O5: an indexed contract credits each scenario's index return by its own terms
            from . import synth_link as _sl
            terms = a_["index_terms"]
            q = float(terms.get("dividend_yield") or 0.0)
            ke = instruments.index(us_eq)
            c_grid = _sl.index_credits((1.0 + scen[:, ke]) * (1.0 - q) - 1.0, terms)
            c_eval = _sl.index_credits((1.0 + scen_eval[:, ke]) * (1.0 - q) - 1.0, terms)
            scen[:, k] += c_grid
            scen_eval[:, k] += c_eval
            mu[t] = float(c_grid.mean())
            cov = np.array([np.cov(c_grid, scen[:, j])[0, 1] if scen[:, j].std() > 0 else 0.0 for j in range(scen.shape[1])])     # the contract's variance and covariances from its own credits (the scenarios are yearly: no annualising)
            cov[k] = float(np.var(c_grid, ddof=1))
            sigma.loc[t, :] = cov
            sigma.loc[:, t] = cov
            a_["r_expected"], a_["r_expected_source"] = float(c_grid.mean()), "credit of the one-year scenarios of %s by the contract's terms (%s)" % (us_eq, a_.get("index_terms_source"))
            for col, extra in (("taxable", float(drag[t])), ("tax_deferred", 0.0), ("tax_free", 0.0), ("nq_annuity", 0.0)):
                mu_after.loc[t, col] = mu[t] - er[t] - fee - extra
            idx_notes.append(f"{t}: expected credit {mu[t]:.2%} a year (worst scenario {c_grid.min():.1%}, best {c_grid.max():.1%}) from {terms['strategy'].get('method')} terms {('cap %.1f%%' % (100 * terms['cap'])) if terms.get('cap') is not None else ''}")
            continue
        scen[:, k] += a_.get("r_expected", crediting)
        scen_eval[:, k] += a_.get("r_expected", crediting)
    if va_rows:
        log.append("Variable annuities (V17 O4): " + "; ".join(f"{t} moves like {', '.join('%s %.0f%%' % (k_, 100 * w_) for k_, w_ in b_.items())}, expense ratio {er[t]:.2%} (its contract charges{'' if annuities[t].get('va_unknown_allocation') else ' and its funds'})" for t, b_ in va_rows.items()))
    if idx_notes:
        log.append("Indexed annuities (V17 O5): " + "; ".join(idx_notes) + "; its weekly history for the risk test is its expected credit (flat): a stated limit")
    for t, d in deposits.items():
        k = instruments.index(t)
        scen[:, k] += d["r12"]
        scen_eval[:, k] += d["r12"]
    log.append(f"Scenarios: {cfg['n_scen_grid']} / {cfg['n_scen_eval']} one-year paths (stationary block bootstrap)")
    return MarketInputs(base_assets=base, instruments=instruments, monthly_base=mb, B=B, sigma_base=sigma_base,
                        sigma=sigma, lw_delta=delta, rf=rf, bl=bl, mu=mu, er=er, yields=yields, drag=drag,
                        mu_after=mu_after, kappa=kappa, scen=scen, scen_eval=scen_eval, proxy_only=proxy_only, backfill=backfill,
                        window=(f"{mb.index[0]:%Y-%m}", f"{mb.index[-1]:%Y-%m}"), log=log + pnotes)
