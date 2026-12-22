""" (30 Nov 2026), items O2 and O3 of the engine update plan, moved from the optimiser to the comparison step: an INCOME FLOOR candidate = the client's own portfolio with part of it moved into an income annuity that covers the part of the spending the client's other guaranteed income does not.

Why here and not in the optimiser: the optimiser's proposals are weight-based and ranked by liquid 10-year wealth, which a purchase of an income annuity lowers, so an optimiser-generated floor would never reach the selected few. The comparison step takes any candidate record (`--extra-pi`), so this module only BUILDS a record; the decision rules are untouched (the lead froze them).

NOTHING is typed. The premium comes from the client's own data:
    target   = retirement.income_need.annual_amount x retirement.essential_spending_share   (share not stated: 1.0 = the whole income need; said in the notes)
    covered  = every LIFETIME guaranteed stream whatever its start age: both persons' Social Security + pensions and other income without an end age + the annual income of annuities already held (the years before the latest start are a bridge the portfolio funds; said in the notes)
    gap      = target - covered                         (no gap: no candidate, with that reason)
    premium  = gap / the package payout rate for the contract's option, age and deferral on the valuation date
    cap      = the in-scope investable value of the portfolio minus the sum of the client's listed liquidity needs (an annuity is irrevocable: every listed need must stay fundable); the premium never exceeds it or the source account
The contract: immediate when the client already withdraws, else DEFERRED to the withdrawal start age (whole years). Option `life_only` (level or CPI-linked), `joint_and_survivor` only with a spouse, QLAC never (its 85-year start-age limit is not in our data). Source: the largest in-scope taxable brokerage account (a non-qualified contract), else the largest pre-tax IRA (a qualified contract).
The amounts of income_need.basis 'pre_tax' are compared with GROSS Social Security and pension income; an 'after_tax' basis is compared as it stands (a labelled simplification; the move is priced by the transition engine and judged by the unchanged decider)."""
from __future__ import annotations

import copy

from . import paths

PRETAX = ("traditional_ira", "rollover_ira")
IN_BASE = ("taxable_brokerage", "traditional_ira", "rollover_ira", "roth_ira", "sep_ira", "simple_ira")
ANNUITY = ("fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity")


def _age(dob, on):
    import datetime as dt
    d, o = dt.date.fromisoformat(dob[:10]), dt.date.fromisoformat(on[:10])
    return (o - d).days / 365.25


def guaranteed_income(persona, ci, start_age, notes):
    """annual LIFETIME guaranteed income the client has, from the client's own record (gross): both persons' Social Security, pensions and other income without an end age, and the income of annuities already held.
    A stream counts WHATEVER its start age: the floor is meant to cover the part of the spending that no lifetime income covers once all of them run; the years between the withdrawal start age and the latest start
    are a bridge the portfolio funds (said in the notes), not a reason to buy a contract that would pay on top of those streams for life."""
    hh, ret = persona["household"], persona["retirement"]
    vd = persona["valuation_date"]
    total, latest = 0.0, start_age
    for who in ("primary", "spouse"):
        p = hh.get(who)
        if not p:
            continue
        age_now = _age(p["date_of_birth"], vd)
        shift = _age(hh["primary"]["date_of_birth"], vd) - age_now                     # years the person is younger (+) or older (-) than the primary
        ss = p.get("social_security") or {}
        if ss.get("annual_benefit_at_claim_age") and ss.get("claim_age") is not None:
            total += float(ss["annual_benefit_at_claim_age"])
            at_primary_age = float(ss["claim_age"]) - age_now + _age(hh["primary"]["date_of_birth"], vd)
            if at_primary_age > start_age + 1e-9:
                latest = max(latest, at_primary_age)
    for o in ret.get("other_income") or []:
        amt = o.get("net_annual_amount") if o.get("net_annual_amount") is not None else o.get("annual_amount")
        if not amt or o.get("type") not in ("pension", "annuity", "other_guaranteed"):
            continue
        if o.get("end_age") is not None:
            notes.append("a %s of %.0f a year ends at age %s: a term stream is not counted as lifetime income" % (o.get("type"), float(amt), o["end_age"]))
            continue
        total += float(amt)
    for a in ci["accounts"]:
        an = (a.get("account_facts") or {}).get("annuity") or {}
        if an.get("annual_income_amount") and (an.get("annuitised") or an.get("income_start_age") is not None):
            total += float(an["annual_income_amount"])
    if latest > start_age + 1e-9:
        notes.append("some lifetime income starts only at the primary's age %.0f, after the withdrawal start age %.0f: the portfolio funds that bridge; the floor covers what is left once every lifetime stream runs" % (latest, start_age))
    return total


