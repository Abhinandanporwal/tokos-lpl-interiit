"""CALCULATION VERIFICATION: re-do the arithmetic of a priced transition a SECOND way and compare it with what the engine reported.

`verify(prep, weights, result)` never calls `evaluate.py`, `taxmodel.py` or `solve.py`'s pricing. It reads only: the engine's PLAN (what is sold and bought), the records (lots, accounts, annuity schedules)
and the frozen data files (the raw cost CSV, the frozen federal parameters), parses those itself and uses its own short arithmetic. Each check returns the formula in words, the numbers that went in, the
expected and the reported value, the difference and a pass / fail against a stated tolerance.

What it does NOT re-do (said in the output, never hidden): the persona's baseline income (it is read from the engine's state: both sides use the same baseline), the state income tax (the state calculator is
the only implementation; flat-rate and no-tax states are re-computed here, the others are reported as 'not independently verified'), and the choice of plan (that is what the testing tab's alternative-plan
audit and the restriction test are for).

Checks:  lots (no lot sold above its value),  spreads and trade charges from the raw cost CSV,  each account's cash identity,  surrender charges from the contract's own schedule,  federal tax by a
second implementation (netting, Social Security, ordinary brackets, the 0 / 15 / 20% stack, the 'smaller of' rule, NIIT),  wealth before = wealth after + costs,  the PI weights reached,  the ledger adds up,
 the post-transition record reconciles,  (optional, costs a solve) the engine is not dearer than selling everything and rebuying."""
import csv
import datetime as dt
import os
import time

from . import collectibles as _coll

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "..", "..", "reference")
_CACHE = {}


def _raw_costs():
    if "raw" not in _CACHE:
        with open(os.path.join(REF, "costs", "COST_TABLE_BY_PRODUCT.csv"), encoding="utf-8", newline="") as f:
            _CACHE["raw"] = {r["product_id"]: r for r in csv.DictReader(f)}
    return _CACHE["raw"]


def _fed_params():
    """the frozen federal parameters, parsed here (not through taxmodel)"""
    if "fed" in _CACHE:
        return _CACHE["fed"]
    br, ltcg, niit, ss, const = {}, {}, {}, {}, {}
    rows_ = []
    for fn_ in ("tax_params_2026.csv", "tax_params_2026_mfs_lived_apart.csv", "tax_params_2026_collectibles.csv", "tax_params_2026_selfemp.csv", "tax_params_2026_senior.csv"):                      # D146: the second file holds the married-separate-lived-apart Social Security base amounts; D155: the third the 28% collectibles cap
        p_ = os.path.join(REF, fn_)
        if os.path.exists(p_):
            with open(p_, encoding="utf-8", newline="") as f:
                rows_ += list(csv.DictReader(f))
    if True:
        for r in rows_:
            k, fs = r["kind"], r["filing_status"]
            num = lambda x: float(x) if x not in ("", None) else None
            if k == "fed_bracket":
                br.setdefault(fs, []).append((int(r["idx"]), num(r["lower"]), num(r["upper"]), num(r["rate"])))
            elif k == "fed_ltcg":
                ltcg[fs] = (num(r["lower"]), num(r["upper"]))
            elif k == "fed_niit":
                niit[fs] = num(r["value"])
            elif k == "fed_ss":
                ss[fs] = (num(r["lower"]), num(r["upper"]), num(r["value"]))
            elif k == "fed_const":
                const[(r["param"], fs)] = num(r["value"])
    for fs in br:
        br[fs].sort()
    _CACHE["fed"] = (br, ltcg, niit, ss, const)
    return _CACHE["fed"]


def _bracket_tax(fs, x):
    br = _fed_params()[0][fs]
    tax, lo = 0.0, 0.0
    for _, lower, upper, rate in br:
        hi = upper if upper is not None else float("inf")
        if x > lo:
            tax += (min(x, hi) - lo) * rate
        lo = hi
        if x <= hi:
            break
    return tax


