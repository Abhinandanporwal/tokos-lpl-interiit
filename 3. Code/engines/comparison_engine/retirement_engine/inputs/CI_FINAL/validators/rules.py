"""Hard rules for a CI record that JSON Schema cannot express (arithmetic and cross-field rules).

check(ci, persona=None) -> list of problem strings (empty list = the record passes these rules).
`persona` is a persona record (schema 0.6.0) as a dict; without it only the rules that need the CI alone run.
Python 3, standard library only. The rules are listed in ci/schema/CI_SCHEMA.md section 5.
"""
from datetime import date

EPS = 0.01
BUCKET_OF = {
    "taxable_brokerage": "taxable", "utma_ugma": "taxable", "equity_compensation": "taxable", "bank_deposit": "taxable",
    "traditional_ira": "tax_deferred", "rollover_ira": "tax_deferred", "sep_ira": "tax_deferred", "simple_ira": "tax_deferred",
    "plan_401k_traditional": "tax_deferred", "plan_403b": "tax_deferred", "plan_457b_governmental": "tax_deferred",
    "plan_457b_nongovernmental": "tax_deferred", "annuity_qualified": "tax_deferred", "inherited_ira": "tax_deferred",
    "inherited_roth_ira": "tax_free",
    "roth_ira": "tax_free", "plan_401k_roth": "tax_free", "hsa": "tax_free", "education_529": "tax_free", "able": "tax_free",
    "annuity_nonqualified": "after_tax_deferred_growth",
}
BLOCKS = ["retirement", "roth", "annuity", "hsa", "bank", "education_or_custodial", "inherited_ira", "equity_compensation"]
BLOCK_FOR = {
    "retirement": {"traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "plan_401k_traditional", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"},
    "roth": {"roth_ira", "plan_401k_roth"}, "annuity": {"annuity_qualified", "annuity_nonqualified"},
    "hsa": {"hsa"}, "bank": {"bank_deposit"}, "education_or_custodial": {"education_529", "able", "utma_ugma"}, "inherited_ira": {"inherited_ira", "inherited_roth_ira"},
    "equity_compensation": {"equity_compensation"},
}
INCOME_SHARES = ["ordinary_interest", "ordinary_dividend", "qualified_dividend", "tax_exempt_interest", "treasury_interest", "reit_dividend",
                 "capital_gain_distribution", "return_of_capital"]
UNMARRIED = {"single", "head_of_household", "qualifying_surviving_spouse"}


def _d(s):
    return date.fromisoformat(s) if s else None


