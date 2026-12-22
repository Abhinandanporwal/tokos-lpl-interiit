"""Required minimum distributions (user, 14 Nov: "model the RMDs").

An RMD is due WHETHER OR NOT the client transitions, so (advisor, 14 Nov) it is not a transition cost:
  - the RMD still to be taken in the valuation year is added to the BASELINE income stack (it fills the low brackets before any transition income is stacked on top);
    the tax on the RMD itself is the annual tax engine's, not ours (tell its owner: if the persona's income streams already contain it, the stacking is double counted);
  - for an account that is in the weight base, the distribution is taken BEFORE any move or trade: the IRA shrinks by the RMD and the cash lands as a CASH holding in a taxable
    account of the portfolio (an existing in-base taxable account, else a new one). From there the weights stage reinvests it and may use it to pay tax;
  - the RMD can be neither converted to a Roth nor rolled over: conversions work on the balance after the RMD (moves.py).
Rules used: start age = persona.derived.required_withdrawal_age, else from the birth year (SECURE 2.0: 72 up to 1950, 73 for 1951-1959, 75 from 1960); the first RMD year is the year
the person attains that age; divisor = IRS Uniform Lifetime Table (Pub. 590-B Table III) at the age attained on 31 December, from reference/rmd_uniform_lifetime.csv (two sources
cross-checked, see freeze_rmd.py); amount = prior-year-end balance / divisor less what was already taken (account `rmd_taken_this_year`, person `rmd_taken_this_year`).
ADDED 17 Nov 2026 (the user: 'joint-life RMD' and 'inherited-IRA RMD'; tables: reference/rmd_joint_life.csv and rmd_single_life.csv, tier-1 rows of RET-02, 26 CFR 1.401(a)(9)-9):
  - JOINT LIFE: when the household says the spouse is the sole beneficiary (persona estate_and_giving.spouse_is_sole_beneficiary, or tax_profile.spouse_is_sole_beneficiary; a record that lists the path
    in `unknown_fields` counts as NOT stated) and the spouse is more than 10 years younger than the owner, the divisor is the Joint and Last Survivor value for the two ages at the end of the year.
    Not stated or false: the Uniform Lifetime Table, as before. The fact is household-level (it does not say whose accounts); it is applied to every owner with such a spouse.
  - INHERITED IRA (account types inherited_ira, inherited_roth_ira; the client is the beneficiary; facts from the account's `inherited_ira` block): owner_death_date, beneficiary_relationship and
    owner_reached_required_beginning_date must all be present, else nothing is computed and a flag says which is missing. Child or other individual (assumed NOT an eligible designated beneficiary:
    the CI has no minor / disabled / chronically-ill fact): the 10-year rule: years 1 to 9 after the year of death an annual amount only if the owner had reached the required beginning date, the
    balance divided by (single-life expectancy at the beneficiary's age at the end of the year after death, less 1 for each later year); in year 10 the WHOLE balance is due. Spouse: the balance divided by
    the single-life expectancy at the spouse's age each year, only if the owner had reached the required beginning date (otherwise the spouse may defer: no RMD computed, flagged). Estate, charity,
    trust, none designated: not modelled (flagged). An inherited ROTH has no taxable RMD (the amount is listed, no income is added). These accounts are out of the weight base: baseline income only.
NOT modelled (flagged, never silent): the still-working exception for an employer plan (a plan without a separation date is assumed exempt), eligible designated beneficiaries other than the spouse
(minor child, disabled, chronically ill, not more than 10 years younger), the year-of-death RMD, qualified charitable distributions, RMDs of qualified annuities, and the RMD of an account that stays
OUTSIDE the base (income only: its cash is not added to the portfolio).
"""
import copy
import csv
import os

from .costs import CASH
from . import rmd_rule