def size(persona, ci, option="life_only", cola="none"):
    """-> dict(ok, reason, move, premium, gap, target, covered, cap, notes). Needs the synthetic package (else ok False with that reason)."""
    paths.backtest()
    from btengine import synth_link                       # the same loader every engine uses
    notes = []
    if not synth_link.available():
        return {"ok": False, "reason": "the synthetic annuity package is not available (LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT)", "notes": notes}
    S = synth_link.synth()
    ret, hh = persona["retirement"], persona["household"]
    vd = persona["valuation_date"]
    need = (ret.get("income_need") or {}).get("annual_amount")
    if not need:
        return {"ok": False, "reason": "the persona states no income need", "notes": notes}
    share = ret.get("essential_spending_share")
    if share is None:
        share = 1.0
        notes.append("essential_spending_share is not stated: the WHOLE income need is the target (the one convention left; the lead may state a split)")
    target = float(need) * float(share)
    basis = (ret.get("income_need") or {}).get("basis")
    if basis == "pre_tax":
        notes.append("income need is stated before tax: compared with gross Social Security and pension income")
    h = S.household(persona, vd)
    start = float(ret.get("withdrawal_start_age") or h.primary_age)
    covered = guaranteed_income(persona, ci, start, notes)
    gap = target - covered
    if gap <= 0:
        return {"ok": False, "reason": "the client's other guaranteed income (%.0f a year) already covers the target (%.0f a year): no floor needed" % (covered, target), "target": target, "covered": covered, "gap": gap, "notes": notes}
    if option == "joint_and_survivor" and getattr(h, "spouse_age", None) is None:
        return {"ok": False, "reason": "a joint floor needs a spouse", "notes": notes}
    defer = max(0, int(round(start - h.primary_age)))
    kw = dict(option="life_only", certain_years=0, cola=("cpi" if cola == "cpi_linked" else None), joint_age=(h.spouse_age if option == "joint_and_survivor" else None),
              survivor_pct=1.0, defer_years=defer)
    rate = float(S.income.payout_rate(vd, h.primary_age, band="base", **kw))
    premium = gap / rate
    accts = [a for a in ci["accounts"] if a.get("scope") == "in_scope" and a["account_type"] in IN_BASE]
    invest = sum(float(a["value"]) for a in accts)
    needs = sum(float(n.get("amount") or 0.0) for n in (persona.get("liquidity") or {}).get("needs") or [])
    cap = max(0.0, invest - needs)
    taxable = sorted((a for a in accts if a["account_type"] == "taxable_brokerage"), key=lambda a: -float(a["value"]))
    pretax = sorted((a for a in accts if a["account_type"] in PRETAX), key=lambda a: -float(a["value"]))
    src = (taxable or pretax or [None])[0]
    if src is None:
        return {"ok": False, "reason": "no taxable brokerage account or pre-tax IRA to buy from", "notes": notes}
    limit = min(cap, float(src["value"]))
    full = premium
    if premium > limit:
        premium = limit
        notes.append("the premium for the full gap (%.0f) is above what may be annuitised (%.0f = the smaller of the source account and the investable value less the listed liquidity needs %.0f): a PARTIAL floor" % (full, limit, needs))
    if premium < 1000.0:
        return {"ok": False, "reason": "the premium that may be annuitised is under $1,000", "gap": gap, "cap": cap, "notes": notes}
    move = {"type": "annuity_purchase", "kind": "income", "from_account_id": src["account_id"], "amount": round(premium, 2), "option": option, "cola": cola, "defer_years": defer}
    return {"ok": True, "move": move, "premium": round(premium, 2), "full_premium": round(full, 2), "gap": round(gap, 2), "target": round(target, 2), "covered": round(covered, 2), "cap": round(cap, 2),
            "payout_rate": rate, "defer_years": defer, "source": src["account_id"], "notes": notes,
            "text": "income floor: %s income annuity (%s%s), premium %.0f from %s, covering %.0f of a %.0f a year target (other guaranteed income %.0f)"
                    % ("deferred %d years" % defer if defer else "immediate", option, ", CPI-linked" if cola == "cpi_linked" else ", level", premium, src["account_id"], premium * rate, target, covered)}


