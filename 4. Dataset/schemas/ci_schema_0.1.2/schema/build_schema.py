"""Builds ci/schema/ci.schema.json (JSON Schema draft 2020-12) and writes the same schema into the block of CI_SCHEMA.md.

Python 3, standard library only. Run from this folder:  python build_schema.py
The schema is defined here in code (helpers keep the many nullable fields consistent); the JSON file and the Markdown block
are generated from it, and tests/test_ci_schema.py checks that they are equal.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "0.1.2"

# ----------------------------------------------------------------------------- enums (see CI_SCHEMA.md section 3 for the data behind each)
ORIGIN = ["realistic", "curated", "stress", "boundary"]
TIER = ["realistic_pool", "stress_pool", "boundary_set", "hand_specified"]
ACCOUNT_TYPES = [
    "taxable_brokerage", "traditional_ira", "roth_ira", "rollover_ira", "sep_ira", "simple_ira",
    "plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental",
    "annuity_qualified", "annuity_nonqualified", "hsa",
    "education_529", "able", "utma_ugma", "inherited_ira", "inherited_roth_ira", "bank_deposit", "equity_compensation",
]
TAX_BUCKETS = ["taxable", "tax_deferred", "tax_free", "after_tax_deferred_growth"]
OWNERS = ["primary", "spouse", "joint", "trust"]
REGISTRATIONS = ["individual", "joint", "community_property", "trust"]
SCOPES = ["in_scope", "held_away", "restricted"]
PRODUCT_TYPES = [
    "stock", "etf", "mutual_fund", "money_market_fund", "individual_treasury", "bank_deposit", "cd", "crypto_spot", "gold_spot",
    "fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity",
]
EXPOSURE_CLASSES = [
    "individual_stock", "us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "bonds_nominal", "tips",
    "cash_and_t_bills", "balanced_target_date", "real_estate_listed", "gold_and_commodities", "crypto",
    "annuity", "bank_deposit_cd",
]
DATA_DOMAINS = [
    "equities_and_indices", "etfs_and_mutual_funds", "bonds_nominal_treasuries", "tips", "cash_and_t_bills", "gold_and_commodities",
    "bitcoin_ethereum", "real_estate_listed", "annuities",
]
PERFORMANCE_KINDS = ["price_series", "labelled_proxy", "crediting_rate", "deposit_rate"]
EXIT_KINDS = ["none", "redemption_fee", "deferred_sales_charge", "surrender_charge", "early_withdrawal_penalty"]
HOW_ACQUIRED = ["purchase", "gift", "inheritance", "reinvested_dividends", "employer_plan", "exchange_1035", "rollover", "other"]
BASIS_STATUS = ["known", "unknown", "not_applicable"]
SOURCE_TYPES = ["client_input", "lpl_reported", "lpl_rule", "research_benchmark", "derived", "public_proxy", "team_assumption", "synthetic", "catalog", "scf_calibration"]
CONFIDENCE = ["high", "medium", "low"]
ANNUITY_TYPES = ["fixed", "variable", "immediate_income", "deferred_income", "fixed_indexed", "index_linked"]
INDEXED_RETURN_BASIS = ["client_stated_crediting_rate", "contract_guaranteed_floor", "not_modelled", "synthetic_index_model"]
ANNUITANTS = ["primary", "spouse", "other"]
PAYOUT_OPTIONS = ["life_only", "life_with_period_certain", "joint_and_survivor", "period_certain", "other"]
COLA_KINDS = ["none", "fixed_rate", "cpi_linked"]
RELATIONSHIPS = ["spouse", "child", "other_individual", "estate", "charity", "trust", "none_designated"]
CHARACTER_SOURCES = ["per_payment_data", "annual_fund_percentages", "assumption", "unknown"]
EXPENSE_SOURCES = ["sec_fund_metadata", "issuer_page", "cost_dataset", "team_assumption", "client_input", "unknown"]

# ----------------------------------------------------------------------------- helpers
MONEY = {"$ref": "#/$defs/money"}
MONEY_N = {"$ref": "#/$defs/money_or_null"}
SHARE = {"$ref": "#/$defs/share"}
SHARE_N = {"$ref": "#/$defs/share_or_null"}
DATE = {"$ref": "#/$defs/date"}
DATE_N = {"$ref": "#/$defs/date_or_null"}
BOOL_N = {"type": ["boolean", "null"]}
STATE_N = {"type": ["string", "null"], "pattern": "^[A-Z]{2}$"}
STR_N = {"type": ["string", "null"], "maxLength": 80}
INT_N = {"type": ["integer", "null"], "minimum": 0}


def enum(values, nullable=False):
    return {"enum": list(values) + ([None] if nullable else [])}


def obj(props, required=None, desc=None):
    d = {"type": "object", "additionalProperties": False, "required": list(required if required is not None else props.keys()), "properties": props}
    if desc:
        d["description"] = desc
    return d


def nullable_obj(props, desc=None):
    d = obj(props, desc=desc)
    d["type"] = ["object", "null"]
    return d


# ----------------------------------------------------------------------------- reusable definitions
DEFS = {
    "money": {"type": "number", "minimum": 0},
    "money_or_null": {"type": ["number", "null"], "minimum": 0},
    "share": {"type": "number", "minimum": 0, "maximum": 1},
    "share_or_null": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
    "date": {"type": "string", "format": "date"},
    "date_or_null": {"type": ["string", "null"], "format": "date"},
    "state_code": {"type": "string", "pattern": "^[A-Z]{2}$"},
    "pointer": {"type": "string", "pattern": "^/"},
}

EXIT_TERMS = obj({
    "kind": enum(EXIT_KINDS),
    "applies_to": enum(["sale", "withdrawal", "both"], nullable=True),
    "anchor_date": DATE_N,
    "end_date": DATE_N,
    "schedule": {"type": "array", "items": obj({"from_year": {"type": "integer", "minimum": 1}, "rate": SHARE}),
                 "description": "Charge by year counted from anchor_date (year 1 = first year after the anchor date). Empty when kind is none."},
    "free_withdrawal_pct": SHARE_N,
    "market_value_adjustment": BOOL_N,
}, desc="Redemption fee, deferred sales charge, surrender charge or early-withdrawal penalty. Dates anchor the schedule; nothing here is a PS example value.")

EXIT_TERMS["allOf"] = [{"if": {"properties": {"kind": {"const": "none"}}, "required": ["kind"]}, "then": {"properties": {"schedule": {"maxItems": 0}}}}]

LOT = obj({
    "lot_id": {"type": "string", "maxLength": 40},
    "acquisition_date": DATE_N,
    "units": {"type": ["number", "null"], "minimum": 0},
    "market_value": MONEY,
    "basis_total": MONEY_N,
    "basis_status": enum(BASIS_STATUS),
    "how_acquired": enum(HOW_ACQUIRED, nullable=True),
    "donor_basis": MONEY_N,
    "gift_date_value": MONEY_N,
    "date_of_death_value": MONEY_N,
}, desc="One tax lot. Taxable accounts: one or more lots with basis. Every other account type: exactly one lot with basis_status not_applicable (basis there is an account fact).")

PERFORMANCE = obj({
    "kind": enum(PERFORMANCE_KINDS),
    "series_ref": STR_N,
    "first_date": DATE_N,
    "proxy_label": STR_N,
    "proxy_reason": {"type": ["string", "null"], "maxLength": 400},
    "distribution_data_tier": {"enum": [1, 2, 3, 4, None]},
    "data_tier_label": enum(["A", "B", "C"], nullable=True),
}, desc="Where this holding's back-test return comes from: a price series in asset_data (series_ref, first_date), a labelled proxy (proxy_label names it; proxy_reason says why it was chosen), or a crediting or deposit rate. Every holding has one: assets with no data are not in the CI (exception, user-approved 15 Nov: an indexed annuity, a labelled proxy whose reason says 'return not modelled from data'). distribution_data_tier is the asset-data tier 1-4; data_tier_label is the asset-class PDF's Tier A (real), B (proxy), C (assumption).")

INCOME = obj({
    "trailing_yield": SHARE_N,
    "ordinary_interest": SHARE_N,
    "ordinary_dividend": SHARE_N,
    "qualified_dividend": SHARE_N,
    "tax_exempt_interest": SHARE_N,
    "tax_exempt_issuer_state": STATE_N,
    "treasury_interest": SHARE_N,
    "reit_dividend": SHARE_N,
    "capital_gain_distribution": SHARE_N,
    "return_of_capital": SHARE_N,
    "character_source": enum(CHARACTER_SOURCES),
}, desc="Share of each distribution by tax character (shares of the distribution, summing to at most 1). The catalog is the normal source; per-holding values are overrides. null = unknown.")

COSTS = obj({
    "expense_ratio_gross": SHARE_N,
    "expense_ratio_net": SHARE_N,
    "fee_12b1": SHARE_N,
    "front_load": SHARE_N,
    "cost_to_sell_per_trade": MONEY_N,
    "cost_to_sell_pct": SHARE_N,
    "expense_source": enum(EXPENSE_SOURCES),
}, desc="Ongoing and selling costs of the product. The 12b-1 fee is informational (it is inside the expense ratio). front_load matters only for purchases (PI). The expense ratio is for display: fund prices and distributions already contain it, so it is never deducted again (asset_data/NOTE_expense_ratio_do_not_double_count.md); spreads, commissions and account fees are in cost_data.")

LIQUIDITY = obj({
    "sellable": {"type": "boolean"},
    "days_to_sell": INT_N,
    "lockup_end_date": DATE_N,
    "redemption_frequency": enum(["daily", "monthly", "quarterly", "other"], nullable=True),
})

TAX_FLAGS = obj({
    "qsbs": obj({"flag": BOOL_N, "issue_date": DATE_N, "issuer_gross_assets_at_issue": MONEY_N}),
    "qof": obj({"flag": BOOL_N, "deferred_gain": MONEY_N, "investment_date": DATE_N}, desc="Qualified opportunity fund: the gain that was deferred by investing in the fund and the date it was invested (the 180-day reinvestment window and the basis step-ups are federal rows, topic CAP-05). null = unknown."),
    "k1_reporting": BOOL_N,
    "collectible": BOOL_N,
    "foreign_tax_paid": MONEY_N,
    "purchased_within_30_days": BOOL_N,
}, desc="null = unknown. Fund-level facts (K-1 versus 1099, collectible treatment of a gold trust) come from the catalog with a source; they are not assigned here from memory.")

HOLDING = obj({
    "holding_id": {"type": "string", "maxLength": 40},
    "holding_name": {"type": "string", "maxLength": 80},
    "product_type": enum(PRODUCT_TYPES),
    "exposure_class": enum(EXPOSURE_CLASSES),
    "data_domain": enum(DATA_DOMAINS),
    "product_ref": obj({"ticker": {"type": ["string", "null"], "maxLength": 12}, "cusip": {"type": ["string", "null"], "maxLength": 12}, "catalog_id": STR_N}),
    "market_value": MONEY,
    "units": {"type": ["number", "null"], "minimum": 0},
    "performance_source": PERFORMANCE,
    "costs": COSTS,
    "exit_terms": EXIT_TERMS,
    "income": INCOME,
    "liquidity": LIQUIDITY,
    "tax_flags": TAX_FLAGS,
    "lots": {"type": "array", "minItems": 1, "items": LOT},
}, desc="One product inside one account. Cost, exit and income terms live here; tax treatment comes from the account; basis and dates live on the lots.")

ACCOUNT_FACTS = obj({
    "retirement": nullable_obj({
        "after_tax_basis": MONEY_N, "prior_year_end_balance": MONEY_N, "separation_date": DATE_N, "simple_first_participation_date": DATE_N,
        "employer_stock": nullable_obj({"cost_basis": MONEY_N, "value": MONEY_N}),
        "amounts_rolled_into_457b": MONEY_N, "qlac_purchased": MONEY_N, "distributions_taken_this_year": MONEY_N, "rmd_taken_this_year": MONEY_N,
    }, desc="Traditional IRA, rollover IRA, SEP, SIMPLE, 401(k), 403(b), 457(b)."),
    "roth": nullable_obj({
        "first_contribution_year": {"type": ["integer", "null"], "minimum": 1998},
        "conversions": {"type": "array", "items": obj({"year": {"type": "integer", "minimum": 1998}, "amount": MONEY})},
        "distributions_this_year": obj({"amount": MONEY_N, "taxable_part": MONEY_N}),
    }, desc="Roth IRA and Roth 401(k)."),
    "annuity": nullable_obj({
        "annuity_type": enum(ANNUITY_TYPES), "qualified": {"type": "boolean"}, "investment_in_contract": MONEY_N, "issue_date": DATE_N,
        "annuitised": BOOL_N, "income_start_date": DATE_N, "exclusion_ratio_expected_return": {"type": ["number", "null"], "minimum": 0},
        "guaranteed_payout_rate": SHARE_N, "income_rider_value": MONEY_N, "bonus_recapture": BOOL_N, "guarantee_period_years": INT_N,
        "crediting_rate": SHARE_N, "guaranteed_minimum_crediting_rate": SHARE_N, "premium_bonus_rate": SHARE_N,
        "annuitant": enum(ANNUITANTS, nullable=True), "income_start_age": {"type": ["number", "null"], "minimum": 0, "maximum": 120},
        "annual_income_amount": MONEY_N, "payout_option": enum(PAYOUT_OPTIONS, nullable=True), "period_certain_years": INT_N, "survivor_percent": SHARE_N,
        "income_cola": obj({"kind": enum(COLA_KINDS, nullable=True), "fixed_rate": SHARE_N}),
        "rider_rollup_rate": SHARE_N, "rider_rollup_end_age": {"type": ["number", "null"], "minimum": 0, "maximum": 120},
        "payout_rate_by_age": {"type": "array", "items": obj({"from_age": {"type": "number", "minimum": 0, "maximum": 120}, "rate": SHARE})},
        "indexed_terms": nullable_obj({
            "index_name": STR_N, "crediting_term_years": INT_N, "cap": SHARE_N, "participation_rate": {"type": ["number", "null"], "minimum": 0, "maximum": 10},
            "spread": SHARE_N, "buffer": SHARE_N, "floor": {"type": ["number", "null"], "minimum": -1, "maximum": 1},
            "return_basis": enum(INDEXED_RETURN_BASIS), "return_modelled_from_data": {"type": "boolean"},
        }, desc="Only for annuity_type fixed_indexed or index_linked (null otherwise). The client supplies the terms (no data exists for them). return_basis says what stands in for the return: client_stated_crediting_rate (the annuity block's crediting_rate) or contract_guaranteed_floor (guaranteed_minimum_crediting_rate), both labelled assumptions, or not_modelled. return_modelled_from_data is always false: every output that uses this holding must say 'return not modelled from data'. No index model is built. D1 amendment (30 Nov 2026, additive): return_basis synthetic_index_model = the synthetic index-crediting model (annuity_synth.indexed, labelled synthetic); only then may return_modelled_from_data be true."),
        "annual_charges": obj({"mortality_and_expense": SHARE_N, "administrative": SHARE_N, "rider": SHARE_N, "subaccount": SHARE_N}),
        "owner_annuitant_beneficiary_differ": BOOL_N, "spousal_continuation": BOOL_N, "state_of_issue": STATE_N,
        "earlier_1035_exchange_date": DATE_N, "partial_1035_dates": {"type": "array", "items": DATE}, "death_benefit": MONEY_N,
        "interim_surrender_value": MONEY_N, "interim_value_date": DATE_N,                                  # 0.1.2: the insurer's quoted cash surrender value and its date (optional)
    }, desc="Surrender schedule, free-withdrawal share and market-value adjustment are in the holding's exit_terms, not here. Income it pays: annual_income_amount (per year, in the contract's own dollars) from income_start_age (the age of the annuitant; annuitant says whose age, and may differ from the account owner) or income_start_date; payout_option, period_certain_years and survivor_percent say how long and to whom it is paid; income_cola says whether it grows. A rider's terms: income_rider_value (benefit base), rider_rollup_rate and rider_rollup_end_age, payout_rate_by_age (the contract's table of payout rates by the age at which income starts); guaranteed_payout_rate is the rate that applies at the income start. The engine reads the income of an annuity held in the CI from this block; an annuity outside the portfolio under review is a persona income stream (retirement.other_income, type annuity), and the same contract is never in both."),
    "bank": nullable_obj({"rate": SHARE_N, "maturity_date": DATE_N, "early_withdrawal_penalty_months": {"type": ["number", "null"], "minimum": 0}, "fdic_insured": BOOL_N},
                         desc="Bank deposit accounts and CDs."),
    "hsa": nullable_obj({"distributions_this_year": obj({"qualified_medical": MONEY_N, "other": MONEY_N})}),
    "education_or_custodial": nullable_obj({"beneficiary_relationship": enum(RELATIONSHIPS, nullable=True), "open_date": DATE_N, "contributions_total": MONEY_N, "custodial": BOOL_N},
                                           desc="529, ABLE, UTMA/UGMA."),
    "inherited_ira": nullable_obj({"owner_death_date": DATE_N, "beneficiary_relationship": enum(RELATIONSHIPS, nullable=True), "owner_reached_required_beginning_date": BOOL_N}),
    "equity_compensation": nullable_obj({
        "grant_type": enum(["rsu", "nso", "iso", "espp"], nullable=True), "grant_date": DATE_N, "vest_date": DATE_N, "exercise_date": DATE_N,
        "strike_price": MONEY_N, "shares": {"type": ["number", "null"], "minimum": 0}, "fair_market_value": MONEY_N,
    }),
}, desc="Type-specific facts. A block is an object for the account types that need it (see allOf below) and null otherwise.")

for _k in ("interim_surrender_value", "interim_value_date"):                                    # 0.1.2: OPTIONAL (a 0.1.1 record has neither)
    ACCOUNT_FACTS["properties"]["annuity"]["required"].remove(_k)

ACCOUNT = obj({
    "account_id": {"type": "string", "maxLength": 40},
    "account_type": enum(ACCOUNT_TYPES),
    "tax_bucket": enum(TAX_BUCKETS),
    "owner": enum(OWNERS),
    "registration": enum(REGISTRATIONS),
    "scope": enum(SCOPES),
    "custodian_other_firm": BOOL_N,
    "transferable_in_kind": BOOL_N,
    "advisory_fee": obj({"rate": SHARE_N, "paid_from_account_id": STR_N}, desc="Advisory or wrap fee already being paid on this account (rate), and which account pays it. This is the client's existing fee; the proposed side's fee is a backend assumption (cost_data) and is never written here."),
    "plan_fee": obj({"annual_amount": MONEY_N, "rate": SHARE_N}, desc="The workplace plan's own yearly fee on this account (record-keeping, administration, per-participant charges), as a money amount a year or as a rate of the balance; null means unknown and is never read as zero. It is not the funds' expense ratios and not the advisory fee. Only for employer-plan account types (401(k), 403(b), 457(b)); the cost data holds no public figure for it, so it comes from the client's plan statement."),
    "value": MONEY,
    "account_facts": ACCOUNT_FACTS,
    "holdings": {"type": "array", "minItems": 1, "items": HOLDING},
}, desc="One account. The wrapper (account type) decides the tax rules applied to the return of what it holds.")

# required fact block per account type (the other blocks are null; checked by the validator)
BLOCK_FOR = {
    "retirement": ["traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "plan_401k_traditional", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"],
    "roth": ["roth_ira", "plan_401k_roth"],
    "annuity": ["annuity_qualified", "annuity_nonqualified"],
    "hsa": ["hsa"],
    "bank": ["bank_deposit"],
    "education_or_custodial": ["education_529", "able", "utma_ugma"],
    "inherited_ira": ["inherited_ira", "inherited_roth_ira"],
    "equity_compensation": ["equity_compensation"],
}
ACCOUNT["allOf"] = [
    {"if": {"properties": {"account_type": {"enum": types}}, "required": ["account_type"]},
     "then": {"properties": {"account_facts": {"properties": {block: {"type": "object"}}}}}}
    for block, types in BLOCK_FOR.items()
]
# taxable accounts need a basis status that is not "not_applicable"; the rest must say not_applicable (also in the validator)

DERIVED_KEYS = [
    "after_tax_liquidation_value", "embedded_gain_short_term", "embedded_gain_long_term", "exit_charges_total", "max_position_share",
    "blended_expense_ratio", "effective_fee_drag", "equity_share", "income_yield", "guaranteed_income_at_start_age",
    "annualised_volatility", "worst_backtest_fall",
]
DERIVED = obj({**{k: {"type": ["number", "null"]} for k in DERIVED_KEYS},
               "tax_bucket_shares": nullable_obj({b: SHARE_N for b in TAX_BUCKETS})},
              desc="Computed by the engine, null until then. Metrics never live in the CI proper.")

ROOT = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Current investment (CI) portfolio, schema " + VERSION,
    "type": "object",
    "additionalProperties": False,
    "required": ["schema_version", "ci_id", "persona_id", "persona_schema_version", "variant_id", "origin", "generation", "valuation_date", "tax_year",
                 "dollar_basis", "total_value", "wealth_reconciliation", "value_by_scope", "aggregates", "accounts", "derived", "provenance", "unknown_fields"],
    "properties": {
        "schema_version": {"enum": ["0.1.0", "0.1.1", VERSION]},
        "ci_id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,40}$"},
        "persona_id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,40}$"},
        "persona_schema_version": {"type": "string", "pattern": "^[0-9]+\\.[0-9]+\\.[0-9]+$"},
        "variant_id": {"type": "string", "maxLength": 40},
        "origin": enum(ORIGIN),
        "generation": obj({
            "tier": enum(TIER),
            "seed": {"type": ["integer", "null"]},
            "generator_version": STR_N,
            "plausibility_score": {"type": ["number", "null"]},
            "plausibility_percentile": {"type": ["number", "null"], "minimum": 0, "maximum": 100},
            "coverage_cell": STR_N,
        }),
        "valuation_date": DATE,
        "tax_year": {"type": "integer", "minimum": 2016},
        "dollar_basis": {"type": "string", "pattern": "^[0-9]{4}_usd$", "description": "Same dollars as the persona record (2026_usd)."},
        "total_value": {**MONEY, "description": "Sum of all accounts (held-away and restricted value counts). total_value + wealth_reconciliation.excluded_value must equal the persona's wealth.investable_wealth within wealth_reconciliation.tolerance (0 unless a decision loosens it)."},
        "wealth_reconciliation": obj({
            "persona_investable_wealth": MONEY,
            "excluded_value": {**MONEY, "description": "Part of the persona's investable wealth that is not in this CI because we hold no data for it (whole-life cash value, trusts, savings bonds, other financial assets, pension lump sums, an indexed annuity whose terms the client does not supply). Not an account, not modelled."},
            "difference": {"type": "number", "description": "total_value + excluded_value - persona_investable_wealth."},
            "tolerance": MONEY,
            "pass": {"type": "boolean"},
        }),
        "value_by_scope": obj({"in_scope": MONEY, "held_away": MONEY, "restricted": MONEY}),
        "aggregates": obj({
            "prior_year_end_traditional_balance": obj({"primary": MONEY_N, "spouse": MONEY_N},
                                                      desc="All traditional, SEP and SIMPLE IRA balances of each person at the prior year end (pro-rata rule). Computed, not typed."),
        }),
        "accounts": {"type": "array", "minItems": 1, "items": ACCOUNT},
        "derived": DERIVED,
        "provenance": {"type": "array", "items": obj({
            "field": {"$ref": "#/$defs/pointer"}, "source_type": enum(SOURCE_TYPES), "confidence": enum(CONFIDENCE),
            "source": {"type": "string", "maxLength": 300}, "note": {"type": "string", "maxLength": 600}})},
        "unknown_fields": {"type": "array", "uniqueItems": True, "items": {"$ref": "#/$defs/pointer"},
                           "description": "JSON pointers of fields whose value is unknown (null or a flagged default). Unknown is never zero."},
    },
    "$defs": DEFS,
}


def schema_text():
    return json.dumps(ROOT, indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    text = schema_text()
    with open(os.path.join(HERE, "ci.schema.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    md = os.path.join(HERE, "CI_SCHEMA.md")
    if os.path.exists(md):
        s = open(md, encoding="utf-8", newline="").read().replace("\r\n", "\n")
        a, b = "<!-- SCHEMA:BEGIN -->", "<!-- SCHEMA:END -->"
        i, j = s.index(a) + len(a), s.index(b)
        s = s[:i] + "\n```json\n" + text + "```\n" + s[j:]
        open(md, "w", encoding="utf-8", newline="\n").write(s)
        print("schema written to ci.schema.json and CI_SCHEMA.md")
    else:
        print("ci.schema.json written (CI_SCHEMA.md not present yet)")