def check(ci, persona=None):
    p = []
    val = _d(ci["valuation_date"])
    accounts = ci["accounts"]
    ids = [a["account_id"] for a in accounts]
    if len(set(ids)) != len(ids):
        p.append("duplicate account_id")
    hold_ids = [h["holding_id"] for a in accounts for h in a["holdings"]]
    if len(set(hold_ids)) != len(hold_ids):
        p.append("duplicate holding_id")
    scope = {"in_scope": 0.0, "held_away": 0.0, "restricted": 0.0}
    total = 0.0
    for a in accounts:
        aid = a["account_id"]
        hsum = sum(h["market_value"] for h in a["holdings"])
        if abs(hsum - a["value"]) > EPS:
            p.append("%s: holdings sum %.2f differs from account value %.2f" % (aid, hsum, a["value"]))
        total += a["value"]
        scope[a["scope"]] += a["value"]
        # account type, tax bucket and fact blocks
        want = BUCKET_OF.get(a["account_type"])
        if want and a["tax_bucket"] != want:
            p.append("%s: account type %s needs tax bucket %s, not %s" % (aid, a["account_type"], want, a["tax_bucket"]))
        for b in BLOCKS:
            need = a["account_type"] in BLOCK_FOR[b]
            has = a["account_facts"][b] is not None
            if need != has:
                p.append("%s: block %s is %s for account type %s" % (aid, b, "present" if has else "missing", a["account_type"]))
        if a["account_type"] in ("annuity_qualified", "annuity_nonqualified") and a["account_facts"]["annuity"] is not None:
            if a["account_facts"]["annuity"]["qualified"] != (a["account_type"] == "annuity_qualified"):
                p.append("%s: annuity block qualified flag disagrees with the account type" % aid)
            an = a["account_facts"]["annuity"]
            po = an["payout_option"]
            if an["period_certain_years"] is not None and po not in ("life_with_period_certain", "period_certain", "other", None):
                p.append("%s: period_certain_years only goes with a payout option that has a period (life with period certain, period certain, other)" % aid)
            if an["survivor_percent"] is not None and po not in ("joint_and_survivor", "other", None):
                p.append("%s: survivor_percent only goes with a joint-and-survivor payout" % aid)
            if an["income_cola"]["fixed_rate"] is not None and an["income_cola"]["kind"] != "fixed_rate":
                p.append("%s: income_cola.fixed_rate needs income_cola.kind fixed_rate" % aid)
            ix = an["indexed_terms"]; indexed_type = an["annuity_type"] in ("fixed_indexed", "index_linked")
            if indexed_type != (ix is not None):
                p.append("%s: indexed_terms are present exactly for annuity types fixed_indexed and index_linked" % aid)
            if ix is not None:
                if ix["return_basis"] == "client_stated_crediting_rate" and an["crediting_rate"] is None:
                    p.append("%s: return_basis client_stated_crediting_rate needs the crediting_rate the client stated" % aid)
                if ix["return_basis"] == "contract_guaranteed_floor" and an["guaranteed_minimum_crediting_rate"] is None:
                    p.append("%s: return_basis contract_guaranteed_floor needs guaranteed_minimum_crediting_rate" % aid)
                if ix["buffer"] is not None and an["annuity_type"] != "index_linked":
                    p.append("%s: a buffer belongs to an index_linked annuity" % aid)
            ages = [r["from_age"] for r in an["payout_rate_by_age"]]
            if ages != sorted(set(ages)):
                p.append("%s: payout_rate_by_age needs strictly increasing from_age values" % aid)
            if an["guaranteed_payout_rate"] is not None and an["income_start_age"] is not None and ages:
                applicable = [r for r in an["payout_rate_by_age"] if r["from_age"] <= an["income_start_age"]]
                if applicable and abs(applicable[-1]["rate"] - an["guaranteed_payout_rate"]) > 1e-9:
                    p.append("%s: guaranteed_payout_rate differs from the payout_rate_by_age row that applies at income_start_age" % aid)
            if an["annuitised"] is True and an["annual_income_amount"] is None and an["income_start_age"] is None and an["income_start_date"] is None:
                p.append("%s: an annuitised contract needs an income amount or a start (age or date); put null in unknown_fields only if nobody knows it" % aid)
            _q = an.get("interim_surrender_value")                                   # 0.1.2 (1 Dec 2026, additive): the insurer's QUOTED cash surrender value
            if _q is not None:
                if _q <= 0:
                    p.append("%s: interim_surrender_value must be positive (the cash the insurer would pay for a full surrender today)" % aid)
                if an["annuitised"] is True:
                    p.append("%s: an annuitised contract cannot be surrendered: no interim_surrender_value" % aid)
                if an.get("interim_value_date") is not None and an["interim_value_date"] > ci["valuation_date"]:
                    p.append("%s: interim_value_date is after the valuation date" % aid)
        if a["scope"] == "restricted" and a["account_type"] not in ("education_529", "able", "utma_ugma", "inherited_ira", "inherited_roth_ira", "equity_compensation"):
            p.append("%s: scope restricted is only for 529, ABLE, UTMA/UGMA, inherited IRA (traditional or Roth), equity compensation" % aid)
        if a["advisory_fee"]["paid_from_account_id"] is not None and a["advisory_fee"]["paid_from_account_id"] not in ids:
            p.append("%s: advisory fee paid from an account that does not exist" % aid)
        if (a["plan_fee"]["annual_amount"] is not None or a["plan_fee"]["rate"] is not None) and a["account_type"] not in ("plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"):
            p.append("%s: a plan fee only belongs to an employer-plan account (401(k), 403(b), 457(b)), not to %s" % (aid, a["account_type"]))
        taxable = a["tax_bucket"] == "taxable"
        for h in a["holdings"]:
            hid = h["holding_id"]
            lsum = sum(l["market_value"] for l in h["lots"])
            if abs(lsum - h["market_value"]) > EPS:
                p.append("%s: lots sum %.2f differs from holding value %.2f" % (hid, lsum, h["market_value"]))
            if not taxable and len(h["lots"]) != 1:
                p.append("%s: a holding outside a taxable account has exactly one lot" % hid)
            for l in h["lots"]:
                if taxable and l["basis_status"] == "not_applicable":
                    p.append("%s: basis is applicable in a taxable account" % l["lot_id"])
                if not taxable and l["basis_status"] != "not_applicable":
                    p.append("%s: basis is an account fact outside a taxable account" % l["lot_id"])
                if l["basis_status"] == "unknown" and l["basis_total"] is not None:
                    p.append("%s: basis_status unknown but a basis is given" % l["lot_id"])
                if l["basis_status"] == "known" and l["basis_total"] is None:
                    p.append("%s: basis_status known but no basis" % l["lot_id"])
                if _d(l["acquisition_date"]) and _d(l["acquisition_date"]) > val:
                    p.append("%s: acquired after the valuation date" % l["lot_id"])
            ex = h["exit_terms"]
            if ex["anchor_date"] and _d(ex["anchor_date"]) > val:
                p.append("%s: exit schedule anchored after the valuation date" % hid)
            if ex["anchor_date"] and ex["end_date"] and _d(ex["end_date"]) < _d(ex["anchor_date"]):
                p.append("%s: exit end date before its anchor date" % hid)
            yrs = [s["from_year"] for s in ex["schedule"]]
            if yrs != sorted(set(yrs)):
                p.append("%s: exit schedule years must be strictly increasing" % hid)
            if ex["kind"] != "none" and not (ex["schedule"] or ex["end_date"] or ex["anchor_date"]):
                p.append("%s: an exit charge needs a schedule or dates" % hid)
            inc = h["income"]
            s_ = sum(inc[k] for k in INCOME_SHARES if inc[k] is not None)
            if s_ > 1 + 1e-6:
                p.append("%s: income character shares sum to %.3f (more than 1)" % (hid, s_))
            if h["performance_source"]["kind"] == "price_series" and not h["performance_source"]["series_ref"]:
                p.append("%s: price_series needs a series_ref" % hid)
            if h["performance_source"]["kind"] == "labelled_proxy" and not (h["performance_source"]["proxy_label"] and h["performance_source"]["proxy_reason"]):
                p.append("%s: a proxy must be labelled and its reason stated" % hid)
            if h["performance_source"]["kind"] == "deposit_rate" and "Rate Cap" in (h["performance_source"]["series_ref"] or ""):
                p.append("%s: the FDIC rate cap is a regulatory ceiling, not a rate paid; use the National Rate series" % hid)
            if h["product_type"] in ("fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity") and a["account_type"] not in ("annuity_qualified", "annuity_nonqualified"):
                p.append("%s: an annuity product sits in an annuity account" % hid)
            if h["product_type"] == "indexed_annuity":
                an_ = a["account_facts"].get("annuity")
                if an_ is not None and an_["annuity_type"] not in ("fixed_indexed", "index_linked"):
                    p.append("%s: an indexed_annuity holding needs annuity_type fixed_indexed or index_linked" % hid)
                _it = (an_ or {}).get("indexed_terms") or {}
                _synth = _it.get("return_basis") == "synthetic_index_model"           # D1 (30 Nov 2026, additive): the synthetic index-crediting model
                _why = (h["performance_source"]["proxy_reason"] or "")
                if h["performance_source"]["kind"] != "labelled_proxy" or not (h["performance_source"]["proxy_label"] and ("not modelled from data" in _why or (_synth and "synthetic index model" in _why))):
                    p.append("%s: an indexed annuity has a labelled proxy performance source whose reason says 'return not modelled from data' (or, with return_basis synthetic_index_model, 'synthetic index model')" % hid)
                if _it.get("return_modelled_from_data") is True and not _synth:
                    p.append("%s: return_modelled_from_data may be true only with return_basis synthetic_index_model" % hid)
    if abs(total - ci["total_value"]) > EPS:
        p.append("accounts sum %.2f differs from total_value %.2f" % (total, ci["total_value"]))
    for k, v in scope.items():
        if abs(v - ci["value_by_scope"][k]) > EPS:
            p.append("value_by_scope.%s is %.2f, accounts give %.2f" % (k, ci["value_by_scope"][k], v))
    wr = ci["wealth_reconciliation"]
    if abs((ci["total_value"] + wr["excluded_value"] - wr["persona_investable_wealth"]) - wr["difference"]) > EPS:
        p.append("wealth_reconciliation.difference is not total_value plus excluded_value minus persona_investable_wealth")
    if wr["pass"] != (abs(wr["difference"]) <= wr["tolerance"] + EPS):
        p.append("wealth_reconciliation.pass disagrees with difference and tolerance")
    if not wr["pass"]:
        p.append("total value plus excluded value does not match the persona's investable wealth within the tolerance")
    if persona is not None:
        if ci["persona_id"] != persona["persona_id"]:
            p.append("ci.persona_id differs from the persona")
        if ci["tax_year"] != persona["tax_year"] or ci["valuation_date"] != persona["valuation_date"]:
            p.append("tax_year or valuation_date differ from the persona")
        if abs(wr["persona_investable_wealth"] - persona["wealth"]["investable_wealth"]) > EPS:
            p.append("wealth_reconciliation holds a different persona wealth than the persona record")
        spouse = persona["household"].get("spouse")
        for a in accounts:
            if a["owner"] in ("spouse", "joint") and (spouse is None or persona["household"]["filing_status"] in UNMARRIED):
                p.append("%s: owner %s but the persona has no spouse" % (a["account_id"], a["owner"]))
        # annuity income start: the age (of the annuitant) and the date, when both are given, must agree with that person's date of birth (tolerance one year)
        for a in accounts:
            an = a["account_facts"].get("annuity")
            if an and an["income_start_age"] is not None and an["income_start_date"] and an["annuitant"] in ("primary", "spouse"):
                person = persona["household"]["primary"] if an["annuitant"] == "primary" else persona["household"].get("spouse")
                if person is None:
                    p.append("%s: annuitant %s but the persona has no such person" % (a["account_id"], an["annuitant"]))
                else:
                    age_at_start = (_d(an["income_start_date"]) - _d(person["date_of_birth"])).days / 365.25
                    if abs(age_at_start - an["income_start_age"]) > 1.0:
                        p.append("%s: income_start_age %.1f and income_start_date (age %.1f of the %s) disagree" % (a["account_id"], an["income_start_age"], age_at_start, an["annuitant"]))
    return p
