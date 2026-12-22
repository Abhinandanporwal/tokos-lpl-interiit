"""Builds the four edge-case test pairs (persona + CI) in test_cases/ and validates them.

Run from anywhere:  python tools/build_edge_cases.py
All balances, lots, dates and contracts are MADE UP (not real clients, not generated CIs). Tickers exist in inputs/ASSET_DATA_V2.
Sample yields are trailing-12-month figures read from inputs/ASSET_DATA_V2 (see test_cases/README.md).
"""
import json, pathlib, sys
from jsonschema import Draft202012Validator

ROOT = pathlib.Path(__file__).resolve().parent.parent
INP = ROOT / "inputs"
sys.path.insert(0, str(INP / "CI_FINAL" / "validators"))
import rules  # noqa: E402

V = Draft202012Validator(json.loads((INP / "CI_FINAL/schema/ci.schema.json").read_text(encoding="utf-8")),
                         format_checker=Draft202012Validator.FORMAT_CHECKER)
PV = Draft202012Validator(json.loads((INP / "PERSONAS_FINAL/schema/persona.schema.json").read_text(encoding="utf-8")),
                          format_checker=Draft202012Validator.FORMAT_CHECKER)


def exit_none():
    return {"kind": "none", "applies_to": None, "anchor_date": None, "end_date": None, "schedule": [], "free_withdrawal_pct": None, "market_value_adjustment": None}


