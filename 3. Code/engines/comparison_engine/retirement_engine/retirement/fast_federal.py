"""tax_engine_10x: an exact fast path for the federal part of one tax call.

The reference (`annual_tax.engine.calculate_annual_return_v1`) is fed a nested facts record that the adapter builds from the projection's yearly figures; it validates
the record, looks every parameter up in the policy, builds traces and then does a few dozen Decimal operations. This module takes the yearly figures directly (the
adapter's own "%.2f" rounding), does the SAME Decimal operations in the same order under the same arithmetic context (40 digits, Inexact trapped), on parameters
read ONCE from the reference's own policy per (policy identity, filing status). It returns the `res` fields the adapter and the state pipeline read. The facts
record is built only when the fast path does not cover the call.

Anything the fast path does not cover returns None and the caller runs the reference engine, which then answers (or refuses) exactly as before:
early distributions, self-employment, AMT, additional Medicare, SEPP, REIT, itemized deductions, a filer who can be claimed as a dependent, married-filing-separately,
collectible events, section 1256 events, unresolved eligibility, any amount the reference would refuse, and any Decimal exception. The fast path never raises.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Context, Decimal, Inexact, localcontext

ZERO = Decimal(0)
HALF = Decimal("0.5")
EIGHTY_FIVE = Decimal("0.85")
_P: dict = {}                                  # (policy identity, filing) -> parameters, or False when they cannot be read exactly as the reference does
STATS = {"fast": 0, "fallback": 0}
STATUSES = ("single", "mfj", "hoh", "qss")     # not mfs: a spouse-itemizing and a lived-together branch live in the reference


def _params(rt, policy_id, filing):
    key = (policy_id, filing)
    if key in _P:
        return _P[key]
    try:
        from annual_tax import senior_deduction as sd, social_security as ssm
        from annual_tax.core import Component
        from annual_tax.federal import ordinary_schedule
        pol = rt.engine.policy
        b = pol.selected_federal_bundle
        extra_name = ("standard_deduction_additional_aged_blind_unmarried_not_surviving" if filing in ("single", "hoh")
                      else "standard_deduction_additional_aged_blind_other")
        tk = "mfj" if filing == "mfj" else "hoh" if filing == "hoh" else "single"
        rows = {n: sd._row(pol, sd.FACTS[n]) for n in ("amount", "rate", tk)}
        senior = None if any(r is None for r in rows.values()) else {"amount": pol.number(rows["amount"], "usd"), "rate": pol.number(rows["rate"], "fraction"),
                                                                      "thr": pol.number(rows[tk], "usd")}
        bases = ssm._bases(pol, filing, None)
        p = {"law_year": b.law_year, "target_year": pol.target_year, "identity": b.identity, "sched": ordinary_schedule(pol, filing, Component()),
             "std": b.require("standard_deduction_basic", "FED", filing, "usd").value, "extra": b.require(extra_name, "FED", "all", "usd").value,
             "zero_up": b.require("ltcg_zero_upper", "FED", filing, "usd").value, "fifteen_up": b.require("ltcg_fifteen_upper", "FED", filing, "usd").value,
             "r0": b.require("ltcg_rate_zero", "FED", "all", "fraction").value, "r15": b.require("ltcg_rate_fifteen", "FED", "all", "fraction").value,
             "r20": b.require("ltcg_rate_twenty", "FED", "all", "fraction").value,
             "niit_thr": b.require("niit_threshold", "FED", filing, "usd").value, "niit_rate": b.require("niit_rate", "FED", "all", "fraction").value,
             "loss_limit": b.require("capital_loss_limit", "FED", filing, "usd").value,
             "window": b.require("wash_sale_window_days", "FED", "all", "days").value, "senior": senior, "ss": bases}
        if p["loss_limit"] < 0 or p["niit_thr"] < 0 or p["niit_rate"] < 0 or p["niit_rate"] > 1 or p["std"] < 0 or p["extra"] < 0 or p["zero_up"] > p["fifteen_up"]:
            p = False
        elif p["senior"] is None or p["ss"] is None:
            p = False
    except Exception:  # noqa: BLE001 - anything unusual: the reference answers
        p = False
    _P[key] = p
    return p


def _bracket(taxable, sched):
    tax = ZERO
    lower = ZERO
    for upper, rate in sched:
        part = max(ZERO, taxable - lower) if upper is None else max(ZERO, min(taxable, upper) - lower)
        tax += part * rate
        if upper is None or taxable <= upper:
            break
        lower = upper
    return tax


def _m(x):
    return "%.2f" % x


def _ded_info(deduction, filing):
    """(age/blind count, or None for the basic amount; senior qualified count; senior group present), or False when the fast path does not cover the deduction facts"""
    method = deduction.get("method")
    if deduction.get("eligible") is not True:
        return False
    keys = {"method", "eligible", "itemized_amount", "source_id"}
    if "standard_details" in deduction:
        keys.add("standard_details")
    if "senior_details" in deduction:
        keys.add("senior_details")
    if set(deduction) != keys:
        return False
    n_ab = None
    if method == "standard_detailed":
        d = deduction.get("standard_details")
        if (not isinstance(d, dict) or set(d) != {"dependent", "earned_income", "eligible_age_blind_count", "spouse_itemizes"} or d["dependent"] is not False
                or d["spouse_itemizes"] not in (False, None)):
            return False
        n_ab = d["eligible_age_blind_count"]
        if type(n_ab) is not int or not 0 <= n_ab <= (4 if filing == "mfj" else 2):
            return False
    elif method != "basic_standard" or "standard_details" in deduction:
        return False
    sen = deduction.get("senior_details")
    qcount = 0
    if sen is not None:
        if not isinstance(sen, dict) or set(sen) != {"qualified_count", "eligibility_established"} or sen["eligibility_established"] is not True:
            return False
        qcount = sen["qualified_count"]
        if type(qcount) is not int or not 0 <= qcount <= (2 if filing == "mfj" else 1):
            return False
    return (n_ab, qcount, sen is not None)


def direct(rt, f, policy_id, deduction):
    """The `res` of the reference for an ordinary household-year, or None (use the reference). Never raises."""
    try:
        with localcontext(Context(prec=40)) as ctx:
            ctx.traps[Inexact] = True
            res = _direct(rt, f, policy_id, deduction)
    except Exception:  # noqa: BLE001
        res = None
    STATS["fast" if res is not None else "fallback"] += 1
    return res


def _direct(rt, f, policy_id, deduction):
    filing = rt.filing
    if filing not in STATUSES:
        return None
    if abs(float(f.get("collectibles_gain", 0.0))) >= 0.005:
        return None
    if f.get("self_employment_profit", 0.0) >= 400.0:
        return None
    for e in f["early_events"]:
        if e["amount"] >= 0.005:
            return None
    p = _params(rt, policy_id, filing)
    if not p or p["identity"] != policy_id or p["law_year"] != p["target_year"]:
        return None
    year = f["year"]
    cache = rt.__dict__.setdefault("_ded_info", {})
    info = cache.get(year)
    if info is None:
        info = cache[year] = _ded_info(deduction, filing)
    if info is False:
        return None
    n_ab, qcount, has_senior = info
    std = p["std"] + p["extra"] * n_ab if n_ab is not None else p["std"]
    # --- amounts, rounded to the cent exactly as the adapter formats them
    noncapital = (f["wages"] - f["pre_tax_contributions"] + f["interest"] + f["ordinary_dividends"] + f["qualified_dividends"]
                  + f["other_income_taxable"] + f["tax_deferred_withdrawals_taxable"] + f["roth_withdrawals_taxable"]
                  + f["annuity_income_taxable"] + f["excluded_wealth_withdrawals"])
    noncap, qd = Decimal(_m(noncapital)), Decimal(_m(f["qualified_dividends"]))
    invest, prior_s, prior_l = Decimal(_m(f["interest"] + f["ordinary_dividends"])), Decimal(_m(f["carry_short_loss"])), Decimal(_m(f["carry_long_loss"]))
    if not (noncap.is_finite() and qd.is_finite() and invest.is_finite() and prior_s.is_finite() and prior_l.is_finite()):
        return None
    if prior_s < 0 or prior_l < 0 or qd < 0 or invest < 0 or (qd > 0 and qd > noncap):
        return None
    short_g = long_g = None
    amount = f["short_term_gain"]
    if abs(amount) >= 0.005:
        short_g = Decimal(_m(amount))
    amount = f["long_term_gain"] + f["capital_gain_distributions"]
    if abs(amount) >= 0.005:
        long_g = Decimal(_m(amount))
    if (short_g is not None and not short_g.is_finite()) or (long_g is not None and not long_g.is_finite()):
        return None
    if short_g is not None or long_g is not None:                          # the events are dated 1 July; the wash window must be covered by 1 Dec.. 31 Jan
        w = p["window"]
        if w < 0 or w != w.to_integral_value() or w > timedelta.max.days:
            return None
        july = date(year, 7, 1)
        if date(year - 1, 12, 1) > july - timedelta(days=int(w)) or date(year + 1, 1, 31) < july + timedelta(days=int(w)):
            return None
    ss_on = f["social_security"] > 0
    if ss_on:
        ben, tei = Decimal(_m(f["social_security"])), Decimal(_m(f["tax_exempt_interest"]))
        if ben < 0 or tei < 0 or not ben.is_finite() or not tei.is_finite():
            return None
    # ------------------------------------------------------------------ arithmetic, in the reference's order
    short, long = -prior_s, -prior_l
    if short_g is not None:
        short += short_g
    if long_g is not None:
        long += long_g
    total = short + long
    pref_gain = max(ZERO, min(long, total))
    loss_ded = min(p["loss_limit"], max(ZERO, -total))
    capital_income = total if total >= 0 else -loss_ded
    agi = noncap - ZERO + capital_income
    ss_out = None
    if ss_on:
        t1, t2, _ = p["ss"]
        prov = agi + tei + HALF * ben
        first = min(HALF * ben, HALF * max(ZERO, prov - t1))
        if prov <= t1:
            taxable_ss = ZERO
        elif prov <= t2:
            taxable_ss = first
        else:
            taxable_ss = min(EIGHTY_FIVE * (prov - t2) + min(first, HALF * (t2 - t1)), EIGHTY_FIVE * ben)
        agi = agi + taxable_ss
        ss_out = {"taxable_benefits": taxable_ss, "provisional_income": prov, "base_amount": t1, "adjusted_base_amount": t2,
                  "benefits_received": ben, "tax_exempt_interest": tei}
    preferential = qd + pref_gain
    nii = qd + max(total, ZERO) + invest
    senior_amount = ZERO
    if qcount:
        s = p["senior"]
        senior_amount = max(ZERO, s["amount"] - s["rate"] * max(ZERO, agi - s["thr"])) * qcount
    taxable = max(ZERO, agi - std - ZERO - senior_amount)
    pref = min(taxable, preferential - ZERO)
    ordinary = taxable - pref
    ordinary_tax = _bracket(ordinary, p["sched"])
    if pref:
        zero_part = min(pref, max(ZERO, p["zero_up"] - ordinary))
        fifteen_part = min(pref - zero_part, max(ZERO, p["fifteen_up"] - ordinary - zero_part))
        twenty_part = pref - zero_part - fifteen_part
        preferred_tax = zero_part * p["r0"] + fifteen_part * p["r15"] + twenty_part * p["r20"]
        regular = min(ordinary_tax + preferred_tax, _bracket(taxable, p["sched"]))
    else:
        regular = ordinary_tax
    niit = min(nii, max(ZERO, agi - p["niit_thr"])) * p["niit_rate"]
    before_credits = regular + ZERO                                        # no AMT in the pre-credit slot
    used = min(before_credits, ZERO)                                       # nonrefundable credits eligible: 0 (the adapter sends "0")
    federal_total = before_credits - used + niit + ZERO                    # no SE, early, SEPP or additional Medicare tax after the credits
    ti = agi - std - ZERO - senior_amount
    used_loss = min(loss_ded, max(ZERO, ti + loss_ded))
    s_loss, l_loss = max(ZERO, -short), max(ZERO, -long)
    carry_s = max(ZERO, s_loss - used_loss - max(ZERO, long))
    carry_l = max(ZERO, l_loss - max(ZERO, short) - max(ZERO, used_loss - s_loss))
    calc = {"adjusted_gross_income": agi, "deduction": std, "taxable_income": taxable, "ordinary_taxable_income": ordinary, "preferential_taxable_income": pref,
            "regular_tax": regular, "niit_magi": agi, "niit": niit, "nonrefundable_credits_used": used, "federal_total": federal_total}
    if has_senior:
        calc["senior_deduction"] = senior_amount
    inner = {"status": "provisional", "bounded_federal_tax": str(federal_total), "calculation": {k: str(v) for k, v in calc.items()},
             "capital": {"status": "provisional", "carryovers": {"short_term": str(carry_s), "long_term": str(carry_l)}}}
    if ss_out is not None:
        inner["social_security"] = {k: str(v) for k, v in ss_out.items()}
    return {"schema_version": "annual_federal_return_v1", "status": "provisional", "law_year": p["law_year"], "components": {}, "issues": [],
            "self_employment_deduction": str(ZERO), "total_tax": str(federal_total), "federal_return": inner}
