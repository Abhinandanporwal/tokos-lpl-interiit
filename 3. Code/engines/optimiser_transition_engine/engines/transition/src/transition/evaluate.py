"""The evaluator: prices a plan from scratch and writes the itemised ledger. The ONLY place a cost is computed for reporting (decision D30).
Independent of the solver's numbers: it re-derives every line from the plan (sells per lot, buys per cell, annuity exits).
Also checks: dollar conservation to the cent, PI weights met, no negative holdings.
"""
from .costs import CASH
from .solve import COM_KINDS, exact_tax, gains, loss_lot

CHECK_EPS = 0.02
TAX_EXCESS_TOL = 5.0         # dollars: the most a plan may withhold above the tax due (the plan's response to the tax can jump; the excess is refunded outside the portfolio and reported)


def evaluate(P, plan, scn=None, check=True, irmaa=False):
    cost, scn_own = P.cost, P.cfg.scenario
    scn = scn or scn_own
    L = []  # ledger lines

    def line(cat, amt, rule, basis, who="", note=None):
        if abs(amt) > 1e-9 or note:
            L.append({"category": cat, "amount_usd": round(amt, 4), "rule_id": rule, "basis": basis, "scope": who, "scenario": scn, "flag": note})
    sells = plan.sells
    sold_cell = {}
    for i, s in sells.items():
        l = P.lots[i]
        key = (l.acct, l.sym)
        sold_cell[key] = sold_cell.get(key, 0.0) + s
        h = cost.half_spread(l.sym, scn)
        if l.sym != CASH and h > 0:
            sr = cost.prod[l.sym]["spread_rule"]
            line("spread", s * h, sr, "half of the full spread, sell leg", "%s/%s" % (P.accounts[l.acct].aid, l.lid))
        if l.exit_rate > 0:
            ch = l.exit_rate * max(0.0, s - l.free_pct * l.v)
            line("exit_charge", ch, "X05" if l.ptype in ("fixed_annuity", "variable_annuity", "indexed_annuity") else "exit_terms", "CI exit_terms schedule on valuation date", "%s/%s" % (P.accounts[l.acct].aid, l.lid))
    for (a, sym), amt in sold_cell.items():
        if sym == CASH or amt <= 0:
            continue
        if scn == "against" and cost.kind(sym) in COM_KINDS:
            c = cost.against_sell_commission(amt)
            line("trade_charge", c, "X02", "against case: 1.5% of amount, minimum $30, REPLACES the SAM charge", "%s/%s sell" % (P.accounts[a].aid, sym))
        else:
            tc = cost.trade_charge(sym, scn)
            line("trade_charge", tc, {"mutual_fund": "T04", "money_market_fund": "T04", "etf": "T02/T03"}.get(cost.kind(sym), "T01"), "SAM transaction charge per sale", "%s/%s sell" % (P.accounts[a].aid, sym))
    for (a, sym), amt in plan.buys.items():
        if amt <= 0:
            continue
        h = cost.half_spread(sym, scn)
        if sym != CASH and h > 0:
            line("spread", amt * h, cost.prod[sym]["spread_rule"], "half of the full spread, buy leg", "%s/%s buy" % (P.accounts[a].aid, sym))
        tc = cost.trade_charge(sym, scn)
        line("trade_charge", tc, {"mutual_fund": "T04", "money_market_fund": "T04", "etf": "T02/T03"}.get(cost.kind(sym), "T01"), "SAM transaction charge per purchase", "%s/%s buy" % (P.accounts[a].aid, sym))
    ann_inflow = [0.0] * len(P.accounts)
    ann_value_in = 0.0
    for an, ex in zip(P.annuities, plan.ann_exit):
        if ex:
            bonus = an.bonus_rate * an.v                                                              #  T2 (synthetic package; 0 without it)
            mva_cost = -an.mva_factor * max(0.0, an.v - an.free * an.full_v)                          #  T4: > 0 a cost, < 0 a credit that is netted into the surrender charge (a positive MVA is limited to it)
            line("surrender_charge", an.charge - bonus - max(mva_cost, 0.0), "X05", (("the insurer's QUOTED cash surrender value $%.2f replaces the schedule (charge = stated value - quote; any bonus recapture and market value adjustment are inside it)" % an.quote) if an.quote is not None else ("CI annuity exit_terms; free-withdrawal applied to the %s%s" % ("full surrender" if an.frac >= 1.0 else "partial surrender (%.4g%% of the contract)" % (100 * an.frac), "; net of a positive market value adjustment" if mva_cost < 0 else ""))), an.hid)
            line("bonus_recapture", bonus, "X05", "premium bonus taken back by the insurer on an early exit (synthetic vesting rule, SYNTHETIC_ANNUITY_LONGEVITY v2.1)", an.hid)
            line("market_value_adjustment", max(mva_cost, 0.0), "X05", "negative market value adjustment of the contract (synthetic Treasury curve history, SYNTHETIC_ANNUITY_LONGEVITY v2.1)", an.hid)
            if an.given_up:                                                                         #  T3: the data is in the answer key `value_given_up`; this is only a readable note
                gu = an.given_up
                note = "info:value given up by exiting %s (NOT a transition cost, see value_given_up): %s of about $%.0f (low $%.0f, high $%.0f) [%s]" % (an.hid, gu.get("what"), float(gu.get("value") or 0.0), float(gu.get("low") or 0.0), float(gu.get("high") or 0.0), gu.get("label"))
                L.append({"category": "flag", "amount_usd": 0.0, "rule_id": "X05", "basis": note, "scope": an.hid, "scenario": scn, "flag": note})
            ann_inflow[an.dest] += an.v - an.charge
            ann_value_in += an.v
            for f in an.flags:
                L.append({"category": "flag", "amount_usd": 0.0, "rule_id": "X05", "basis": f, "scope": an.hid, "scenario": scn, "flag": f})
    for a, (rid, fee) in P.acct_fixed.items():
        v = fee
        line("account_fee", v, rid, "outside-firm account transferred to LPL (PROXY schedule)", P.accounts[a].aid)
    dist = plan.meta.get("pretax_taxable", plan.meta.get("pretax_dist", 0.0))                 # the TAXABLE part of the distribution that paid tax (Form 8606)
    tx = exact_tax(P, sells, plan.ann_exit, dist)
    for k, nm in (("fed_ordinary", "tax_federal_ordinary"), ("fed_preferential", "tax_federal_capital_gain"), ("niit", "tax_niit"), ("state", "tax_state"), ("local", "tax_local"), ("early_penalty", "tax_early_withdrawal_penalty")):
        line(nm, tx[k], "tax_model", "marginal tax on the persona's baseline (tax year 2026)", "persona")
    if tx.get("flag"):
        L.append({"category": "flag", "amount_usd": 0.0, "rule_id": "tax_model", "basis": tx["flag"], "scope": "persona", "scenario": scn, "flag": tx["flag"]})
    total = sum(x["amount_usd"] for x in L if x["category"] != "flag")
    by = {}
    for x in L:
        if x["category"] != "flag":
            by[x["category"]] = by.get(x["category"], 0.0) + x["amount_usd"]
    # ------------------------------------------------------------ post-transition holdings and checks
    K = {}
    for i, l in enumerate(P.lots):
        K[(l.acct, l.sym)] = K.get((l.acct, l.sym), 0.0) + l.v - sells.get(i, 0.0)
    for c, v in plan.buys.items():
        K[c] = K.get(c, 0.0) + v
    post = {c: v for c, v in K.items() if v > 1e-9}
    T = sum(post.values())
    cout = plan.meta.get("funding", {}).get("outside_cash", 0.0)
    v_in = P.v_base + ann_value_in - P.outflow_total               # a purchased annuity's premium left the portfolio before the weights apply (D113)
    M = max(P.moves_tax.get("total", 0.0), 0.0) if P.moves_tax else 0.0
    paid_tax = max(M + tx["total"], 0.0)                 # tax actually DUE in cash: the moves' tax plus the weights stage's (a net refund arrives outside the portfolio)
    paid_total = cout + sum(plan.meta.get("funding", {}).get("accounts", {}).values())          # cash that LEFT the portfolio to pay it
    withheld_excess = paid_total - paid_tax if paid_total > 0 or paid_tax > 0 else 0.0          # the tax response of the plan can jump, so no exact fixed point may exist: a small over-withholding comes back outside the portfolio (like a refund)
    expected_T = v_in - (total - tx["total"] + (paid_total if abs(withheld_excess) <= TAX_EXCESS_TOL + CHECK_EPS else paid_tax) - cout)
    checks = {}
    if check and scn == scn_own:
        checks["conservation_gap_usd"] = round(T - expected_T, 4)
        checks["conservation_ok"] = abs(T - expected_T) <= max(CHECK_EPS, 1e-6 * v_in)
        checks["outside_cash_within_tax_paid"] = cout <= paid_tax + CHECK_EPS            # outside cash can only pay tax, never top up the portfolio
        dev_usd = max(P.cfg.pi_tolerance_weight * v_in, P.cfg.pi_tolerance_usd)
        worst_usd, nonpi = 0.0, 0.0
        if P.pi_accounts is None:
            for sym, w in P.pi.items():
                got = sum(v for (a, s), v in post.items() if s == sym)
                worst_usd = max(worst_usd, abs(got - w * T))
        else:                                                                    #: each account's own mix
            for ai, shares in P.pi_accounts.items():
                held = sum(v for (a, s), v in post.items() if a == ai and s in P.pi)
                for sym in P.pi:
                    worst_usd = max(worst_usd, abs(post.get((ai, sym), 0.0) - shares.get(sym, 0.0) * held))
            worst_usd = max([worst_usd] + [v for (a, s), v in post.items() if a not in P.pi_accounts])
        for (a, s), v in post.items():
            if s not in P.pi:
                nonpi = max(nonpi, v)
        checks["max_weight_error"] = worst_usd / T if T > 0 else 1.0
        checks["max_weight_deviation_usd"] = worst_usd
        noise = 0.0 if plan.meta.get("polished", True) else 0.5 * len(P.accounts)         # an UNPOLISHED plan (the LP polish failed) dropped sub-dollar big-M noise buys: up to half a dollar per account
        checks["pi_reached"] = worst_usd <= dev_usd + 0.05 + noise and nonpi <= 1e-6
        checks["min_holding_usd"] = min(K.values()) if K else 0.0                           # diagnostic: the smallest holding after the plan
        checks["no_negative_holdings"] = all(v >= -0.005 for v in K.values())               # half a cent: the solver leaves -3e-8 dollars of noise on large plans (D107); money is in cents
        # the user's premise 'we never sell and rebuy the same product' (wash sale lives in the tax engine): no loss lot is sold while the same product is bought
        sold_loss = {P.lots[i].sym for i, s in sells.items() if s > 1e-9 and loss_lot(P.lots[i])}
        bought = {sym for (a, sym), v in plan.buys.items() if v > 1e-6}
        checks["no_loss_sale_with_rebuy"] = not (sold_loss & bought)
        checks["tax_withheld_excess_usd"] = round(withheld_excess, 4)
        checks["tax_funded_by_the_portfolio"] = -max(CHECK_EPS, 1e-6 * v_in) <= withheld_excess <= TAX_EXCESS_TOL      # every tax dollar came out of an account (or outside cash, if switched on); a tiny excess is refunded outside
    # embedded gain left behind (deferred tax is NOT free: constraint 24)
    egs = egl = 0.0
    for i, l in enumerate(P.lots):
        if l.taxable:
            keep = l.v - sells.get(i, 0.0)
            g = keep * (1.0 - l.basis_ratio)
            if l.long_term:
                egl += g
            else:
                egs += g
    irmaa_info = None                                            # D151 (only for the FINAL answer: irmaa=True): information only, never in the total (one-owner rule: the surcharge is a cost of year +2, owned by the later-year projection)
    try:
        if not irmaa:
            raise LookupError("not asked")
        from .irmaa import info as _irmaa_info
        from .solve import fixed_events
        from .taxmodel import Events as _Ev, tax as _tax
        gs_, gl_ = gains(P, sells)
        o_, n_, pen_ = fixed_events(P, plan.ann_exit)
        agi1 = _tax(P.tp, P.base, _Ev(st=gs_, lt=gl_, ordinary=o_ + dist, nii_extra=n_, early_dist=pen_, ret_kinds={"ira": dist}))["agi"]
        agi0 = _tax(P.tp, getattr(P, "base_pre", P.base), _Ev())["agi"]
        irmaa_info = _irmaa_info(getattr(P, "medicare_persons", 0), P.base.fs, getattr(P.base, "mfs_lived_apart", False), agi0, agi1, int(str(P.valuation_date)[:4]))
    except LookupError:
        irmaa_info = None
    except Exception as e_:
        irmaa_info = {"included_in_total": False, "error": "%s: %s" % (type(e_).__name__, str(e_)[:100])}
    return {"ledger": L, "total_one_off_cost": total, "by_category": by, "net_value_after_costs": T, "post_positions": post, "tax": tx, "irmaa_info": irmaa_info,
            "outside_cash_used": cout, "checks": checks, "carried_forward": {"embedded_gain_short_term": egs, "embedded_gain_long_term": egl}, "scenario": scn}
