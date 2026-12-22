""" (30 Nov 2026), item T6 of the engine update plan: NEW annuity targets, bought with money from an account (move `annuity_purchase`) or reached by a 1035 exchange (move `annuity_exchange`), both with
`"kind": "income"` or `"kind": "indexed"` (without `kind` the move is the catalogue fixed MVA annuity of, unchanged).

All terms come from the synthetic annuity package (`synth_link`); without it the move is REFUSED with that reason (nothing is invented). Every number carries the package label.

  kind "income"   a single-premium income annuity. `option`: life_only | life_with_period_certain | joint_and_survivor | period_certain; `certain_years` (the two certain options); `cola`: "none" | "cpi_linked" | a
                  yearly rate; `defer_years` (0 = immediate, > 0 = deferred income annuity); `survivor_pct` (joint, default 1.0); `qlac` true = a qualified longevity contract (deferred, bought INSIDE a pre-tax IRA,
                  premium at most the limit of our final tax data, RET-01 `qlac_premium_limit`). The contract STATES its terms in the post-transition record (annual_income_amount = premium x the package payout rate
                  of the valuation date for exactly this option, start age or date, payout option, survivor share, COLA, investment in the contract = the premium), so the retirement engine, the back-test and the
                  tax engine all read the same number. A joint option needs a spouse in the persona.
  kind "indexed"  a new fixed indexed (FIA) or RILA contract: `strategy` is one of the package's strategies (FIA_CAP_1Y, RILA_BUFFER10_1Y,...); the terms (cap, participation, spread, buffer, floor) are the ones the
                  package solves on the valuation date; surrender schedule = the package's default for the type; return_basis `synthetic_index_model` (CI schema 0.1.1).
Source accounts: a TAXABLE brokerage account (a non-qualified contract), or a pre-tax IRA / rollover IRA (a qualified contract; moving money into it is not a distribution). Buying is not a taxable event; the sales
that raise the premium are priced in the weights stage. This move's own cost is $0 (the insurer's load is inside the payout rate and the terms). Not modelled and flagged: insurer credit risk, state guaranty limits,
the QLAC latest start age (not in our final data)."""
from __future__ import annotations

import copy
import csv
import datetime as dt
import os

from . import synth_link
from .legacy_ci import blank_annuity_facts, blank_plan_fee, blank_qof

OPTIONS = ("life_only", "life_with_period_certain", "joint_and_survivor", "period_certain")
CERTAIN_OPTIONS = ("life_with_period_certain", "period_certain")
SOURCE_TAXABLE = ("taxable_brokerage",)
SOURCE_PRETAX = ("traditional_ira", "rollover_ira")
_QLAC = {}


def qlac_limit(cfg=None):
    """the QLAC premium limit of the tax year, from our final tax data (reference/tax_params_2026_qlac.csv: RET-01 qlac_premium_limit, row ids kept), or None"""
    if "v" not in _QLAC:
        path = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "tax_params_2026_qlac.csv")
        v = None
        try:
            for r in csv.DictReader(open(path, encoding="utf-8-sig", newline="")):
                if r["param"] == "qlac_premium_limit" and str(r["tax_year"]) == "2026":
                    v = (float(r["value"]), r["fact_ids"])
        except OSError:
            v = None
        _QLAC["v"] = v
    return _QLAC["v"]


def _cola(mv):
    c = mv.get("cola", "none")
    if c in (None, "none"):
        return {"kind": "none", "fixed_rate": None}, None, "level dollars"
    if c == "cpi_linked":
        return {"kind": "cpi_linked", "fixed_rate": None}, "cpi", "linked to CPI"
    if isinstance(c, (int, float)) and not isinstance(c, bool) and 0.0 < float(c) <= 0.10:
        return {"kind": "fixed_rate", "fixed_rate": float(c)}, float(c), "grows %.1f%% a year" % (100 * float(c))
    raise ValueError("cola must be 'none', 'cpi_linked' or a yearly rate above 0 and up to 10%%, got %r" % (c,))


def _ages(persona, val, owner):
    """annuitant's age, spouse's age (or None): from the package's household (it knows the valuation date)"""
    s = synth_link.synth()
    h = s.household(persona, val)
    spouse = getattr(h, "spouse_age", None)
    if owner == "spouse" and spouse:
        return float(spouse), float(h.primary_age)
    return float(h.primary_age), (float(spouse) if spouse else None)