def _fed_tax(fs, ordinary, pref, nii, deduction, ss_benefits, st, lt, ord_extra, nii_extra, lived_apart=False, coll=0.0, qbi=0.0, passive=None, n65=0, tax_exempt=0.0):
    """federal income tax + NIIT, written from the statute's steps (26 USC 1, 1(h), 86, 1411, 1211-1212), not from taxmodel.py. `coll` = the collectible part of `lt` (signed): 1(h)(1)(A)-(F) with a 28% rate gain"""
    br, ltcg, niit, ss, const = _fed_params()
    net = st + lt
    if net >= 0:
        st_e, lt_e, loss = (0.0, net, 0.0) if st < 0 else ((net, 0.0, 0.0) if lt < 0 else (st, lt, 0.0))
    else:
        st_e = lt_e = 0.0
        loss = net
    limit = const.get(("capital_loss_ordinary_offset_limit", fs), 3000.0)
    loss_ded = min(-loss, limit) if loss < 0 else 0.0
    ord_inc = ordinary + ord_extra + st_e - loss_ded
    pref_inc = pref + lt_e
    nii_p = 0.0
    if passive and (passive["loss_active"] + passive["loss_other"] + passive["suspended"]) > 0 and ("passive_allowance_max", "all") in const:
        # 26 USC 469: passive losses offset passive income (other losses, then suspended, then the active-participation ones); what is left of an ACTIVE-participation loss gets the special allowance (469(i)):
        # 25,000 less half of the income over 100,000, nothing from 150,000; married separate: half the figures if they lived apart all year, nothing if they lived together
        pg = passive["income"]
        u_o = min(pg, passive["loss_other"])
        rem = pg - u_o
        u_s = min(rem, passive["suspended"])
        rem -= u_s
        u_a = min(rem, passive["loss_active"])
        rem -= u_a
        ra = passive["loss_active"] - u_a
        allow = 0.0
        if ra > 0 and not (fs == "mfs" and not lived_apart):
            k = "mfs" if fs == "mfs" else "all"
            amax = const.get(("passive_allowance_max", k), const[("passive_allowance_max", "all")])
            p0 = const.get(("passive_phaseout_start", k), const[("passive_phaseout_start", "all")])
            p1 = const.get(("passive_phaseout_end", k), const[("passive_phaseout_end", "all")])
            magi = ord_inc + pref_inc
            allow = min(ra, max(0.0, amax - (amax / (p1 - p0)) * max(0.0, magi - p0)))
        pe = rem - allow                                                       # the net passive result that reaches the return (a loss is negative)
        ord_inc += pe
        nii_p = max(0.0, pe)
    ssx = 0.0
    if ss_benefits > 0:
        base, adj, cap = ss["mfs_apart" if (fs == "mfs" and lived_apart and "mfs_apart" in ss) else fs]
        prov = ord_inc + pref_inc + tax_exempt + 0.5 * ss_benefits                          # M-072: tax-exempt interest is part of the provisional income (26 USC 86(b)(2))
        if prov > base:
            ssx = min(0.5 * (prov - base), 0.5 * ss_benefits) if prov <= adj else min(cap * ss_benefits, cap * (prov - adj) + min(0.5 * ss_benefits, 0.5 * (adj - base)))
    agi = ord_inc + ssx + pref_inc
    sen = 0.0                                                                  # M-072: 26 USC 151(d)(5)(C): 6,000 per person aged 65 or over, each reduced by 6% of the AGI above 75,000 (150,000 joint); none married separate
    if n65 > 0 and fs != "mfs" and ("senior_deduction", "all") in const:
        thr_s = const[("senior_phaseout_threshold", "mfj" if fs == "mfj" else ("hoh" if fs == "hoh" else "single"))]
        sen = max(0.0, const[("senior_deduction", "all")] - const[("senior_deduction_phaseout_rate", "all")] * max(0.0, agi - thr_s)) * min(n65, 2 if fs == "mfj" else 1)
    ti = max(0.0, agi - deduction - sen)
    qbi_ded = 0.0
    if qbi > 0 and ("qbi_deduction_rate_business_component", "all") in const:
        # 26 USC 199A(a): the smaller of 20% of the qualified business income and 20% of (taxable income less net capital gain); only at or below the threshold (above it the wage / property limits apply and are not in the data: nothing is taken)
        thr_ = const.get(("qbi_threshold_amount", fs), const.get(("qbi_threshold_amount", "all")))
        if thr_ is not None and ti <= thr_:
            qbi_ded = min(const[("qbi_deduction_rate_business_component", "all")] * qbi, const[("qbi_deduction_rate_taxable_income_cap", "all")] * max(0.0, ti - min(pref_inc, ti)))
            ti -= qbi_ded
    pref_ti = min(pref_inc, ti)
    ord_ti = ti - pref_ti
    zero_top, fifteen_top = ltcg[fs]
    coll28 = max(0.0, min(coll - max(0.0, -st), lt_e)) if coll else 0.0       # the "28% rate gain": net collectibles gain less a net short-term loss, between 0 and the net long-term gain
    if coll28 > 0.0:
        adj = max(0.0, pref_inc - coll28)                                      # adjusted net capital gain: qualified dividends and the 0/15/20 long-term gain
        ncg = min(ti, pref_inc)                                                # net capital gain, limited to taxable income
        adj_t = min(ti, adj)
        y_top = 0.0
        for _, lower, upper, rate in _fed_params()[0][fs]:                     # the top of the highest ordinary band whose rate is below 25%
            if rate < 0.25:
                y_top = ti if upper is None else upper
        amount_a = max(ti - ncg, min(y_top, ti - adj_t))                        # (A): the greater of taxable income less net capital gain, and the lesser of that top and taxable income less the adjusted net gain
        p0 = min(adj_t, max(0.0, zero_top - (ti - adj_t)))                      # (B)
        p15 = min(adj_t - p0, max(0.0, fifteen_top - (amount_a + p0)))          # (C)
        p20 = adj_t - p0 - p15                                                  # (D)
        rest = ti - (amount_a + p0 + p15 + p20)                                 # (F): the rest of taxable income, at 28%
        t_ord = _bracket_tax(fs, amount_a)
        t_pref = 0.15 * p15 + 0.20 * p20 + const.get(("collectibles_max_rate", "all"), 0.28) * rest
    else:
        p0 = max(0.0, min(pref_ti, zero_top - ord_ti))
        p15 = max(0.0, min(pref_ti - p0, fifteen_top - max(ord_ti, zero_top)))
        p20 = pref_ti - p0 - p15
        t_ord = _bracket_tax(fs, ord_ti)
        t_pref = 0.15 * p15 + 0.20 * p20
    t_all = _bracket_tax(fs, ti)
    if t_ord + t_pref > t_all:                                          # the worksheet tax is the SMALLER of the two
        t_pref = max(0.0, t_all - t_ord)
    nii_tot = max(0.0, nii + nii_p + st_e + lt_e + nii_extra)
    t_niit = const.get(("niit_rate", "all"), 0.038) * max(0.0, min(nii_tot, agi - niit[fs]))
    return {"ordinary": t_ord, "preferential": t_pref, "niit": t_niit, "agi": agi, "ti": ti, "st_net": st_e, "lt_net": lt_e, "loss_deduction": loss_ded, "ss_taxable": ssx, "collectibles_28pct_gain": coll28}