PATH = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "rmd_uniform_lifetime.csv")
PRETAX_IRA = {"traditional_ira", "rollover_ira", "sep_ira", "simple_ira"}
PLAN_PRETAX = {"plan_401k_traditional", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"}
_T = None


def divisors():
    global _T
    if _T is None:
        with open(PATH, encoding="utf-8") as f:
            _T = {int(r["age"]): float(r["divisor"]) for r in csv.DictReader(f)}
    return _T


_SINGLE = None
_JOINT = None


def single_life():
    """{age: single-life expectancy} (26 CFR 1.401(a)(9)-9 Table 1, from reference/rmd_single_life.csv)"""
    global _SINGLE
    if _SINGLE is None:
        with open(os.path.join(os.path.dirname(PATH), "rmd_single_life.csv"), encoding="utf-8") as f:
            _SINGLE = {int(r["age"]): float(r["expectancy"]) for r in csv.DictReader(f)}
    return _SINGLE


def joint_life():
    """{(owner age, spouse age): joint and last survivor expectancy} (Table 3, from reference/rmd_joint_life.csv; symmetric)"""
    global _JOINT
    if _JOINT is None:
        with open(os.path.join(os.path.dirname(PATH), "rmd_joint_life.csv"), encoding="utf-8") as f:
            _JOINT = {(int(r["age_a"]), int(r["age_b"])): float(r["expectancy"]) for r in csv.DictReader(f)}
    return _JOINT


def _more_than_10_years_younger(owner_dob, spouse_dob):
    import datetime as dt
    o, s = dt.date.fromisoformat(owner_dob), dt.date.fromisoformat(spouse_dob)
    try:
        limit = o.replace(year=o.year + 10)
    except ValueError:                                          # 29 February
        limit = o.replace(year=o.year + 10, day=28)
    return s > limit


def joint_divisor(persona, who, yr):
    """-> (divisor | None, flag | None): the Joint and Last Survivor value when the household says the spouse is the SOLE beneficiary and is more than 10 years younger than the owner `who`"""
    hh = persona["household"]
    other = hh.get("spouse" if who == "primary" else "primary")
    owner = hh.get(who)
    if not other or not owner:
        return None, None
    eg = persona.get("estate_and_giving") or {}
    fact = eg.get("spouse_is_sole_beneficiary")
    if "/estate_and_giving/spouse_is_sole_beneficiary" in set(persona.get("unknown_fields") or []) or not isinstance(fact, bool):
        return None, "info:whether the spouse is the sole beneficiary is not stated: the Uniform Lifetime Table is used (the Joint and Last Survivor Table needs the fact)"
    if not fact:
        return None, None
    if not _more_than_10_years_younger(owner["date_of_birth"], other["date_of_birth"]):
        return None, None
    a, b = yr - int(owner["date_of_birth"][:4]), yr - int(other["date_of_birth"][:4])
    j = joint_life().get((min(a, 120), min(b, 120)))
    if j is None:
        return None, "info:the Joint and Last Survivor Table has no value for ages %d and %d: the Uniform Lifetime Table is used" % (a, b)
    return j, "info:Joint and Last Survivor Table used for the %s's accounts (the spouse is the sole beneficiary and more than 10 years younger): ages %d and %d, divisor %.1f instead of %.1f" % (who, a, b, j, divisors()[min(a, 120)])


def inherited_item(a, persona, yr, who):
    """-> (item | None, [flags]) for an inherited IRA / Roth (rules in the module docstring)"""
    typ = a["account_type"]
    blk = (a.get("account_facts") or {}).get("inherited_ira")
    person = persona["household"].get(who)
    if not isinstance(blk, dict) or person is None:
        return None, ["not_modelled:inherited %s has no `inherited_ira` block with the owner's death date, the beneficiary's relationship and the required-beginning-date fact: no RMD computed" % a["account_id"]]
    death, rel, rbd = blk.get("owner_death_date"), blk.get("beneficiary_relationship"), blk.get("owner_reached_required_beginning_date")
    missing = [k for k, v in (("owner_death_date", death), ("beneficiary_relationship", rel), ("owner_reached_required_beginning_date", rbd)) if v is None]
    if missing:
        return None, ["not_modelled:inherited %s lacks %s: no RMD computed" % (a["account_id"], ", ".join(missing))]
    death_year = int(death[:4])
    n = yr - death_year                                         # 1 = the year after the year of death
    by = int(person["date_of_birth"][:4])
    if n < 1:
        return None, ["not_modelled:inherited %s: the owner died in or after the valuation year; the year-of-death RMD is not modelled" % a["account_id"]]
    ret = (a.get("account_facts") or {}).get("retirement") or {}
    bal = ret.get("prior_year_end_balance")
    flags = []
    if bal is None:
        bal = a["value"]
        flags.append("range:prior-year-end balance of %s is not in the record: the current value is used for its RMD" % a["account_id"])
    sle = single_life()
    if rel in ("estate", "charity", "trust", "none_designated"):
        return None, ["not_modelled:inherited %s is left to %s (the 5-year / designated-beneficiary rules): no RMD computed" % (a["account_id"], rel)]
    if rel == "spouse":
        if not rbd:
            return None, ["not_modelled:inherited %s, spouse beneficiary and the owner died before the required beginning date: the spouse may defer; no RMD computed" % a["account_id"]]
        d = sle[min(max(yr - by, 0), 120)]
        due, rule = bal / d, "spouse beneficiary, single-life divisor %.1f at age %d" % (d, yr - by)
    else:                                                      # child / other individual: assumed not an eligible designated beneficiary
        if n >= 10:
            due, d, rule = bal, 1.0, "final year of the 10-year rule: the whole balance is due" if n == 10 else "PAST the 10-year deadline: the whole balance is due"
        elif rbd:
            d = max(1.0, sle[min(max((death_year + 1) - by, 0), 120)] - (n - 1))
            due, rule = bal / d, "10-year rule with annual amounts (the owner had reached the required beginning date), divisor %.1f" % d
        else:
            return None, ["info:inherited %s: 10-year rule and the owner died before the required beginning date: no annual RMD in year %d of 10; the whole balance is due by 31 Dec of year 10" % (a["account_id"], n)]
    flags.append("info:RMD of inherited %s: $%.2f, %s (assumed: the beneficiary is not a minor child, disabled or chronically ill: the CI does not say)" % (a["account_id"], due, rule))
    return {"account_id": a["account_id"], "owner": who, "balance": bal, "divisor": d, "due": due, "taken": 0.0, "remaining": due, "base_candidate": False, "tax_free": typ == "inherited_roth_ira"}, flags


def start_age(persona, who):
    p = persona["household"][who]
    age, source, assumption = rmd_rule.start_age(p["date_of_birth"])
    by = int(p["date_of_birth"][:4])
    persona_age = (persona.get("derived") or {}).get("required_withdrawal_age") if who == "primary" else None
    if persona_age is not None:
        age = int(persona_age)
        flag = None
    else:
        flag = "assumed:RMD start age %d for %s from shared rule (%s)" % (age, who, source)
    if assumption:
        assumption_flag = "assumed:RMD start age 73 for %s born in 1959: the proposed-rule age is used because the final rule is reserved" % who
        flag = (flag + "; " if flag else "") + assumption_flag
    return age, by, flag


def compute(ci, persona, val, rollover_ids=()):
    """-> (items, flags). item = {account_id, owner, balance, divisor, due, taken, remaining, base_candidate}"""
    yr = int(val[:4])
    hh = persona["household"]
    people = {"primary": hh["primary"], "spouse": hh.get("spouse")}
    items, flags = [], []
    for who, person in people.items():
        if person is not None and rmd_rule.start_age(person["date_of_birth"])[2]:
            flags.append("assumed:RMD start age 73 for %s born in 1959: the proposed-rule age is used because the final rule is reserved" % who)
    person_taken = {w: (p or {}).get("rmd_taken_this_year") or 0.0 for w, p in people.items()}
    div = divisors()
    for a in ci["accounts"]:
        typ = a["account_type"]
        if typ in ("inherited_ira", "inherited_roth_ira"):                     # D148: the 10-year rule / single-life table from the account's own facts
            who_i = a["owner"] if a["owner"] in ("primary", "spouse") else "primary"
            item, fl = inherited_item(a, persona, yr, who_i)
            flags += fl
            if item is not None:
                items.append(item)
            continue
        if typ == "annuity_qualified":
            flags.append("not_modelled:RMD of the qualified annuity %s" % a["account_id"])
            continue
        if typ not in PRETAX_IRA and typ not in PLAN_PRETAX:
            continue
        who = a["owner"] if a["owner"] in ("primary", "spouse") else "primary"
        if a["owner"] not in ("primary", "spouse"):
            flags.append("assumed:account %s is owned by '%s': the primary owner's age is used for its RMD" % (a["account_id"], a["owner"]))
        if people.get(who) is None:
            continue
        rage, by, f = start_age(persona, who)
        age_end = yr - by
        if age_end < rage:
            continue
        ret = (a["account_facts"].get("retirement") or {})
        if typ in PLAN_PRETAX and not ret.get("separation_date"):
            flags.append("assumed:plan %s has no separation date: the still-working exception is assumed, no RMD (not modelled: 5%% owners are not exempt)" % a["account_id"])
            continue
        if f and f not in flags:
            flags.append(f)
        bal = ret.get("prior_year_end_balance")
        if bal is None:
            bal = a["value"]
            flags.append("range:prior-year-end balance of %s is not in the record: the current value is used for its RMD" % a["account_id"])
        d = div[min(age_end, 120)]
        jd, jflag = joint_divisor(persona, who, yr)                       # D148: the Joint and Last Survivor Table when the spouse is the sole beneficiary and more than 10 years younger
        if jd is not None:
            d = jd
        if jflag and jflag not in flags:
            flags.append(jflag)
        due = bal / d
        taken = ret.get("rmd_taken_this_year") or 0.0
        if person_taken[who] > 0 and taken == 0.0:                # a person-level figure covers this person's accounts in order
            use = min(person_taken[who], due)
            taken, person_taken[who] = use, person_taken[who] - use
        items.append({"account_id": a["account_id"], "owner": who, "balance": bal, "divisor": d, "due": due, "taken": taken, "remaining": max(0.0, due - taken),
                      "base_candidate": a["scope"] == "in_scope" and ((typ in PRETAX_IRA and a.get("transferable_in_kind") is not False) or (typ in PLAN_PRETAX and a["account_id"] in rollover_ids))})
    if any(not i.get("tax_free") and "owner" in i and i["divisor"] and i["account_id"] and not str(i["account_id"]).startswith("__") for i in items):
        flags.append("info:RMD uses the Uniform Lifetime Table (Pub. 590-B Table III), or the Joint and Last Survivor Table when the household says the spouse is the sole beneficiary and the spouse is more than 10 years younger")
    return items, flags


def _cash_lot(lid, amt, val):
    return {"lot_id": lid, "acquisition_date": val, "units": None, "market_value": round(amt, 2), "basis_total": round(amt, 2), "basis_status": "known", "how_acquired": "purchase",
            "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}


class _CostShim:
    """_new_holding only reads.cost"""
    def __init__(self, cost):
        self.cost = cost


def apply_rmd(res, persona, val, cost, scale_account, new_holding, rollover_ids=()):
    """take the RMD of the in-base IRAs inside res.ci_after (in place); returns the ordinary income (all accounts) that belongs in the BASELINE"""
    ci = res.ci_after
    items, flags = compute(ci, persona, val, rollover_ids)
    res.flags += flags
    income = 0.0
    shim = _CostShim(cost)
    for it in items:
        rem = it["remaining"]
        if rem <= 0.005:
            continue
        a = next(x for x in ci["accounts"] if x["account_id"] == it["account_id"])
        r_ = (res.ratios.get(it["owner"]) or {}).get("ratio", 0.0) if a["account_type"] in PRETAX_IRA else 0.0       # Form 8606: an IRA's RMD has a non-taxable part of rem x the owner's ratio; a PLAN's RMD is fully taxable here
        if it.get("tax_free"):                                    # an inherited Roth: a qualified distribution, no taxable income, no event for the tax engine (D148)
            continue
        income += rem * (1.0 - r_)
        res.rmd_taxable[it["owner"]] = res.rmd_taxable.get(it["owner"], 0.0) + rem * (1.0 - r_)                    # D166 (M-071): the taxable RMD by owner (typed `ira` for the state exclusion)
        if r_:
            res.nontaxable[it["owner"]] = res.nontaxable.get(it["owner"], 0.0) + rem * r_
        res.rmd_items.append({"account_id": it["account_id"], "owner": it["owner"], "amount": round(rem, 2), "in_base": bool(it["base_candidate"])})       # R8: listed in transition_events
        if not it["base_candidate"]:
            res.flags.append("assumed:RMD $%.2f of %s (an account outside the weight base) is baseline income only; its cash is not added to the portfolio" % (rem, a["account_id"]))
            continue
        rem = min(rem, a["value"])
        owner, src_id = a["owner"], a["account_id"]
        template = copy.deepcopy(a)
        if rem >= a["value"] - 0.005:                             # the whole account is distributed
            ci["accounts"].remove(a)
        else:                                                     # the distribution leaves the IRA pro rata over its holdings and lots
            scale_account(a, 1.0 - rem / a["value"])
            ret = a["account_facts"].get("retirement")
            if ret is not None:
                ret["rmd_taken_this_year"] = round((ret.get("rmd_taken_this_year") or 0.0) + rem, 2)          # R8: only the RMD counter moves; `distributions_taken_this_year` stays at its input value (the annual engine would read it as income)
        # the cash lands in an in-base taxable account of the same owner, else any in-base taxable account, else a new one
        dest = None
        for same_owner in (True, False):
            for x in ci["accounts"]:
                if x["account_type"] == "taxable_brokerage" and x["scope"] == "in_scope" and x.get("transferable_in_kind") is not False and (x["owner"] == owner or not same_owner):
                    dest = x
                    break
            if dest:
                break
        n_cash = sum(1 for x in ci["accounts"] for h in x["holdings"] if h["holding_id"].startswith("RMD-CASH")) + 1
        hid = "RMD-CASH-%d" % n_cash
        h = new_holding(shim, CASH, hid, None, [], val)
        h["holding_name"] = ("RMD cash from %s" % src_id)[:80]
        h["market_value"] = round(rem, 2)
        h["lots"] = [_cash_lot(hid + "-L1", rem, val)]
        if dest is None:
            dest = template
            dest.update(account_id=src_id + "-RMD", account_type="taxable_brokerage", tax_bucket="taxable", registration="individual", scope="in_scope", custodian_other_firm=False,
                        transferable_in_kind=True, advisory_fee={"rate": None, "paid_from_account_id": None}, plan_fee={"annual_amount": None, "rate": None}, holdings=[], value=0.0,
                        account_facts={k: None for k in ("retirement", "roth", "annuity", "hsa", "bank", "education_or_custodial", "inherited_ira", "equity_compensation")})
            ci["accounts"].append(dest)
            res.flags.append("assumed:no taxable account in the base: the RMD cash of %s sits in a new taxable account %s" % (src_id, dest["account_id"]))
        dest["holdings"].append(h)
        dest["value"] = round(sum(x["market_value"] for x in dest["holdings"]), 2)
        res.applied.append({"type": "rmd", "account_id": src_id, "amount": round(rem, 2), "to": dest["account_id"]})
        res.rmd_amount += rem
    if res.rmd_amount > 0:
        res.flags.append("assumed:the RMD leaves the IRA in kind pro rata and arrives as CASH at no sale cost (the IRA's holdings are not sold: a distribution in cash of the same value)")
    if income > 0:
        res.flags.append("assumed:the tax on the RMD itself is the annual tax engine's; it is in the BASELINE here (stacked under the transition income), not a transition cost")
    return income
