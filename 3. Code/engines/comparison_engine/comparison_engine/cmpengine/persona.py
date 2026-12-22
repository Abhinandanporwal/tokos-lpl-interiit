"""Client facts read from the persona (schema 0.12.0; 0.13.0 is additive).: the pillar weights that used to live here are removed (nothing is weighted).

Never hard-codes a persona: every number comes from the record (or a stated default, flagged). DECISION_DESIGN.md step 3.
"""
from __future__ import annotations

from datetime import date



def _age(dob: str | None, on: str | None) -> float | None:
    if not dob:
        return None
    d0 = date.fromisoformat(dob[:10])
    d1 = date.fromisoformat((on or "2026-11-07")[:10])
    return (d1 - d0).days / 365.2425


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def client_facts(persona: dict, ci: dict | None, last_age: float | None = None) -> dict:
    hh = persona.get("household") or {}
    pr, sp = hh.get("primary") or {}, hh.get("spouse") or {}
    ret = persona.get("retirement") or {}
    risk, prof, liq, flags = persona.get("risk") or {}, persona.get("profile") or {}, persona.get("liquidity") or {}, persona.get("flags") or {}
    vd = persona.get("valuation_date") or (ci or {}).get("valuation_date")
    age = _age(pr.get("date_of_birth"), vd) or 50.0
    sp_age = _age(sp.get("date_of_birth"), vd) if sp else None
    notes = []
    L = risk.get("max_tolerable_loss")
    loss_source = "persona" if isinstance(L, (int, float)) and L > 0 else "derived_from_current_portfolio"
    if loss_source == "derived_from_current_portfolio":
        L = None
        notes.append("no stated loss limit: it will be derived from the current portfolio's back-tested maximum drawdown")
    w_start = ret.get("withdrawal_start_age") or pr.get("retirement_age") or 67.0
    wealth = float((persona.get("wealth") or {}).get("investable_wealth") or (ci or {}).get("total_value") or 0.0)
    need = float(((ret.get("income_need") or {}).get("annual_amount")) or 0.0)
    # guaranteed income in the first withdrawal year (today's dollars): Social Security of each person whose claim age is reached by then, other streams running then
    g = 0.0
    yrs_to_w = max(0.0, float(w_start) - age)
    for person, a in ((pr, age), (sp, sp_age)):
        ss = (person or {}).get("social_security") or {}
        if a is not None and ss.get("annual_benefit_at_claim_age") and ss.get("claim_age") is not None and a + yrs_to_w >= float(ss["claim_age"]) - 1e-9:
            g += float(ss["annual_benefit_at_claim_age"])
    for it in ret.get("other_income") or []:
        s0, s1 = it.get("start_age"), it.get("end_age")
        if s0 is not None and float(s0) <= float(w_start) and (s1 is None or float(s1) > float(w_start)) and it.get("type") not in ("part_time",):
            g += float(it.get("annual_amount") or 0.0)
    from_portfolio = max(0.0, need - g)
    pressure = from_portfolio / wealth if wealth > 0 else None
    near_needs = sum(float(n.get("amount") or 0.0) for n in (liq.get("needs") or []) if float(n.get("years_from_now") or 99) <= 5)
    taxable_share = None
    if ci and ci.get("accounts"):
        tot = sum(float(a.get("value") or 0.0) for a in ci["accounts"])
        tx = sum(float(a.get("value") or 0.0) for a in ci["accounts"] if a.get("tax_bucket") == "taxable" and a.get("account_type") != "bank_deposit")
        taxable_share = tx / tot if tot > 0 else None
    return {"persona_id": persona.get("persona_id"), "label": persona.get("label"), "valuation_date": vd, "filing_status": hh.get("filing_status"), "state": hh.get("state"),
            "age": round(age, 1), "spouse_age": round(sp_age, 1) if sp_age is not None else None, "withdrawal_start_age": float(w_start),
            "years_to_withdrawals": round(yrs_to_w, 1), "last_age": last_age, "loss_limit": float(L) if L is not None else None, "loss_limit_source": loss_source, "risk_direction": risk.get("change_vs_current"),
            "investable_wealth": wealth, "income_need": need, "income_need_basis": (ret.get("income_need") or {}).get("basis"), "guaranteed_income_at_start": round(g, 2),
            "need_from_portfolio": round(from_portfolio, 2), "funding_pressure": round(pressure, 5) if pressure is not None else None,
            "withdrawal_rate_stated": ret.get("withdrawal_rate"), "legacy_importance": ret.get("legacy_importance") or "none",
            "legacy_goal": float(ret.get("legacy_goal_amount") or 0.0), "essential_spending_share": ret.get("essential_spending_share"),
            "guaranteed_income_preference": prof.get("guaranteed_income_preference") or "none", "objectives": list(prof.get("investment_objectives") or []),
            "experience": prof.get("investment_experience"), "near_term_needs": near_needs, "near_term_needs_share": (near_needs / wealth) if wealth > 0 else 0.0,
            "max_lockup_years": liq.get("max_lockup_years"), "taxable_share": round(taxable_share, 4) if taxable_share is not None else None,
            "short_life_expectancy": bool(flags.get("short_life_expectancy")), "notes": notes}
