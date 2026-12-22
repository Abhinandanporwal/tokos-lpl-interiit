"""Seeded random, realistic test cases: persona (one of the 54, perturbed), CI (CI-schema 0.1.0 record that passes ci.schema.json and rules.check), PI weights.
Everything generated here is SYNTHETIC and is labelled so in provenance. The PS example client is NOT used (decision D10).
Real tickers and real cost rows come from the cost table; lots, basis, dates and annuity contracts are DRAWN (labelled).
"""
import os as _os_v12
#  (29 Nov 2026): the legacy tests pin 's default exit behaviour, so they run WITHOUT the synthetic annuity package even when its environment variables are set;
# tests/test_synth_annuity.py puts the variables back for its own tests (SYNTH_ENV).
SYNTH_ENV = {k: (_os_v12.environ[k] if _os_v12.environ.get("LPL_TESTS_KEEP_PACKAGE") else _os_v12.environ.pop(k)) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT") if k in _os_v12.environ}      # LPL_TESTS_KEEP_PACKAGE=1 keeps them: runs the legacy tests in  mode to see which  pins differ
import copy
import csv
import datetime as dt
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "..", "reference")
sys.path.insert(0, os.path.join(REF, "ci", "validators"))
import rules  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from transition.legacy_ci import blank_annuity_facts  # noqa: E402

SCHEMA = json.load(open(os.path.join(REF, "ci", "schema", "ci.schema.json"), encoding="utf-8"))
VALID = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
PERSONAS = json.load(open(os.path.join(REF, "personas", "records", "all_personas.json"), encoding="utf-8"))
COSTROWS = list(csv.DictReader(open(os.path.join(REF, "costs", "COST_TABLE_BY_PRODUCT.csv"), encoding="utf-8")))
EXPO = {"us_large_cap": "etfs_and_mutual_funds"}
TRADABLE = [r for r in COSTROWS if r["can_be_held_in_lpl_sam"] == "yes" and r["instrument_kind"] in ("etf", "mutual_fund", "us_stock", "money_market_fund") and r["product_id"] != "IVV_2"]
ETF = [r["product_id"] for r in TRADABLE if r["instrument_kind"] == "etf"]
MF = [r["product_id"] for r in TRADABLE if r["instrument_kind"] in ("mutual_fund", "money_market_fund")]
STK = [r["product_id"] for r in TRADABLE if r["instrument_kind"] == "us_stock"]
KIND = {r["product_id"]: r["instrument_kind"] for r in COSTROWS}
DOMAIN = {"etf": "etfs_and_mutual_funds", "mutual_fund": "etfs_and_mutual_funds", "money_market_fund": "cash_and_t_bills", "us_stock": "equities_and_indices"}
PTYPE = {"etf": "etf", "mutual_fund": "mutual_fund", "money_market_fund": "money_market_fund", "us_stock": "stock"}
EXPOSURE = {"etf": "us_total_mid_small", "mutual_fund": "us_large_cap", "money_market_fund": "cash_and_t_bills", "us_stock": "individual_stock"}


def exit_none():
    return {"kind": "none", "applies_to": None, "anchor_date": None, "end_date": None, "schedule": [], "free_withdrawal_pct": None, "market_value_adjustment": None}