def ci_weights(ci):
    """the CI's own mix over the accounts in the weight base (annuities are moves, not weights): ticker -> share"""
    w = {}
    for a in ci["accounts"]:
        if a.get("scope") != "in_scope" or a["account_type"] not in IN_BASE:
            continue
        for h in a["holdings"]:
            if h["product_type"] in ANNUITY:
                continue
            t = (h.get("product_ref") or {}).get("ticker")
            if t:
                w[t] = w.get(t, 0.0) + float(h["market_value"])
    tot = sum(w.values())
    return {k: v / tot for k, v in w.items()} if tot > 0 else {}


def _price(persona, ci, weights, move):
    from btengine import te
    ans = te.gateway.price({"ci": ci, "persona": persona, "pi": {"weights": weights}, "moves": [move], "options": {"record": True}})
    r = (ans.get("results") or [{}])[0]
    res = r.get("result") or {}
    rec = res.get("post_transition_record")
    ok = ans.get("status") == "ok" and r.get("status") == "ok" and rec is not None
    return ok, ans, r, res, rec


def build(persona, ci, option="life_only", cola="none", max_steps=10):
    """-> dict(ok, label, record,...) priced by the transition engine (record=true), or ok False with the reason. The weights are the client's own mix: the only trades are those that raise the premium.
    The premium is raised by SELLING inside the source account, so a premium close to the account's value cannot also pay its own sale costs and tax and the engine refuses it. No fraction is typed: if the engine
    refuses the full premium, the largest premium it CAN fund is found by bisection on the engine's own answer (at most `max_steps` calls, to 1%), and the floor is reported as partial."""
    s = size(persona, ci, option, cola)
    if not s["ok"]:
        return s
    paths.backtest()
    w = ci_weights(ci)
    hi = float(s["move"]["amount"])
    ok, ans, r, res, rec = _price(persona, ci, w, s["move"])
    why = ""
    if not ok:
        why = str((r.get("error") or ans.get("error") or ans.get("status")))[:160]
        lo, best = 0.0, None
        for _ in range(max_steps):
            mid = round((lo + hi) / 2.0, 2)
            m2 = dict(s["move"], amount=mid)
            ok2, ans2, r2, res2, rec2 = _price(persona, ci, w, m2)
            if ok2:
                lo, best = mid, (m2, ans2, r2, res2, rec2)
            else:
                hi = mid
            if hi - lo <= 0.01 * max(hi, 1.0):
                break
        if best is None or lo < 1000.0:
            return dict(s, ok=False, reason="the transition engine cannot fund a premium of $1,000 or more from %s after its own sale costs and tax (%s)" % (s["source"], why))
        m2, ans, r, res, rec = best
        s = dict(s, move=m2, premium=m2["amount"])
        s["text"] = ("income floor: %s income annuity (%s%s), premium %.0f from %s, covering %.0f of a %.0f a year target (other guaranteed income %.0f)"
                     % ("deferred %d years" % s["defer_years"] if s["defer_years"] else "immediate", option, ", CPI-linked" if cola == "cpi_linked" else ", level", m2["amount"], s["source"], m2["amount"] * s["payout_rate"], s["target"], s["covered"]))
        s["notes"] = list(s["notes"]) + ["the premium for the full gap (%.0f) cannot be funded: it is raised by selling inside %s and a premium close to the account's value cannot also pay its own sale costs and tax; "
                                         "the largest premium the transition engine can fund is %.0f (found by bisection on its own answer): a PARTIAL floor" % (s["full_premium"], s["source"], m2["amount"])]
    s2 = dict(s)
    s2.update(label="Income floor (%s)" % option, record=rec, trusted=bool(r.get("trusted")), grand_total_cost=res.get("grand_total_cost") if "grand_total_cost" in res else (r.get("summary") or {}).get("grand_total_cost"))
    return s2
