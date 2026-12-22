"""Records written for the EARLIER CI schema (before the 15 Nov final: no `plan_fee`, no `tax_flags.qof`, fewer annuity keys) are not legal under the final schema. This module adds the
fields the final schema requires, each as a LEGAL NULL (unknown) or an empty list, and changes no existing value. It is for test and harness data only: intake never calls it, so a real client
record that is missing a required field is still rejected.

Also the single place that says what a blank new field looks like (`blank_plan_fee`, `blank_qof`, `blank_annuity_facts`), so the records the engine builds (an exchange, a purchase, an opened
account) carry the same blanks."""
import copy


def blank_plan_fee():
    return {"annual_amount": None, "rate": None}


def blank_qof():
    return {"flag": None, "deferred_gain": None, "investment_date": None}


def blank_annuity_facts():
    """the annuity keys added by the final schema, all unknown / empty"""
    return {"guaranteed_minimum_crediting_rate": None, "premium_bonus_rate": None, "annuitant": None, "income_start_age": None, "annual_income_amount": None, "payout_option": None,
            "period_certain_years": None, "survivor_percent": None, "income_cola": {"kind": None, "fixed_rate": None}, "rider_rollup_rate": None, "rider_rollup_end_age": None,
            "payout_rate_by_age": [], "indexed_terms": None}


PLAN_ACCOUNT_TYPES = ("plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental")


def upgrade_ci(ci):
    """-> a deep copy of `ci` with every field the final schema requires and the old one lacked set to a legal null. Existing values are never touched."""
    out = copy.deepcopy(ci)
    for a in out.get("accounts", []):
        a.setdefault("plan_fee", blank_plan_fee())
        an = (a.get("account_facts") or {}).get("annuity")
        if an is not None:
            for k, v in blank_annuity_facts().items():
                an.setdefault(k, v)
        for h in a.get("holdings", []):
            tf = h.get("tax_flags")
            if tf is not None:
                tf.setdefault("qof", blank_qof())
    return out