def mk_lot(lid, mv, basis, acq, status="known", how="purchase"):
    return {"lot_id": lid, "acquisition_date": acq, "units": None, "market_value": round(mv, 2), "basis_total": None if basis is None else round(basis, 2), "basis_status": status,
            "how_acquired": how, "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}


def mk_holding(hid, ticker, mv, lots, ptype=None, exit_terms=None):
    k = KIND.get(ticker, "etf")
    return {"holding_id": hid, "holding_name": "synthetic " + hid, "product_type": ptype or PTYPE[k], "exposure_class": EXPOSURE[k], "data_domain": DOMAIN[k],
            "product_ref": {"ticker": ticker, "cusip": None, "catalog_id": None}, "market_value": round(mv, 2), "units": None,
            "performance_source": {"kind": "price_series", "series_ref": ticker, "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None},
            "costs": {"expense_ratio_gross": None, "expense_ratio_net": None, "fee_12b1": None, "front_load": None, "cost_to_sell_per_trade": None, "cost_to_sell_pct": None, "expense_source": "unknown"},
            "exit_terms": exit_terms or exit_none(),
            "income": {"trailing_yield": None, "ordinary_interest": None, "ordinary_dividend": None, "qualified_dividend": None, "tax_exempt_interest": None, "tax_exempt_issuer_state": None,
                       "treasury_interest": None, "reit_dividend": None, "capital_gain_distribution": None, "return_of_capital": None, "character_source": "unknown"},
            "liquidity": {"sellable": True, "days_to_sell": None, "lockup_end_date": None, "redemption_frequency": "daily"},
            "tax_flags": {"qsbs": {"flag": None, "issue_date": None, "issuer_gross_assets_at_issue": None}, "qof": {"flag": None, "deferred_gain": None, "investment_date": None}, "k1_reporting": None, "collectible": None, "foreign_tax_paid": None, "purchased_within_30_days": None},
            "lots": lots}


def blocks(**kw):
    b = {k: None for k in ["retirement", "roth", "annuity", "hsa", "bank", "education_or_custodial", "inherited_ira", "equity_compensation"]}
    b.update(kw)
    return b


def mk_account(aid, atype, bucket, holdings, facts, scope="in_scope", transferable=True, other_firm=False, adv=None, owner="primary"):
    return {"account_id": aid, "account_type": atype, "tax_bucket": bucket, "owner": owner, "registration": "individual", "scope": scope, "custodian_other_firm": other_firm,
            "transferable_in_kind": transferable, "advisory_fee": {"rate": adv, "paid_from_account_id": None}, "plan_fee": {"annual_amount": None, "rate": None}, "value": round(sum(h["market_value"] for h in holdings), 2),
            "account_facts": facts, "holdings": holdings}


def retirement_block():
    return {"after_tax_basis": 0.0, "prior_year_end_balance": None, "separation_date": None, "simple_first_participation_date": None, "employer_stock": None,
            "amounts_rolled_into_457b": None, "qlac_purchased": None, "distributions_taken_this_year": 0.0, "rmd_taken_this_year": None}


def annuity_block(qualified, inv, issue, annuitised=False):
    return {"annuity_type": "fixed", "qualified": qualified, "investment_in_contract": inv, "issue_date": issue, "annuitised": annuitised, "income_start_date": None,
            "exclusion_ratio_expected_return": None, "guaranteed_payout_rate": None, "income_rider_value": None, "bonus_recapture": None, "guarantee_period_years": None,
            "crediting_rate": None, "annual_charges": {"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None},
            "owner_annuitant_beneficiary_differ": None, "spousal_continuation": None, "state_of_issue": None, "earlier_1035_exchange_date": None, "partial_1035_dates": [], "death_benefit": None, **dict(blank_annuity_facts(), annual_income_amount=(round(0.06 * (inv or 0.0), 2) if annuitised else None))}      # the final schema: an annuitised contract needs an income amount or a start


NULLED = {}                                               # account id -> the contract fields drawn null in the LAST generated CI (the batch reads it)
DRAW_NULLS = os.environ.get("GEN_NULLS", "1") != "0"      # GEN_NULLS=0 reproduces the generator of before R9 (every contract field present) for an A/B regression


def draw_contract_nulls(persona, aid, hv, ex, ab):
    """R9 (Q36): leave some LEGAL optional contract fields null / incomplete, drawn from a SEPARATE random stream (keyed by persona and account id) so every other draw of every
    seeded case is unchanged. Every null here is legal under ci.schema.json + rules.check (checked by the batch: all CIs still validate). Returns the list of nulled fields."""
    if not DRAW_NULLS:
        return []
    nr = random.Random("%s|%s|contract-nulls" % (persona["persona_id"], aid))
    hit = []
    if nr.random() < 0.10:
        ex["free_withdrawal_pct"] = None
        hit.append("free_withdrawal_pct")
    if nr.random() < 0.10:
        ab["investment_in_contract"] = None
        hit.append("investment_in_contract")
    if nr.random() < 0.06:
        ab["annuitised"] = None
        hit.append("annuitised")
    if nr.random() < 0.06:
        ab["issue_date"] = None
        hit.append("issue_date")
    u = nr.random()
    if u < 0.06:
        ex["anchor_date"] = None
        hit.append("exit_terms.anchor_date")
    elif u < 0.12:
        ex["schedule"] = []
        hit.append("exit_terms.schedule")
    if nr.random() < 0.15:
        ab["bonus_recapture"] = nr.choice([True, False])
        hit.append("bonus_recapture")
    if nr.random() < 0.12:
        ab["income_rider_value"] = round(hv * nr.uniform(0.3, 1.0), 2)
        ab["guaranteed_payout_rate"] = round(nr.uniform(0.04, 0.07), 4)
        hit.append("income_rider_value")
    if nr.random() < 0.10:
        ex["market_value_adjustment"] = None
        hit.append("market_value_adjustment")
    return hit


def date_ago(rng, val, lo_days, hi_days):
    return (dt.date.fromisoformat(val) - dt.timedelta(days=rng.randint(lo_days, hi_days))).isoformat()


def random_persona(rng):
    p = copy.deepcopy(rng.choice(PERSONAS))
    p["persona_id"] = p["persona_id"] + "-r%d" % rng.randint(0, 9999)
    p["liquidity"]["cash_available_for_taxes"] = rng.choice([0.0, 0.0, 2000.0, 10000.0, 50000.0])
    return p


def random_ci(rng, persona, n_accounts=None, allow=("taxable", "ira", "roth", "annuity_nq", "annuity_q", "plan", "deposit", "held_away", "outside"), max_holdings=5):
    val = persona["valuation_date"]
    wealth = persona["wealth"]["investable_wealth"]
    total_target = wealth * rng.uniform(0.6, 0.95)
    kinds = [k for k in allow]
    rng.shuffle(kinds)
    n_accounts = n_accounts or rng.randint(1, min(5, len(kinds)))
    kinds = kinds[:n_accounts]
    shares = [rng.random() + 0.2 for _ in kinds]
    s = sum(shares)
    accounts, n = [], 0
    for kind, sh in zip(kinds, shares):
        value = total_target * sh / s
        n += 1
        aid = "A%d" % n
        nh = rng.randint(1, max_holdings)
        cuts = sorted(rng.random() for _ in range(nh - 1))
        parts = [b - a for a, b in zip([0.0] + cuts, cuts + [1.0])]
        hs = []
        for hi, pt in enumerate(parts):
            hv = value * pt
            if hv < 50:
                continue
            pool = ETF if rng.random() < 0.55 else (MF if rng.random() < 0.6 else STK)
            tk = rng.choice(pool)
            hid = "%sH%d" % (aid, hi)
            if kind in ("taxable", "outside", "held_away"):
                nl = rng.randint(1, 3)
                lc = sorted(rng.random() for _ in range(nl - 1))
                lp = [b - a for a, b in zip([0.0] + lc, lc + [1.0])]
                lots = []
                for li, q in enumerate(lp):
                    mv = hv * q
                    br = max(0.2, min(1.4, rng.gauss(0.7, 0.3)))
                    if rng.random() < 0.08:
                        lots.append(mk_lot("%sL%d" % (hid, li), mv, None, None, "unknown", "other"))
                    else:
                        lots.append(mk_lot("%sL%d" % (hid, li), mv, mv * br, date_ago(rng, val, 20, 4500)))
                h = mk_holding(hid, tk, hv, lots)
            else:
                h = mk_holding(hid, tk, hv, [mk_lot("%sL0" % hid, hv, None, None, "not_applicable", "other")])
            hs.append(h)
        if not hs:
            n -= 1
            continue
        if kind == "taxable":
            accounts.append(mk_account(aid, "taxable_brokerage", "taxable", hs, blocks(), other_firm=rng.random() < 0.3, adv=rng.choice([None, 0.01, 0.012])))
        elif kind == "outside":
            accounts.append(mk_account(aid, "taxable_brokerage", "taxable", hs, blocks(), other_firm=True))
        elif kind == "held_away":
            accounts.append(mk_account(aid, "taxable_brokerage", "taxable", hs, blocks(), scope="held_away", other_firm=True))
        elif kind == "ira":
            accounts.append(mk_account(aid, "traditional_ira", "tax_deferred", hs, blocks(retirement=retirement_block()), other_firm=rng.random() < 0.3))
        elif kind == "plan":
            rb = retirement_block()
            if rng.random() < 0.5:
                rb["separation_date"] = date_ago(rng, val, 400, 4000)      # a separated plan may be rolled over; otherwise it stays out of the base
            accounts.append(mk_account(aid, "plan_401k_traditional", "tax_deferred", hs, blocks(retirement=rb), transferable=rng.random() < 0.7, other_firm=True))
        elif kind == "roth":
            accounts.append(mk_account(aid, "roth_ira", "tax_free", hs, blocks(roth={"first_contribution_year": 2015, "conversions": [], "distributions_this_year": {"amount": None, "taxable_part": None}})))
        elif kind == "deposit":
            hv = value
            h = mk_holding(aid + "H0", "SPAXX", hv, [mk_lot(aid + "H0L0", hv, hv, date_ago(rng, val, 20, 900))])
            h["product_type"], h["product_ref"]["ticker"] = "bank_deposit", None
            h["performance_source"] = {"kind": "deposit_rate", "series_ref": "FDIC national rate", "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}
            accounts.append(mk_account(aid, "bank_deposit", "taxable", [h], blocks(bank={"rate": 0.02, "maturity_date": None, "early_withdrawal_penalty_months": None, "fdic_insured": True})))
        elif kind in ("annuity_nq", "annuity_q"):
            q = kind == "annuity_q"
            hv = value
            issue = date_ago(rng, val, 200, 3200)
            inv = hv * rng.uniform(0.5, 1.0)
            sched = [{"from_year": i + 1, "rate": r} for i, r in enumerate([0.07, 0.07, 0.06, 0.05, 0.04, 0.03, 0.02])]
            end = (dt.date.fromisoformat(issue) + dt.timedelta(days=int(365.25 * 7))).isoformat()
            ex = {"kind": "surrender_charge", "applies_to": "both", "anchor_date": issue, "end_date": end, "schedule": sched, "free_withdrawal_pct": rng.choice([0.0, 0.10]), "market_value_adjustment": rng.random() < 0.3}
            h = mk_holding(aid + "H0", "SPY", hv, [mk_lot(aid + "H0L0", hv, None, None, "not_applicable", "other")], ptype="fixed_annuity", exit_terms=ex)
            h["product_ref"]["ticker"] = None
            h["exposure_class"], h["data_domain"] = "annuity", "annuities"
            h["performance_source"] = {"kind": "crediting_rate", "series_ref": None, "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}
            ab = annuity_block(q, round(inv, 2), issue, annuitised=rng.random() < 0.15)
            NULLED[aid] = draw_contract_nulls(persona, aid, hv, ex, ab)
            accounts.append(mk_account(aid, "annuity_qualified" if q else "annuity_nonqualified", "tax_deferred" if q else "after_tax_deferred_growth", [h], blocks(annuity=ab)))
    if not accounts:
        return None
    total = round(sum(a["value"] for a in accounts), 2)
    in_scope = round(sum(a["value"] for a in accounts if a["scope"] == "in_scope"), 2)
    held = round(sum(a["value"] for a in accounts if a["scope"] == "held_away"), 2)
    ci = {"schema_version": "0.1.0", "ci_id": "CI-" + persona["persona_id"], "persona_id": persona["persona_id"], "persona_schema_version": persona["schema_version"], "variant_id": "synthetic",
          "origin": "stress", "generation": {"tier": "stress_pool", "seed": None, "generator_version": "tests/gen.py", "plausibility_score": None, "plausibility_percentile": None, "coverage_cell": None},
          "valuation_date": val, "tax_year": persona["tax_year"], "dollar_basis": "2026_usd", "total_value": total,
          "wealth_reconciliation": {"persona_investable_wealth": wealth, "excluded_value": round(wealth - total, 2), "difference": 0.0, "tolerance": 0.0, "pass": True},
          "value_by_scope": {"in_scope": in_scope, "held_away": held, "restricted": 0.0}, "aggregates": {"prior_year_end_traditional_balance": {"primary": None, "spouse": None}},
          "accounts": accounts, "derived": {**{k: None for k in ["after_tax_liquidation_value", "embedded_gain_short_term", "embedded_gain_long_term", "exit_charges_total", "max_position_share", "blended_expense_ratio",
                                                                  "effective_fee_drag", "equity_share", "income_yield", "guaranteed_income_at_start_age", "annualised_volatility", "worst_backtest_fall"]},
                                            "tax_bucket_shares": None},
          "provenance": [{"field": "/accounts", "source_type": "synthetic", "confidence": "low", "source": "tests/gen.py", "note": "randomly generated test case"}], "unknown_fields": []}
    return ci


def random_pi(rng, ci, n=None, overlap=0.6):
    held = sorted({h["product_ref"]["ticker"] for a in ci["accounts"] for h in a["holdings"] if h["product_ref"]["ticker"] and KIND.get(h["product_ref"]["ticker"]) in ("etf", "mutual_fund", "us_stock", "money_market_fund")})
    n = n or rng.randint(2, 12)
    pick = [t for t in held if rng.random() < overlap][: n // 2 + 1]
    while len(pick) < n:
        t = rng.choice(ETF if rng.random() < 0.7 else MF + ETF)
        if t not in pick:
            pick.append(t)
    w = [rng.random() ** 2 + 0.02 for _ in pick]
    s = sum(w)
    d = {t: x / s for t, x in zip(pick, w)}
    if rng.random() < 0.15:
        d["CASH"] = 0.05
        s2 = sum(d.values())
        d = {k: v / s2 for k, v in d.items()}
    return {"weights": d}


def pi_equal_ci(ci):
    """PI = CI weights over the movable base (cell-exact); used for the 'PI = CI costs $0' property"""
    w = {}
    for a in ci["accounts"]:
        if a["scope"] != "in_scope" or a["transferable_in_kind"] is False:
            continue
        if a["account_type"].startswith("plan_"):
            continue        # mirrors the engine: an employer plan is out of the base unless a rollover move is given
        for h in a["holdings"]:
            if h["product_type"] in ("fixed_annuity", "variable_annuity", "income_annuity"):
                continue
            k = h["product_ref"]["ticker"] or "CASH"
            w[k] = w.get(k, 0.0) + h["market_value"]
    s = sum(w.values())
    return {"weights": {k: v / s for k, v in w.items()}}


def validate(ci, persona):
    errs = [e.message for e in VALID.iter_errors(ci)]
    return errs + rules.check(ci, persona)


def random_case(seed, **kw):
    for attempt in range(50):
        rng = random.Random(seed * 1000 + attempt)
        persona = random_persona(rng)
        ci = random_ci(rng, persona, **kw)
        if ci is None:
            continue
        errs = validate(ci, persona)
        if errs:
            continue
        return ci, random_pi(rng, ci), persona
    raise RuntimeError("could not generate a valid case for seed %d" % seed)


def assemble_ci(persona, accounts, ci_id="CI-HAND"):
    """wrap hand-built account dicts into a valid CI-schema record (persona wealth is set to the CI total so the strict wealth rule passes)"""
    total = round(sum(a["value"] for a in accounts), 2)
    persona["wealth"]["investable_wealth"] = total
    val = persona["valuation_date"]
    scope = {"in_scope": 0.0, "held_away": 0.0, "restricted": 0.0}
    for a in accounts:
        scope[a["scope"]] = round(scope[a["scope"]] + a["value"], 2)
    return {"schema_version": "0.1.0", "ci_id": ci_id, "persona_id": persona["persona_id"], "persona_schema_version": persona["schema_version"], "variant_id": "hand", "origin": "curated",
            "generation": {"tier": "hand_specified", "seed": None, "generator_version": None, "plausibility_score": None, "plausibility_percentile": None, "coverage_cell": None},
            "valuation_date": val, "tax_year": 2026, "dollar_basis": "2026_usd", "total_value": total,
            "wealth_reconciliation": {"persona_investable_wealth": total, "excluded_value": 0.0, "difference": 0.0, "tolerance": 0.0, "pass": True},
            "value_by_scope": scope, "aggregates": {"prior_year_end_traditional_balance": {"primary": None, "spouse": None}},
            "accounts": accounts, "derived": {**{k: None for k in ["after_tax_liquidation_value", "embedded_gain_short_term", "embedded_gain_long_term", "exit_charges_total", "max_position_share",
                                                                  "blended_expense_ratio", "effective_fee_drag", "equity_share", "income_yield", "guaranteed_income_at_start_age",
                                                                  "annualised_volatility", "worst_backtest_fall"]}, "tax_bucket_shares": None},
            "provenance": [{"field": "/accounts", "source_type": "synthetic", "confidence": "low", "source": "tests", "note": "hand-built test case"}], "unknown_fields": []}


def hand_annuity_account(aid, value, issue, qualified=False, annuitised=False, inv=None, free=0.10, state_end_years=7):
    sched = [{"from_year": i + 1, "rate": r} for i, r in enumerate([0.07, 0.07, 0.06, 0.05, 0.04, 0.03, 0.02])]
    end = (dt.date.fromisoformat(issue) + dt.timedelta(days=int(365.25 * state_end_years))).isoformat()
    ex = {"kind": "surrender_charge", "applies_to": "both", "anchor_date": issue, "end_date": end, "schedule": sched, "free_withdrawal_pct": free, "market_value_adjustment": False}
    h = mk_holding(aid + "H0", "SPY", value, [mk_lot(aid + "H0L0", value, None, None, "not_applicable", "other")], ptype="fixed_annuity", exit_terms=ex)
    h["product_ref"]["ticker"] = None
    h["exposure_class"], h["data_domain"] = "annuity", "annuities"
    h["performance_source"] = {"kind": "crediting_rate", "series_ref": None, "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}
    return mk_account(aid, "annuity_qualified" if qualified else "annuity_nonqualified", "tax_deferred" if qualified else "after_tax_deferred_growth", [h],
                      blocks(annuity=annuity_block(qualified, inv if inv is not None else value * 0.7, issue, annuitised)))