def lot(lid, mv, basis, acquired, status="known", how="purchase"):
    return {"lot_id": lid, "acquisition_date": acquired, "units": None, "market_value": mv, "basis_total": basis, "basis_status": status,
            "how_acquired": how, "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}


def one_lot(lid, mv):
    return [lot(lid, mv, None, None, "not_applicable", None)]


def income(y=None, **shares):
    """Sample income record. y = trailing yield; shares = character shares (ordinary_interest, qualified_dividend,...). No shares -> character unknown."""
    base = {"trailing_yield": y, "ordinary_interest": None, "ordinary_dividend": None, "qualified_dividend": None, "tax_exempt_interest": None,
            "tax_exempt_issuer_state": None, "treasury_interest": None, "reit_dividend": None, "capital_gain_distribution": None,
            "return_of_capital": None, "character_source": "unknown"}
    base.update(shares)
    if shares:
        base["character_source"] = "per_payment_data"
    return base


def holding(hid, name, ptype, expo, domain, mv, lots, ticker=None, kind="price_series", exit_terms=None, inc=None, perf=None, flags=None):
    ps = {"kind": kind, "series_ref": ticker, "first_date": None, "proxy_label": None, "proxy_reason": None,
          "distribution_data_tier": None, "data_tier_label": None}
    if perf:
        ps.update(perf)
    tf = {"qsbs": {"flag": None, "issue_date": None, "issuer_gross_assets_at_issue": None},
          "qof": {"flag": None, "deferred_gain": None, "investment_date": None}, "k1_reporting": None, "collectible": None,
          "foreign_tax_paid": None, "purchased_within_30_days": None}
    if flags:
        tf.update(flags)
    return {
        "holding_id": hid, "holding_name": name, "product_type": ptype, "exposure_class": expo, "data_domain": domain,
        "product_ref": {"ticker": ticker, "cusip": None, "catalog_id": None}, "market_value": mv, "units": None,
        "performance_source": ps,
        "costs": {"expense_ratio_gross": None, "expense_ratio_net": None, "fee_12b1": None, "front_load": None, "cost_to_sell_per_trade": None,
                  "cost_to_sell_pct": None, "expense_source": "unknown"},
        "exit_terms": exit_terms or exit_none(),
        "income": inc or income(),
        "liquidity": {"sellable": True, "days_to_sell": None, "lockup_end_date": None, "redemption_frequency": "daily"},
        "tax_flags": tf,
        "lots": lots,
    }


EQ = "equities_and_indices"
FD = "etfs_and_mutual_funds"
BD = "bonds_nominal_treasuries"
TP = "tips"
CS = "cash_and_t_bills"
GD = "gold_and_commodities"
BT = "bitcoin_ethereum"
RE = "real_estate_listed"


def blocks(**kw):
    b = {k: None for k in rules.BLOCKS}
    b.update(kw)
    return b


def retirement_block(prior, after_tax=0.0):
    return {"after_tax_basis": after_tax, "prior_year_end_balance": prior, "separation_date": None, "simple_first_participation_date": None,
            "employer_stock": None, "amounts_rolled_into_457b": None, "qlac_purchased": None, "distributions_taken_this_year": 0.0, "rmd_taken_this_year": None}


def roth_block(year, conversions=()):
    return {"first_contribution_year": year, "conversions": [{"year": y, "amount": a} for y, a in conversions],
            "distributions_this_year": {"amount": None, "taxable_part": None}}


def account(aid, atype, holdings, facts, owner="primary", registration="individual", scope="in_scope", plan_fee_rate=None):
    return {"account_id": aid, "account_type": atype, "tax_bucket": rules.BUCKET_OF[atype], "owner": owner, "registration": registration, "scope": scope,
            "custodian_other_firm": None, "transferable_in_kind": None, "advisory_fee": {"rate": None, "paid_from_account_id": None},
            "plan_fee": {"annual_amount": None, "rate": plan_fee_rate},
            "value": round(sum(h["market_value"] for h in holdings), 2), "account_facts": facts, "holdings": holdings}


def ci(case, persona, accounts, excluded, prior_trad):
    total = round(sum(a["value"] for a in accounts), 2)
    wealth = persona["wealth"]["investable_wealth"]
    diff = round(total + excluded - wealth, 2)
    scope = {k: round(sum(a["value"] for a in accounts if a["scope"] == k), 2) for k in ("in_scope", "held_away", "restricted")}
    return {
        "schema_version": "0.1.0", "ci_id": "CI-%s-%s" % (persona["persona_id"], case), "persona_id": persona["persona_id"],
        "persona_schema_version": persona["schema_version"], "variant_id": case, "origin": "curated",
        "generation": {"tier": "hand_specified", "seed": None, "generator_version": None, "plausibility_score": None, "plausibility_percentile": None, "coverage_cell": None},
        "valuation_date": persona["valuation_date"], "tax_year": persona["tax_year"], "dollar_basis": "2026_usd", "total_value": total,
        "wealth_reconciliation": {"persona_investable_wealth": wealth, "excluded_value": excluded, "difference": diff, "tolerance": 0.0, "pass": abs(diff) <= 0.01},
        "value_by_scope": scope,
        "aggregates": {"prior_year_end_traditional_balance": prior_trad},
        "accounts": accounts,
        "derived": {**{k: None for k in ["after_tax_liquidation_value", "embedded_gain_short_term", "embedded_gain_long_term", "exit_charges_total", "max_position_share",
                                         "blended_expense_ratio", "effective_fee_drag", "equity_share", "income_yield", "guaranteed_income_at_start_age",
                                         "annualised_volatility", "worst_backtest_fall"]}, "tax_bucket_shares": None},
        "provenance": [{"field": "/accounts", "source_type": "synthetic", "confidence": "low", "source": "hand-specified edge-case test for the retirement engine",
                        "note": "made-up balances, lots and dates; not a real client and not a generated CI"}],
        "unknown_fields": [],
    }


def fixed_annuity(qualified, investment, issue, crediting, surrender_to=None):
    an = {"annuity_type": "fixed", "qualified": qualified, "investment_in_contract": investment, "issue_date": issue, "annuitised": False,
          "income_start_date": None, "exclusion_ratio_expected_return": None, "guaranteed_payout_rate": None, "income_rider_value": None,
          "bonus_recapture": None, "guarantee_period_years": 5, "crediting_rate": crediting, "guaranteed_minimum_crediting_rate": 0.01, "premium_bonus_rate": None,
          "indexed_terms": None, "annuitant": "primary", "income_start_age": None, "annual_income_amount": None, "payout_option": None,
          "period_certain_years": None, "survivor_percent": None, "income_cola": {"kind": "none", "fixed_rate": None}, "rider_rollup_rate": None,
          "rider_rollup_end_age": None, "payout_rate_by_age": [],
          "annual_charges": {"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None},
          "owner_annuitant_beneficiary_differ": None, "spousal_continuation": None, "state_of_issue": None,
          "earlier_1035_exchange_date": None, "partial_1035_dates": [], "death_benefit": None}
    return an


def surrender(anchor, end, first_rate):
    n = int(end[:4]) - int(anchor[:4])
    return {"kind": "surrender_charge", "applies_to": "withdrawal", "anchor_date": anchor, "end_date": end,
            "schedule": [{"from_year": i + 1, "rate": round(first_rate - 0.01 * i, 4)} for i in range(n) if first_rate - 0.01 * i > 0],
            "free_withdrawal_pct": 0.10, "market_value_adjustment": False}


# ---------------------------------------------------------------------------------------------------------------
def case_4(p):
    """P46: couple aged 55 and 53, retired, 188,000 only, PA. Needs far more than the 4% rate gives. Mixed asset types, losses, no Social Security."""
    cd = holding("H5", "12-month bank CD (made up)", "cd", "bank_deposit_cd", CS, 10000.0, [lot("L5", 10000.0, 10000.0, "2026-06-30")],
                 kind="deposit_rate", perf={"series_ref": "National Rate, 12-month CD"}, inc=income(0.045, ordinary_interest=1.0))
    cd["liquidity"] = {"sellable": True, "days_to_sell": None, "lockup_end_date": "2027-06-30", "redemption_frequency": None}
    acc = [
        account("A1", "taxable_brokerage", [
            holding("H1", "Apple", "stock", "individual_stock", EQ, 18000.0, [lot("L1", 18000.0, 4000.0, "2018-03-01")], ticker="AAPL", inc=income(0.0031)),
            holding("H2", "iShares Bitcoin Trust ETF", "etf", "crypto", BT, 9000.0, [lot("L2", 9000.0, 14000.0, "2025-02-10")], ticker="IBIT", inc=income(0.0)),
            holding("H3", "Vanguard Real Estate ETF", "etf", "real_estate_listed", RE, 15000.0, [lot("L3", 15000.0, 19000.0, "2022-01-10")], ticker="VNQ",
                    inc=income(0.0356, ordinary_dividend=0.985, qualified_dividend=0.015)),
            holding("H4", "iShares TIPS Bond ETF", "etf", "tips", TP, 16000.0, [lot("L4", 16000.0, 17200.0, "2023-05-01")], ticker="TIP",
                    inc=income(0.0424, ordinary_interest=1.0)),
        ], blocks(), owner="joint", registration="joint"),
        account("A2", "bank_deposit", [cd], blocks(bank={"rate": 0.045, "maturity_date": "2027-06-30", "early_withdrawal_penalty_months": 3, "fdic_insured": True}),
                owner="joint", registration="joint"),
        account("A3", "traditional_ira", [
            holding("H6", "Vanguard Total International Stock ETF", "etf", "international_equity", FD, 30000.0, one_lot("L6", 30000.0), ticker="VXUS"),
            holding("H7", "Vanguard Total Bond Market ETF", "etf", "bonds_nominal", BD, 50000.0, one_lot("L7", 50000.0), ticker="BND"),
        ], blocks(retirement=retirement_block(79000.0))),
        account("A4", "roth_ira", [
            holding("H8", "SPDR Gold Shares", "etf", "gold_and_commodities", GD, 40000.0, one_lot("L8", 40000.0), ticker="GLD"),
        ], blocks(roth=roth_block(2012)), owner="spouse"),
    ]
    return ci("case_4", p, acc, 0.0, {"primary": 79000.0, "spouse": None})


def case_5(p):
    """P36: single, Alaska, age 74, 3.1 million. Concentrated single stocks with large gains, individual Treasury, REIT, inherited IRA, HSA, excluded wealth."""
    tnote = holding("H8", "US Treasury note 4.0% (made up lot)", "individual_treasury", "bonds_nominal", BD, 250000.0, [lot("L10", 250000.0, 250000.0, "2025-09-15")],
                    kind="labelled_proxy", perf={"proxy_label": "IEF", "proxy_reason": "no price series for one individual note; the intermediate Treasury fund stands in"},
                    inc=income(0.04, treasury_interest=1.0))
    acc = [
        account("A1", "taxable_brokerage", [
            holding("H1", "Apple", "stock", "individual_stock", EQ, 500000.0, [lot("L1", 400000.0, 22000.0, "2015-06-10"), lot("L2", 100000.0, 80000.0, "2024-03-05")],
                    ticker="AAPL", inc=income(0.0031)),
            holding("H2", "Johnson & Johnson", "stock", "individual_stock", EQ, 150000.0, [lot("L3", 150000.0, 48000.0, "2012-02-01")], ticker="JNJ", inc=income(0.0191)),
            holding("H3", "Exxon Mobil", "stock", "individual_stock", EQ, 100000.0, [lot("L4", 100000.0, 130000.0, "2022-02-14")], ticker="XOM", inc=income(0.0248)),
            holding("H4", "Vanguard S&P 500 ETF", "etf", "us_large_cap", FD, 300000.0, [lot("L5", 200000.0, 90000.0, "2014-04-01"), lot("L6", 100000.0, 70000.0, "2021-08-02")], ticker="VOO"),
            tnote,
            holding("H5", "Vanguard Real Estate ETF", "etf", "real_estate_listed", RE, 150000.0, [lot("L7", 150000.0, 120000.0, "2019-03-12")], ticker="VNQ",
                    inc=income(0.0356, ordinary_dividend=0.985, qualified_dividend=0.015)),
        ], blocks()),
        account("A2", "traditional_ira", [
            holding("H6", "Vanguard Total Bond Market ETF", "etf", "bonds_nominal", BD, 400000.0, one_lot("L8", 400000.0), ticker="BND"),
            holding("H7", "Vanguard Total International Stock ETF", "etf", "international_equity", FD, 250000.0, one_lot("L9", 250000.0), ticker="VXUS"),
            holding("H9", "Vanguard Balanced Index Fund Admiral", "mutual_fund", "balanced_target_date", FD, 350000.0, one_lot("L11", 350000.0), ticker="VBIAX"),
        ], blocks(retirement=retirement_block(1010000.0))),
        account("A3", "roth_ira", [
            holding("H10", "Invesco QQQ Trust", "etf", "us_growth_nasdaq", FD, 250000.0, one_lot("L12", 250000.0), ticker="QQQ"),
        ], blocks(roth=roth_block(2000))),
        account("A4", "inherited_ira", [
            holding("H11", "Vanguard Total Bond Market ETF", "etf", "bonds_nominal", BD, 60000.0, one_lot("L13", 60000.0), ticker="BND"),
        ], blocks(inherited_ira={"owner_death_date": "2020-05-01", "beneficiary_relationship": "other_individual", "owner_reached_required_beginning_date": True}),
                scope="restricted"),
        account("A5", "hsa", [
            holding("H12", "Vanguard Federal Money Market Fund", "money_market_fund", "cash_and_t_bills", CS, 42000.0, one_lot("L14", 42000.0), ticker="VMFXX"),
        ], blocks(hsa={"distributions_this_year": {"qualified_medical": 0.0, "other": 0.0}})),
    ]
    return ci("case_5", p, acc, 311000.0, {"primary": 1010000.0, "spouse": None})


def case_6(p):
    """P54: couple aged 78 and 76, both still working (self-employed income 289,000 and wages 156,000), retire at 81 and 79. Required distributions start while working."""
    acc = [
        account("A1", "sep_ira", [
            holding("H1", "Vanguard Balanced Index Fund Admiral", "mutual_fund", "balanced_target_date", FD, 150000.0, one_lot("L1", 150000.0), ticker="VBIAX"),
        ], blocks(retirement=retirement_block(152000.0))),
        account("A2", "traditional_ira", [
            holding("H2", "Vanguard Total Bond Market ETF", "etf", "bonds_nominal", BD, 80000.0, one_lot("L2", 80000.0), ticker="BND"),
            holding("H3", "Vanguard S&P 500 ETF", "etf", "us_large_cap", FD, 120000.0, one_lot("L3", 120000.0), ticker="VOO"),
        ], blocks(retirement=retirement_block(205000.0))),
        account("A3", "plan_401k_roth", [
            holding("H4", "Vanguard Total Stock Market ETF", "etf", "us_total_mid_small", FD, 90000.0, one_lot("L4", 90000.0), ticker="VTI"),
        ], blocks(roth=roth_block(2008)), owner="spouse", plan_fee_rate=0.003),
        account("A4", "taxable_brokerage", [
            holding("H5", "Schwab U.S. Dividend Equity ETF", "etf", "us_large_cap", FD, 70000.0,
                    [lot("L5", 45000.0, 21000.0, "2015-09-01"), lot("L6", 25000.0, 24000.0, "2025-04-01")], ticker="SCHD", inc=income(0.0298, qualified_dividend=1.0)),
            holding("H6", "iShares TIPS Bond ETF", "etf", "tips", TP, 40000.0, [lot("L7", 40000.0, 38000.0, "2023-02-01")], ticker="TIP", inc=income(0.0424, ordinary_interest=1.0)),
            holding("H7", "Vanguard Federal Money Market Fund", "money_market_fund", "cash_and_t_bills", CS, 20000.0, [lot("L8", 20000.0, 20000.0, "2026-05-01")], ticker="VMFXX"),
        ], blocks(), owner="joint", registration="joint"),
    ]
    return ci("case_6", p, acc, 0.0, {"primary": 357000.0, "spouse": None})


def case_7(p):
    """P53: couple aged 56 and 54, retired, 2.4 million, most of it in retirement accounts (penalty years before 59 and a half). Bitcoin, physical gold,
    REIT, T-bill fund, Roth conversion inside 5 years, 529 plan, qualified fixed annuity with surrender charges, excluded wealth."""
    gold = holding("H8", "Physical gold (made up lot)", "gold_spot", "gold_and_commodities", GD, 60000.0, [lot("L8", 60000.0, 40000.0, "2019-05-20")],
                   ticker="GLD", inc=income(0.0), kind="labelled_proxy", perf={"proxy_label": "GLD", "proxy_reason": "no series for the physical metal itself; the gold ETF stands in"},
                   flags={"collectible": True})
    btc = holding("H7", "Bitcoin held directly", "crypto_spot", "crypto", BT, 120000.0,
                  [lot("L6", 80000.0, 12000.0, "2020-12-01"), lot("L7", 40000.0, 45000.0, "2024-03-12")], ticker="BTC", inc=income(0.0))
    ann = holding("H14", "qualified fixed deferred annuity (made-up contract)", "fixed_annuity", "annuity", "annuities", 100000.0, one_lot("L14", 100000.0),
                  kind="crediting_rate", exit_terms=surrender("2024-01-15", "2031-01-15", 0.07))
    ann["liquidity"]["redemption_frequency"] = None
    acc = [
        account("A1", "rollover_ira", [
            holding("H1", "Vanguard S&P 500 ETF", "etf", "us_large_cap", FD, 500000.0, one_lot("L1", 500000.0), ticker="VOO"),
            holding("H2", "Vanguard Total Bond Market ETF", "etf", "bonds_nominal", BD, 300000.0, one_lot("L2", 300000.0), ticker="BND"),
            holding("H3", "Vanguard Total International Stock ETF", "etf", "international_equity", FD, 200000.0, one_lot("L3", 200000.0), ticker="VXUS"),
            holding("H4", "Schwab U.S. TIPS ETF", "etf", "tips", TP, 100000.0, one_lot("L4", 100000.0), ticker="SCHP"),
        ], blocks(retirement=retirement_block(1090000.0))),
        account("A2", "plan_401k_traditional", [
            holding("H5", "Vanguard 500 Index Fund Admiral", "mutual_fund", "us_large_cap", FD, 250000.0, one_lot("L5", 250000.0), ticker="VFIAX"),
            holding("H5b", "Vanguard Total Bond Market Index Fund Admiral", "mutual_fund", "bonds_nominal", BD, 150000.0, one_lot("L5b", 150000.0), ticker="VBTLX"),
        ], blocks(retirement=retirement_block(395000.0)), owner="spouse", plan_fee_rate=0.004),
        account("A3", "taxable_brokerage", [
            btc, gold,
            holding("H9", "Vanguard Federal Treasury-style T-bill fund (SGOV)", "etf", "cash_and_t_bills", CS, 100000.0, [lot("L9", 100000.0, 100000.0, "2026-01-12")],
                    ticker="SGOV", inc=income(0.0363, treasury_interest=1.0)),
            holding("H10", "Vanguard S&P 500 ETF", "etf", "us_large_cap", FD, 120000.0, [lot("L10", 120000.0, 70000.0, "2019-07-01")], ticker="VOO"),
            holding("H11", "Vanguard Real Estate ETF", "etf", "real_estate_listed", RE, 50000.0, [lot("L11", 50000.0, 52000.0, "2023-08-01")], ticker="VNQ",
                    inc=income(0.0356, ordinary_dividend=0.985, qualified_dividend=0.015)),
        ], blocks(), owner="joint", registration="joint"),
        account("A4", "roth_ira", [
            holding("H12", "Invesco QQQ Trust", "etf", "us_growth_nasdaq", FD, 120000.0, one_lot("L12", 120000.0), ticker="QQQ"),
        ], blocks(roth=roth_block(2010, conversions=[(2024, 40000.0)]))),
        account("A5", "education_529", [
            holding("H13", "Vanguard Balanced Index Fund Admiral", "mutual_fund", "balanced_target_date", FD, 70000.0, one_lot("L13", 70000.0), ticker="VBIAX"),
        ], blocks(education_or_custodial={"beneficiary_relationship": "child", "open_date": "2012-09-01", "contributions_total": 55000.0, "custodial": False}),
                scope="restricted", owner="joint", registration="joint"),
        account("A6", "annuity_qualified", [ann], blocks(annuity=fixed_annuity(True, 100000.0, "2024-01-15", 0.035))),
    ]
    return ci("case_7", p, acc, 118000.0, {"primary": 1090000.0, "spouse": 395000.0})


CASES = [("case_4_small_early_retired_couple_mixed_assets", "P46", case_4),
         ("case_5_rich_single_concentrated_stocks", "P36", case_5),
         ("case_6_couple_still_working_past_73", "P54", case_6),
         ("case_7_early_retired_couple_crypto_gold_529_annuity", "P53", case_7)]

if __name__ == "__main__":
    out_root = ROOT / "test_cases"
    ok = True
    for folder, pid, build in CASES:
        raw = (INP / "PERSONAS_FINAL/records" / (pid + ".json")).read_bytes()
        persona = json.loads(raw)
        record = build(persona)
        errs = [("schema", list(e.path), e.message[:160]) for e in V.iter_errors(record)]
        errs += [("rule", x) for x in rules.check(record, persona)]
        perrs = [list(e.path) for e in PV.iter_errors(persona)]
        print(folder, pid, "total", record["total_value"], "excluded", record["wealth_reconciliation"]["excluded_value"], "wealth",
              persona["wealth"]["investable_wealth"], "| CI problems:", len(errs), "| persona schema problems:", len(perrs))
        for e in errs[:12]:
            print("   ", e)
        if errs or perrs:
            ok = False
            continue
        d = out_root / folder
        d.mkdir(parents=True, exist_ok=True)
        (d / "persona.json").write_bytes(raw)                      # byte-identical copy of the persona record
        (d / "ci.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print("ALL OK" if ok else "NOT WRITTEN FOR FAILING CASES")