def _shell(src, kind_acct, amt, val, state, name, annuity, product_type, exit_terms, performance_source, how):
    """a new annuity account with one holding (the layout of the  catalogue purchase)"""
    n_id = "%s-%s" % (src["account_id"], how["suffix"])
    hid = "%s-PH" % n_id
    facts = {"annuity_type": None, "qualified": kind_acct == "annuity_qualified", "issue_date": val, "exclusion_ratio_expected_return": None, "income_rider_value": None, "bonus_recapture": None,
             "guarantee_period_years": None, "crediting_rate": None, "guaranteed_payout_rate": None, "income_start_date": None, "investment_in_contract": None, "annuitised": False, "state_of_issue": state, "earlier_1035_exchange_date": how.get("exchange_date"), "partial_1035_dates": [],
             "owner_annuitant_beneficiary_differ": False, "spousal_continuation": None, "death_benefit": None, "annual_charges": {"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None}}
    facts.update(blank_annuity_facts())
    facts.update(annuity)
    acct = {"account_id": n_id, "account_type": kind_acct, "tax_bucket": "after_tax_deferred_growth" if kind_acct == "annuity_nonqualified" else "tax_deferred", "owner": src["owner"],
            "registration": src["registration"], "scope": "in_scope", "custodian_other_firm": False, "transferable_in_kind": False, "advisory_fee": {"rate": None, "paid_from_account_id": None},
            "plan_fee": blank_plan_fee(), "value": amt,
            "account_facts": {"retirement": None, "roth": None, "hsa": None, "bank": None, "education_or_custodial": None, "inherited_ira": None, "equity_compensation": None, "annuity": facts}}
    h = {"holding_id": hid, "holding_name": name[:80], "product_type": product_type, "exposure_class": "annuity", "data_domain": "annuities",
         "product_ref": {"ticker": None, "cusip": None, "catalog_id": "synthetic " + how["catalog"]}, "market_value": amt, "units": None, "performance_source": performance_source,
         "costs": {"expense_ratio_gross": None, "expense_ratio_net": None, "fee_12b1": 0.0, "front_load": 0.0, "cost_to_sell_per_trade": 0.0, "cost_to_sell_pct": 0.0, "expense_source": "issuer_page"},
         "exit_terms": exit_terms,
         "income": {"trailing_yield": None, "ordinary_interest": None, "ordinary_dividend": None, "qualified_dividend": None, "tax_exempt_interest": None, "tax_exempt_issuer_state": None,
                    "treasury_interest": None, "reit_dividend": None, "capital_gain_distribution": None, "return_of_capital": None, "character_source": "unknown"},
         "liquidity": {"sellable": False, "days_to_sell": None, "lockup_end_date": None, "redemption_frequency": "other"},
         "tax_flags": {"qsbs": {"flag": False, "issue_date": None, "issuer_gross_assets_at_issue": None}, "qof": blank_qof(), "k1_reporting": False, "collectible": False, "foreign_tax_paid": 0.0, "purchased_within_30_days": False},
         "lots": [{"lot_id": hid + "-L1", "acquisition_date": val, "units": None, "market_value": amt, "basis_total": None, "basis_status": "not_applicable", "how_acquired": how["acquired"],
                   "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}]}
    acct["holdings"] = [h]
    return acct, h


def _no_exit():
    return {"kind": "none", "applies_to": None, "anchor_date": None, "end_date": None, "schedule": [], "free_withdrawal_pct": None, "market_value_adjustment": None}


def build(mv, persona, val, state, src, premium, basis, suffix, acquired, exchange_date=None, qualified=None):
    """-> (account, holding, flags, summary). Raises ValueError with the refusal reasons (a list in.args[0])."""
    why = []
    if not synth_link.available():
        raise ValueError(["the new annuity targets (income, indexed) need the synthetic annuity package (LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT); without it nothing is invented"])
    S = synth_link.synth()
    kind = mv.get("kind")
    if qualified is None:
        qualified = src["account_type"] in SOURCE_PRETAX or src["account_type"] == "annuity_qualified"
    kind_acct = "annuity_qualified" if qualified else "annuity_nonqualified"
    flags = []
    how = {"suffix": suffix, "acquired": acquired, "exchange_date": exchange_date}
    if kind == "income":
        option = mv.get("option", "life_only")
        if option not in OPTIONS:
            why.append("option must be one of %s, got %r" % (", ".join(OPTIONS), option))
        cy = mv.get("certain_years")
        if option in CERTAIN_OPTIONS and not (isinstance(cy, int) and not isinstance(cy, bool) and 1 <= cy <= 40):
            why.append("certain_years (1 to 40) is needed with the option %s" % option)
        defer = mv.get("defer_years", 0)
        if not isinstance(defer, int) or isinstance(defer, bool) or defer < 0:
            why.append("defer_years must be a whole number of years, 0 or more")
        try:
            cola_ci, cola_pkg, cola_txt = _cola(mv)
        except ValueError as e:
            why.append(str(e))
        owner = src["owner"] if src["owner"] in ("primary", "spouse") else "primary"
        age, other = _ages(persona, val, owner)
        if option == "joint_and_survivor" and other is None:
            why.append("a joint option needs a spouse in the persona")
        surv = float(mv.get("survivor_pct", 1.0))
        if not 0.0 < surv <= 1.0:
            why.append("survivor_pct must be above 0 and at most 1")
        qlac = bool(mv.get("qlac"))
        if qlac:
            lim = qlac_limit()
            if src["account_type"] not in SOURCE_PRETAX:
                why.append("a QLAC is bought INSIDE a pre-tax IRA or rollover IRA, not from %s" % src["account_type"])
            if not defer:
                why.append("a QLAC is a DEFERRED income annuity: defer_years must be above 0")
            if lim is None:
                why.append("the QLAC premium limit is not in the engine's reference data: no QLAC")
            elif premium > lim[0] + 0.005:
                why.append("premium %.2f is above the QLAC limit %.0f (our final tax data, row %s)" % (premium, lim[0], lim[1]))
            if option == "period_certain":
                why.append("a QLAC pays for life: the period_certain option is not a QLAC")
        if why:
            raise ValueError(why)
        kw = dict(option=("period_certain" if option == "period_certain" else "life_only"), certain_years=(cy or 0) if option in CERTAIN_OPTIONS else 0, cola=cola_pkg,
                  joint_age=other if option == "joint_and_survivor" else None, survivor_pct=surv if option == "joint_and_survivor" else 1.0, defer_years=defer)
        try:
            rate = float(S.income.payout_rate(val, age, band="base", **kw))
        except Exception as e:                                                               # the package cannot price this combination: refused, not guessed
            raise ValueError(["the package cannot price this income annuity (%s: %s)" % (type(e).__name__, str(e)[:120])])
        if not (0.0 < rate < 1.0):
            raise ValueError(["the package payout rate %r is not usable" % rate])
        income = round(premium * rate, 2)
        start_age = round(age + defer, 1) if defer else None
        facts = {"annuity_type": "deferred_income" if defer else "immediate_income", "qualified": qualified, "investment_in_contract": None if qualified else round(basis, 2),
                 "annuitised": not defer, "income_start_date": None if defer else val, "income_start_age": start_age, "annual_income_amount": income, "guaranteed_payout_rate": round(rate, 6),
                 "payout_option": option, "period_certain_years": cy if option in CERTAIN_OPTIONS else None, "survivor_percent": surv if option == "joint_and_survivor" else None,
                 "income_cola": cola_ci, "annuitant": owner}
        acct, h = _shell(src, kind_acct, round(premium, 2), val, state, "Income annuity %s%s" % (option.replace("_", " "), " (QLAC)" if qlac else ""), facts, "income_annuity", _no_exit(),
                         {"kind": "crediting_rate", "series_ref": None, "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}, how | {"catalog": "income annuity"})
        flags = ["info:new %s income annuity bought for $%.2f: $%.2f a year (%.2f%% payout rate for age %.0f, option %s%s, %s, %s) [%s]"
                 % ("deferred (starts at %s)" % start_age if defer else "immediate", premium, income, 100 * rate, age, option, ", %d years certain" % cy if cy else "", cola_txt,
                    "a QLAC, inside the IRA" if qlac else ("qualified" if qualified else "non-qualified"), synth_link.LABEL),
                 "assumed:the contract states its income (premium x the package payout rate of the valuation date); the insurer's load, credit risk and the state guaranty limit are not modelled; it cannot be surrendered (no cash value)"]
        if qlac:
            flags.append("assumed:the QLAC latest start age (85) is not in our final data and is not enforced; the QLAC is outside the IRA RMD base (the RMD base is built from IRA accounts only) and the RMD of a qualified annuity is itself not modelled here (flagged 'not_modelled' by the RMD step); the retirement engine leaves a scheduled annuity out of the RMD base")
        summary = {"kind": "income", "option": option, "income": income, "payout_rate": rate, "defer_years": defer, "qlac": qlac, "cola": cola_ci["kind"]}
    elif kind == "indexed":
        name = mv.get("strategy")
        if name not in S.indexed.strategies:
            raise ValueError(["unknown indexed strategy %r; the package has %s" % (name, ", ".join(S.indexed.strategies))])
        try:
            terms = S.indexed.solve_terms(val, name)
        except Exception as e:
            raise ValueError(["the package cannot solve terms for %s (%s: %s)" % (name, type(e).__name__, str(e)[:120])])
        if not terms:
            raise ValueError(["the package solved no terms for %s on %s" % (name, val)])
        st = terms["strategy"]
        typ = "index_linked" if (st.get("family") == "index_linked") else "fixed_indexed"
        sched, sched_meta = S.contracts.default_schedule(typ)
        sched = list(sched or [])
        mva = bool((sched_meta or {}).get("mva"))
        end = (dt.date.fromisoformat(val) + dt.timedelta(days=int(round(365.25 * max(len(sched), 1))))).isoformat()
        it = {"index_name": "S&P 500 (price)", "crediting_term_years": int(st.get("term_years") or 1), "cap": terms.get("cap"), "participation_rate": terms.get("participation"), "spread": terms.get("spread"),
              "buffer": st.get("buffer") if st.get("method") == "buffer" else None, "floor": st.get("floor"), "return_basis": "synthetic_index_model", "return_modelled_from_data": True}
        facts = {"annuity_type": typ, "qualified": qualified, "investment_in_contract": None if qualified else round(basis, 2), "annuitised": False, "guaranteed_minimum_crediting_rate": 0.0 if typ == "fixed_indexed" else None,
                 "indexed_terms": it, "annuitant": src["owner"] if src["owner"] in ("primary", "spouse") else "primary"}
        acct, h = _shell(src, kind_acct, round(premium, 2), val, state, "%s %s" % ("RILA" if typ == "index_linked" else "FIA", name), facts, "indexed_annuity",
                         {"kind": "surrender_charge", "applies_to": "both", "anchor_date": val, "end_date": end, "schedule": [{"from_year": i + 1, "rate": r} for i, r in enumerate(sched)], "free_withdrawal_pct": 0.10, "market_value_adjustment": mva},
                         {"kind": "labelled_proxy", "series_ref": None, "first_date": None, "proxy_label": "SYNTHETIC index model", "proxy_reason": "synthetic index model: return from annuity_synth.indexed", "distribution_data_tier": None, "data_tier_label": "C"},
                         how | {"catalog": "indexed annuity"})
        flags = ["info:new %s %s bought for $%.2f: cap %s, participation %s, buffer %s, floor %s, %d-year term, surrender schedule %s [%s]"
                 % ("RILA" if typ == "index_linked" else "FIA", name, premium, it["cap"], it["participation_rate"], it["buffer"], it["floor"], it["crediting_term_years"], ["%.0f%%" % (100 * r) for r in sched], synth_link.LABEL),
                 "assumed:the terms are the ones the package solves on the valuation date (a real insurer's current caps differ); the interim value of a RILA inside its term is not modelled (a mid-term surrender is priced only by its schedule)"]
        summary = {"kind": "indexed", "strategy": name, "annuity_type": typ, "terms": it}
    else:
        raise ValueError(["kind must be 'income' or 'indexed', got %r" % (kind,)])
    return acct, h, flags, summary


def stamp_schema(ci):
    """a record that carries one of the new contracts is written as CI schema 0.1.1 (the indexed amendment D1 and these targets are 0.1.1; every 0.1.0 record stays valid)"""
    if ci.get("schema_version") == "0.1.0":
        ci["schema_version"] = "0.1.1"


def purchase(res, mv, persona, val, state, find_account):
    """the move annuity_purchase with kind income / indexed: money from a taxable account (non-qualified contract) or a pre-tax IRA (qualified); -> nothing, updates `res`"""
    from .moves import MoveError
    ci = res.ci_after
    why = []
    src = find_account(ci, mv.get("from_account_id"))
    if src["account_type"] not in SOURCE_TAXABLE + SOURCE_PRETAX:
        why.append("account %s (%s) cannot fund the purchase: a taxable brokerage account (non-qualified contract) or a traditional / rollover IRA (qualified contract)" % (src["account_id"], src["account_type"]))
    if src["scope"] != "in_scope":
        why.append("account %s is out of scope" % src["account_id"])
    amt = mv.get("amount")
    if not isinstance(amt, (int, float)) or isinstance(amt, bool) or not 0.0 < amt <= src["value"] + 0.005:
        why.append("premium %r must be above 0 and at most the account value %.2f" % (amt, src["value"]))
    if why:
        raise MoveError(why)
    amt = round(min(float(amt), src["value"]), 2)
    n = len(res.purchases) + 1
    try:
        acct, h, flags, summary = build(mv, persona, val, state, src, amt, amt, "P%d" % n, "purchase")
    except ValueError as e:
        raise MoveError(list(e.args[0]) if e.args and isinstance(e.args[0], list) else [str(e)])
    ci["accounts"].append(acct)
    stamp_schema(ci)
    flags.append("assumed:buying the annuity is not a taxable event; the $%.2f premium is raised by SALES in %s and the tax on their gains (none inside an IRA) is priced in the weights stage (this move's own cost is $0)" % (amt, src["account_id"]))
    res.flags += flags
    res.purchases.append({"account_id": src["account_id"], "new_account_id": acct["account_id"], "holding_id": h["holding_id"], "amount": amt, "product": summary.get("strategy") or "income annuity", "years": None, "base_rate": summary.get("payout_rate"), **summary})
    res.applied.append({"type": "annuity_purchase", "from_account_id": src["account_id"], "to": summary.get("strategy") or "income annuity", "premium": amt, "holding_id": h["holding_id"], **summary})