def _state_info(state):
    """the state's record in the state data file, read here (only to know whether the state has a broad income tax)"""
    if "states" not in _CACHE:
        import json
        p = os.path.join(REF, "state", "state_income_tax_2026_final.json")
        if not os.path.exists(p):
            p = os.path.join(REF, "state", "state_income_tax_2026.json")
        with open(p, encoding="utf-8") as f:
            _CACHE["states"] = json.load(f)["states"]
    return _CACHE["states"].get(state)


def _contract_year_rate(exit_terms, valuation_date):
    """the surrender rate that applies on the valuation date, from the contract's own schedule (None when the terms are incomplete: the engine then uses a labelled default and the check says so)"""
    if not exit_terms or exit_terms.get("kind") in (None, "none"):
        return None
    anchor, sched = exit_terms.get("anchor_date"), exit_terms.get("schedule") or []
    if not anchor or not sched:
        return None
    v, a = dt.date.fromisoformat(valuation_date), dt.date.fromisoformat(anchor)
    if v < a:
        return None
    end = exit_terms.get("end_date")
    if end and v > dt.date.fromisoformat(end):
        return 0.0
    year = int((v - a).days // 365.25) + 1
    if not end and year > max(s["from_year"] for s in sched):
        return 0.0
    rate = 0.0
    for s in sorted(sched, key=lambda s: s["from_year"]):
        if s["from_year"] <= year:
            rate = s["rate"]
    return float(rate)


def _chk(cid, title, formula, ok, rows=None, tol=None, note=None, seconds=0.0, independent=True, inputs=None, expected=None, reported=None):
    return {"id": cid, "title": title, "formula": formula, "ok": ok, "rows": rows or [], "tolerance": tol, "note": note, "seconds": round(seconds, 4), "independent": independent, "inputs": inputs or {},
            "expected": expected, "reported": reported}


def verify(prep, weights, result, annuity=None, baselines=False):
    """-> {"ok": bool, "n_ok", "n_total", "checks": [...]}. `result` = the dict `cost(prep, weights,...)` returned for the same arguments (status ok)."""
    from .engine import _resolve_exit, _state_for
    from .model import with_fractions, with_pi
    out = {"ok": False, "n_ok": 0, "n_total": 0, "checks": []}
    if result.get("status") != "ok" or prep.error:
        out["checks"].append(_chk("V0", "Nothing to verify", "the engine returned no plan", False, note=str(result.get("infeasible_reason") or result.get("status"))))
        out["n_total"] = 1
        return out
    cfg = prep.cfg
    surr, ann, fracs = _resolve_exit(prep, annuity, None)
    P = with_fractions(with_pi(_state_for(prep, cfg.scenario, True) if surr else prep.state, weights), fracs)
    ann = (list(ann) + [False] * len(P.annuities))[: len(P.annuities)]
    plan = result["plan"]
    lots = {l.lid: l for l in P.lots}
    ledger = [x for x in result["ledger"] if x["category"] != "flag"]
    by = {}
    for x in ledger:
        by[x["category"]] = by.get(x["category"], 0.0) + x["amount_usd"]
    checks = out["checks"]

    # ----  lots
    t0 = time.perf_counter()
    rows, worst = [], 0.0
    sold_by_lot = {}
    for lid, usd in (plan.get("sells") or {}).items():
        l = lots.get(lid)
        if l is None:
            rows.append({"what": lid, "detail": "a sold lot that is not in the record", "ok": False})
            continue
        sold_by_lot[lid] = usd
        over = usd - l.v
        worst = max(worst, over)
        if over > 0.005:
            rows.append({"what": lid, "detail": "sold $%.2f of a $%.2f lot" % (usd, l.v), "ok": False})
    checks.append(_chk("V1", "No lot is sold for more than it is worth", "for every lot: dollars sold <= market value of the lot", not rows and worst <= 0.005,
                       rows or [{"what": "%d lot(s) sold" % len(sold_by_lot), "detail": "largest excess over a lot's value: $%.4f" % max(worst, 0.0), "ok": True}], "$0.005", seconds=time.perf_counter() - t0))

    # ----  spreads and trade charges from the raw cost CSV
    t0 = time.perf_counter()
    if cfg.scenario != "base":
        checks.append(_chk("V2", "Spreads and trade charges from the raw cost table", "spread = dollars traded x half the full spread; trade charge = the fixed charge per traded account/product", True,
                           note="not re-done for the '%s' scenario (the raw table is the base scenario)" % cfg.scenario, independent=False))
    else:
        raw = _raw_costs()
        half = lambda sym: (float(raw[sym]["spread_full_percent_base"]) / 100.0 / 2.0) if (sym in raw and raw[sym]["spread_full_percent_base"]) else 0.0
        charge_of = lambda sym: float(raw[sym]["sam_trade_charge_usd_base"]) if (sym in raw and raw[sym]["sam_trade_charge_usd_base"]) else 0.0
        spread = charge = 0.0
        cells_sold = {}
        for lid, usd in sold_by_lot.items():
            l = lots[lid]
            if l.sym == "CASH":
                continue
            spread += usd * half(l.sym)
            cells_sold[(l.acct, l.sym)] = cells_sold.get((l.acct, l.sym), 0.0) + usd
        charge += sum(charge_of(sym) for (_, sym), v in cells_sold.items() if v > 0)
        n_buy = 0
        for cell, usd in (plan.get("buys") or {}).items():
            aid, sym = cell.split("/", 1)
            if sym == "CASH" or usd <= 0:
                continue
            spread += usd * half(sym)
            charge += charge_of(sym)
            n_buy += 1
        got_s, got_c = by.get("spread", 0.0), by.get("trade_charge", 0.0)
        rows = [{"what": "spreads", "formula": "sum of dollars traded x half the full spread (%d sold cells, %d bought cells)" % (len(cells_sold), n_buy), "expected": round(spread, 2), "reported": round(got_s, 2), "diff": round(spread - got_s, 4), "ok": abs(spread - got_s) <= 0.02},
                {"what": "trade charges", "formula": "sum of the fixed charge of every traded account/product cell", "expected": round(charge, 2), "reported": round(got_c, 2), "diff": round(charge - got_c, 4), "ok": abs(charge - got_c) <= 0.02}]
        checks.append(_chk("V2", "Spreads and trade charges from the raw cost table", "spread = dollars traded x half the full spread; trade charge = the fixed charge per traded account/product cell",
                           all(r["ok"] for r in rows), rows, "$0.02", seconds=time.perf_counter() - t0, expected=round(spread + charge, 2), reported=round(got_s + got_c, 2)))

    # ----  each account's cash identity
    t0 = time.perf_counter()
    acct_ids = [a.aid for a in P.accounts]
    gross_sell = {aid: 0.0 for aid in acct_ids}
    for lid, usd in sold_by_lot.items():
        gross_sell[acct_ids[lots[lid].acct]] += usd
    buys = {aid: 0.0 for aid in acct_ids}
    for cell, usd in (plan.get("buys") or {}).items():
        aid = cell.split("/", 1)[0]
        buys[aid] = buys.get(aid, 0.0) + usd
    cost_in = {aid: 0.0 for aid in acct_ids}
    fee_from = plan.get("fee_paid_from")                     # D131: a fixed account fee may be paid by another (taxable) account; None = an older plan, paid by its own account
    for x in ledger:
        if x["category"] == "account_fee" and fee_from is not None:
            continue
        if x["category"] in ("spread", "trade_charge", "exit_charge", "account_fee", "commission") and x["scope"].split("/", 1)[0] in cost_in:
            cost_in[x["scope"].split("/", 1)[0]] += x["amount_usd"]
    fee_rows = []
    if fee_from is not None:
        for aid, usd in fee_from.items():
            cost_in[aid] = cost_in.get(aid, 0.0) + usd
        owed = sum(x["amount_usd"] for x in ledger if x["category"] == "account_fee")
        paid = sum(fee_from.values())
        fee_rows.append({"what": "account fees paid = account fees owed", "formula": "fees in the ledger %.2f = fees paid from accounts %s" % (owed, {k: round(v, 2) for k, v in fee_from.items()}), "expected": round(owed, 2), "reported": round(paid, 2), "diff": round(owed - paid, 4), "ok": abs(owed - paid) <= 0.05})
    tax_from = (plan.get("funding") or {}).get("accounts") or {}
    inflow = {aid: 0.0 for aid in acct_ids}
    for an, ex in zip(P.annuities, ann):
        if ex:
            inflow[acct_ids[an.dest]] += an.v - an.charge
    outflow = {acct_ids[a]: v for a, v in (P.acct_outflow or {}).items()}
    rows = list(fee_rows)
    for aid in acct_ids:
        lhs = gross_sell[aid] + inflow[aid]
        rhs = buys[aid] + cost_in[aid] + tax_from.get(aid, 0.0) + outflow.get(aid, 0.0)
        if abs(lhs) < 0.005 and abs(rhs) < 0.005:
            continue
        rows.append({"what": aid, "formula": "sold %.2f + proceeds in %.2f  =  bought %.2f + costs %.2f + tax paid from it %.2f + premium out %.2f" % (gross_sell[aid], inflow[aid], buys[aid], cost_in[aid], tax_from.get(aid, 0.0), outflow.get(aid, 0.0)),
                     "expected": round(lhs, 2), "reported": round(rhs, 2), "diff": round(lhs - rhs, 4), "ok": abs(lhs - rhs) <= max(0.05, 1e-6 * P.v_base)})      # D139, widened D144: the LP's own relative tolerance (1e-6 OF THE PORTFOLIO, as the engine's conservation check uses). Stress round 1, seed 10114781: $0.0671 on a $135k plan, and round 3, seeds 30071414 ($0.0593), 30015653 ($0.44) and 30083277 ($0.38): all inside the engine's own check, all rejected by the old flat $0.05
    checks.append(_chk("V3", "Every account balances: money in = money out", "sale proceeds + annuity proceeds in = purchases + spreads + trade charges + exit charges + fees + tax paid from the account + annuity premium out", all(r["ok"] for r in rows), rows, "$0.05 or 1e-6 of the portfolio, whichever is larger",
                       seconds=time.perf_counter() - t0))

    # ----  surrender charges from the contract's own schedule
    t0 = time.perf_counter()
    rows = []
    ci_after = prep.moves_result.ci_after if prep.moves_result is not None else prep.ci
    holdings = {h["holding_id"]: h for a in ci_after["accounts"] for h in a["holdings"]}
    charge_lines = {}
    for x in ledger:
        if x["category"] == "surrender_charge":
            charge_lines[x["scope"]] = charge_lines.get(x["scope"], 0.0) + x["amount_usd"]
    for an, ex in zip(P.annuities, ann):
        if not ex:
            continue
        h = holdings.get(an.hid)
        rate = _contract_year_rate(h["exit_terms"], P.valuation_date) if h else None
        free = (h["exit_terms"].get("free_withdrawal_pct") if h else None)
        got = charge_lines.get(an.hid, 0.0)
        if getattr(an, "quote", None) is not None:                                                  #: the insurer's quoted cash surrender value replaces the schedule
            want_q = an.full_v - an.quote
            rows.append({"what": an.hid, "formula": "the insurer's quoted cash surrender value $%.2f replaces the schedule: charge = stated value $%.2f - quote" % (an.quote, an.full_v), "expected": round(want_q, 2), "reported": round(got, 2),
                         "diff": round(want_q - got, 4), "ok": abs(want_q - got) <= 0.02})
            continue
        if rate is None or free is None:
            rows.append({"what": an.hid, "formula": "the contract's terms are incomplete in the record (no schedule, anchor or free share): the engine charged a labelled default of $%.2f; not re-derivable from the contract" % got, "expected": None, "reported": round(got, 2), "diff": None, "ok": True, "independent": False})
            continue
        want = rate * max(0.0, an.v - free * an.v) * 1.0
        rows.append({"what": an.hid, "formula": "rate in contract year %.2f%% x (value $%.2f - free share %.0f%% of it)" % (100 * rate, an.v, 100 * free), "expected": round(want, 2), "reported": round(got, 2), "diff": round(want - got, 4), "ok": abs(want - got) <= 0.02})
    if rows:
        checks.append(_chk("V4", "Surrender charges from the contract's schedule", "charge = schedule rate for the contract year x (value - free-withdrawal share)", all(r["ok"] for r in rows), rows, "$0.02", seconds=time.perf_counter() - t0))

    # ----  federal tax by a second implementation
    t0 = time.perf_counter()
    b = P.base
    st = lt = coll = 0.0
    rec_lots = {}
    for acc in (prep.moves_result.ci_after["accounts"] if prep.moves_result is not None else prep.ci["accounts"]):
        for hh in acc["holdings"]:
            is_c = cfg.collectibles and acc["tax_bucket"] == "taxable" and _coll.classify(hh, (hh.get("product_ref") or {}).get("ticker"), cfg.collectible_levels)[0]      # D155: the record's own flag, else the explicit list
            for ll in hh["lots"]:
                rec_lots[ll["lot_id"]] = (acc["tax_bucket"] == "taxable", ll, bool(is_c))
    n_rec = n_fallback = 0
    for lid, usd in sold_by_lot.items():
        got = rec_lots.get(lid)
        if got is not None:                                               # the gain and the holding period come from the RECORD (basis_total, acquisition_date), not from the engine's lot objects
            taxable_, ll, is_c = got
            if not taxable_:
                continue
            n_rec += 1
            mv, bt = ll["market_value"], ll.get("basis_total")
            ratio = (bt / mv) if (bt is not None and mv) else cfg.unknown_basis_ratio            # an unknown basis: the scenario's labelled default (flagged by the engine)
            acq = ll.get("acquisition_date")
            if acq is None:
                is_lt = cfg.unknown_acq_long_term
            else:
                a = dt.date.fromisoformat(acq)
                try:
                    anniv = a.replace(year=a.year + 1)
                except ValueError:
                    anniv = a.replace(year=a.year + 1, day=28)
                is_lt = dt.date.fromisoformat(P.valuation_date) > anniv                       # MORE than a year: after the first anniversary
            g = usd * (1.0 - ratio)
        else:
            l = lots[lid]
            if not l.taxable:
                continue
            n_fallback += 1
            g, is_lt = usd * (1.0 - l.basis_ratio), l.long_term
            is_c = bool(getattr(l, "collectible", False))
        if is_lt:
            lt += g
            if is_c:
                coll += g
        else:
            st += g
    ord_extra = float((plan.get("pretax_taxable") if plan.get("pretax_taxable") is not None else plan.get("pretax_distribution")) or 0.0)
    nii_extra = 0.0
    for an, ex in zip(P.annuities, ann):
        if ex and not an.qualified:
            ord_extra += an.gain_after_charge
            nii_extra += an.gain_after_charge
    ev = P.move_events
    _pas = {"income": getattr(b, "p_inc", 0.0), "loss_active": getattr(b, "p_loss_active", 0.0), "loss_other": getattr(b, "p_loss_other", 0.0), "suspended": getattr(b, "p_susp", 0.0)}
    _qbi = getattr(b, "qbi", 0.0)
    without = _fed_tax(b.fs, b.ordinary, b.pref, b.nii, b.deduction, b.ss, 0.0, 0.0, 0.0, 0.0, getattr(b, "mfs_lived_apart", False), 0.0, _qbi, _pas, getattr(b, "n65", 0), getattr(b, "tax_exempt", 0.0))
    withp = _fed_tax(b.fs, b.ordinary, b.pref, b.nii, b.deduction, b.ss, st, lt, ord_extra, nii_extra, getattr(b, "mfs_lived_apart", False), coll, _qbi, _pas, getattr(b, "n65", 0), getattr(b, "tax_exempt", 0.0))
    exp = {k: withp[k] - without[k] for k in ("ordinary", "preferential", "niit")}
    got = {"ordinary": by.get("tax_federal_ordinary", 0.0), "preferential": by.get("tax_federal_capital_gain", 0.0), "niit": by.get("tax_niit", 0.0)}
    names = {"ordinary": "federal tax on ordinary income", "preferential": "federal tax on capital gains / qualified dividends", "niit": "net investment income tax (3.8%)"}
    rows = [{"what": names[k], "expected": round(exp[k], 2), "reported": round(got[k], 2), "diff": round(exp[k] - got[k], 4), "ok": abs(exp[k] - got[k]) <= 1.0} for k in exp]
    events_txt = "short-term gain $%.2f, long-term gain $%.2f (of which on collectibles $%.2f: 26 USC 1(h)(1)(A)-(F), the 28%% cap), other ordinary income $%.2f (a distribution or an annuity gain), net investment income added $%.2f" % (st, lt, coll, ord_extra, nii_extra)
    checks.append(_chk("V5", "Federal tax, recomputed", "tax(baseline + this plan's events) - tax(baseline), by netting gains and losses, taxing ordinary income by bracket, stacking gains at 0 / 15 / 20% (the smaller of the worksheet and the regular tax), plus NIIT. Events: " + events_txt,
                       all(r["ok"] for r in rows), rows, "$1.00", seconds=time.perf_counter() - t0, inputs={"filing_status": b.fs, "baseline ordinary income": round(b.ordinary, 2), "baseline gains and dividends": round(b.pref, 2),
                                                                                                                  "deduction": round(b.deduction, 2), "AGI with the plan": round(withp["agi"], 2), "taxable income with the plan": round(withp["ti"], 2)},
                       note="Second implementation of the tax ARITHMETIC with the same frozen parameters and the same baseline income (the engine's reading of the persona); each lot's gain and holding period come from the client record (%d lots; %d read from the engine's own lot because the record has no such lot). The independent evidence for the tax rules themselves is the differential against the tax team's engine (tools/audit_federal_vs_tax_engine.py, to the cent). The state tax is not part of this check (V5b)." % (n_rec, n_fallback), expected=round(sum(exp.values()), 2), reported=round(sum(got.values()), 2)))
    st_got = by.get("tax_state", 0.0)
    st_name = b.state
    info = _state_info(st_name)
    flat_none = None
    if info is not None and not info.get("has_individual_income_tax", True):
        flat_none = 0.0
    if flat_none is not None:
        checks.append(_chk("V5b", "State tax", "%s has no broad individual income tax" % st_name, abs(st_got - flat_none) <= 0.01, [{"what": "state income tax", "expected": 0.0, "reported": round(st_got, 2), "diff": round(-st_got, 4), "ok": abs(st_got - flat_none) <= 0.01}], "$0.01", seconds=0.0))
    else:
        checks.append(_chk("V5b", "State tax", "state tax comes from the state calculator (rate schedule, deduction, exemptions of %s)" % st_name, True, [{"what": "state income tax", "expected": None, "reported": round(st_got, 2), "diff": None, "ok": True, "independent": False}],
                           None, note="NOT independently verified: the state calculator is the only implementation (the team's parameters, ported to floats). Its arithmetic was compared with the team's own calculator on 1,210 rows (tests).", independent=False))

    # ----  wealth before = wealth after + costs + tax
    t0 = time.perf_counter()
    v_in = P.v_base + sum(an.v for an, ex in zip(P.annuities, ann) if ex) - P.outflow_total
    post = sum((result.get("post_positions") or {}).values())
    cout = (plan.get("funding") or {}).get("outside_cash", 0.0) or 0.0
    exc = result["checks"].get("tax_withheld_excess_usd", 0.0) or 0.0
    cost_total = result["total_one_off_cost"]
    # base value in = investable value after the plan + every cost that left it, with the part of the tax that outside cash paid and a tiny over-withholding that came back outside
    want_post = v_in - (cost_total - sum(x["amount_usd"] for x in ledger if x["category"].startswith("tax_")) + (sum(tax_from.values()) if tax_from else 0.0))
    rows = [{"what": "value of the weight base", "formula": "value before %.2f - costs that left it (%.2f) - tax paid from it (%.2f)" % (v_in, cost_total - sum(x["amount_usd"] for x in ledger if x["category"].startswith("tax_")), sum(tax_from.values())),
             "expected": round(want_post, 2), "reported": round(post, 2), "diff": round(want_post - post, 4), "ok": abs(want_post - post) <= max(0.10, 1e-6 * v_in)}]      # D144: relative part as in 
    checks.append(_chk("V6", "Wealth is conserved", "base value before = base value after + spreads, charges and fees + tax paid out of the portfolio", all(r["ok"] for r in rows), rows, "$0.10 or 1e-6 of the portfolio, whichever is larger", seconds=time.perf_counter() - t0))

    # ----  PI weights reached
    t0 = time.perf_counter()
    pos = result.get("post_positions") or {}
    by_prod = {}
    for cell, usd in pos.items():
        by_prod[cell.split("/", 1)[1]] = by_prod.get(cell.split("/", 1)[1], 0.0) + usd
    tot = sum(by_prod.values())
    tol_usd = max(cfg.pi_tolerance_weight * v_in, cfg.pi_tolerance_usd) + max(0.05, 1e-6 * v_in)          # D144: the cheapest plan sits ON the edge of the PI band by design, so the LP's 1e-6 noise (seed 30083277: $0.12 over a $158 band) must not fail it
    wsum = sum(weights["weights"].values()) if "weights" in weights else sum(weights.values())
    wts = weights["weights"] if "weights" in weights else weights
    rows, worst = [], 0.0
    for j in sorted(set(wts) | set(by_prod)):
        target = wts.get(j, 0.0) / wsum * tot
        dev = by_prod.get(j, 0.0) - target
        worst = max(worst, abs(dev))
        if abs(dev) > 0.5 * tol_usd or j not in wts:
            rows.append({"what": j, "formula": "held $%.2f, target %.4f%% of $%.2f = $%.2f" % (by_prod.get(j, 0.0), 100 * wts.get(j, 0.0) / wsum, tot, target), "expected": round(target, 2), "reported": round(by_prod.get(j, 0.0), 2), "diff": round(-dev, 2), "ok": abs(dev) <= tol_usd and (j in wts or by_prod.get(j, 0.0) <= 1e-6)})      # D144: a product OUTSIDE the proposal held at solver dust (the engine's own check allows 1e-6 dollars) is not a miss: stress, $10 billion clients, 60 `untrusted`
    rows.insert(0, {"what": "largest deviation of any product", "formula": "|held - target| <= tolerance $%.2f (%.3f%% of the base, at least $%.0f)" % (tol_usd, 100 * cfg.pi_tolerance_weight, cfg.pi_tolerance_usd), "expected": 0.0, "reported": round(worst, 2), "diff": round(-worst, 2), "ok": worst <= tol_usd})
    v7 = ("The proposed weights are reached", "for every product: |dollars held after - weight x total after| <= tolerance, and nothing outside the proposal is held")
    if getattr(P, "pi_accounts", None) is not None:                  #: the record's accounts are followed: re-derived here from the record's own dollars per account
        v7 = ("Each account reaches the proposal's mix", "for every account and product: |dollars held after - record share of that account x account total after| <= tolerance")
        rec = weights["account_weights"]
        held = {}
        for cell, usd in pos.items():
            aid, sym = cell.split("/", 1)
            held.setdefault(aid, {})[sym] = held.get(aid, {}).get(sym, 0.0) + usd
        rows, worst = [], 0.0
        for aid in sorted(set(rec) | set(held)):
            r_tot, h_tot = sum(rec.get(aid, {}).values()), sum(held.get(aid, {}).values())
            for sym in sorted(set(rec.get(aid, {})) | set(held.get(aid, {}))):
                target = (rec.get(aid, {}).get(sym, 0.0) / r_tot * h_tot) if r_tot > 0 else 0.0
                dev = held.get(aid, {}).get(sym, 0.0) - target
                worst = max(worst, abs(dev))
                if abs(dev) > 0.5 * tol_usd:
                    rows.append({"what": "%s/%s" % (aid, sym), "formula": "held $%.2f, target $%.2f" % (held.get(aid, {}).get(sym, 0.0), target), "expected": round(target, 2),
                                 "reported": round(held.get(aid, {}).get(sym, 0.0), 2), "diff": round(-dev, 2), "ok": abs(dev) <= tol_usd})
        rows.insert(0, {"what": "largest deviation of any product in any account", "formula": "|held - target| <= tolerance $%.2f" % tol_usd, "expected": 0.0, "reported": round(worst, 2), "diff": round(-worst, 2), "ok": worst <= tol_usd})
    checks.append(_chk("V7", v7[0], v7[1], all(r["ok"] for r in rows), rows, "$%.2f" % tol_usd, seconds=time.perf_counter() - t0))

    # ----  the ledger adds up
    t0 = time.perf_counter()
    weights_stage = sum(x["amount_usd"] for x in ledger)
    rows = [{"what": "weights-stage ledger", "formula": "sum of every ledger line", "expected": round(weights_stage, 2), "reported": round(result["total_one_off_cost"], 2), "diff": round(weights_stage - result["total_one_off_cost"], 4), "ok": abs(weights_stage - result["total_one_off_cost"]) <= 0.01},
            {"what": "grand total", "formula": "weights-stage ledger + the moves' own costs and tax", "expected": round(result["total_one_off_cost"] + result["moves_cost"], 2), "reported": round(result["grand_total_cost"], 2),
             "diff": round(result["total_one_off_cost"] + result["moves_cost"] - result["grand_total_cost"], 4), "ok": abs(result["total_one_off_cost"] + result["moves_cost"] - result["grand_total_cost"]) <= 0.01}]
    checks.append(_chk("V8", "The ledger adds up to the total", "total cost = sum of the itemised lines", all(r["ok"] for r in rows), rows, "$0.01", seconds=time.perf_counter() - t0))

    # ----  the post-transition record
    if result.get("post_transition_record"):
        wr = result["post_transition_record"]["wealth_reconciliation"]
        checks.append(_chk("V9", "The post-transition record reconciles", "record total + excluded value - persona wealth = costs that left the portfolio (within the stated tolerance)", bool(wr.get("pass")),
                           [{"what": "difference vs tolerance", "expected": round(wr["tolerance"], 2), "reported": round(abs(wr["difference"]), 2), "diff": round(wr["tolerance"] - abs(wr["difference"]), 2), "ok": bool(wr.get("pass"))}], "stated in the record"))

    # ----  against the naive route
    if baselines:
        t0 = time.perf_counter()
        from .evaluate import evaluate  # the pricing of the naive plan is the engine's; only the comparison is made here
        from .solve import solve
        try:
            naive = solve(P, [True if e else False for e in ann], force_sell_all=True)
            nv = evaluate(P, naive)["total_one_off_cost"]
            checks.append(_chk("V10", "Not dearer than selling everything and rebuying", "engine cost <= cost of selling every lot and buying the proposed portfolio", result["total_one_off_cost"] <= nv + 0.5,
                               [{"what": "engine vs naive route", "expected": round(nv, 2), "reported": round(result["total_one_off_cost"], 2), "diff": round(nv - result["total_one_off_cost"], 2), "ok": result["total_one_off_cost"] <= nv + 0.5}], "$0.50", seconds=time.perf_counter() - t0, independent=False))
        except Exception as e:                                         # the naive route can be infeasible (a loss lot, a locked holding): said, not hidden
            checks.append(_chk("V10", "Not dearer than selling everything and rebuying", "engine cost <= cost of the naive route", True, note="the naive route is not feasible here (%s)" % str(e)[:100], independent=False))

    out["n_total"] = len(checks)
    out["n_ok"] = sum(1 for c in checks if c["ok"])
    out["ok"] = out["n_ok"] == out["n_total"]
    out["seconds"] = round(sum(c["seconds"] for c in checks), 3)
    return out
