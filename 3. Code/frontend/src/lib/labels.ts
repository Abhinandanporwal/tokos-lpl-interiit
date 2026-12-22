/* ---------------------------------------------------------------------------
   Display labels.

   The schema's enum values are machine identifiers -- `plan_401k_traditional`,
   `us_large_cap`, `IL`. They are what we send and what we store; they are not
   what a human should read. This file is the only place the two are mapped.

   Rule: never hand-write a label into JSX. Always `lab(group, value)`, so the
   machine value stays the single source of truth and the wording can change
   without touching the data.
--------------------------------------------------------------------------- */

const STATE: Record<string, string> = {
  AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California",
  CO: "Colorado", CT: "Connecticut", DE: "Delaware", DC: "District of Columbia",
  FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois",
  IN: "Indiana", IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana",
  ME: "Maine", MD: "Maryland", MA: "Massachusetts", MI: "Michigan",
  MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana",
  NE: "Nebraska", NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey",
  NM: "New Mexico", NY: "New York", NC: "North Carolina", ND: "North Dakota",
  OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania",
  RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee",
  TX: "Texas", UT: "Utah", VT: "Vermont", VA: "Virginia", WA: "Washington",
  WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming",
};

const GROUPS: Record<string, Record<string, string>> = {
  state: STATE,
  retirement_state: STATE,

  filing_status: {
    single: "Single",
    married_joint: "Married filing jointly",
    married_separate: "Married filing separately",
    head_of_household: "Head of household",
    qualifying_surviving_spouse: "Qualifying surviving spouse",
  },

  employment_status: {
    employee: "Employee",
    self_employed: "Self-employed",
    business_owner: "Business owner",
    part_time: "Part-time",
    retired: "Retired",
    unemployed: "Unemployed",
    student: "Student",
  },

  account_type: {
    taxable_brokerage: "Taxable brokerage",
    traditional_ira: "Traditional IRA",
    roth_ira: "Roth IRA",
    rollover_ira: "Rollover IRA",
    sep_ira: "SEP IRA",
    simple_ira: "SIMPLE IRA",
    plan_401k_traditional: "401(k), traditional",
    plan_401k_roth: "401(k), Roth",
    plan_403b: "403(b)",
    plan_457b_governmental: "457(b), governmental",
    plan_457b_nongovernmental: "457(b), non-governmental",
    annuity_qualified: "Annuity, qualified",
    annuity_nonqualified: "Annuity, non-qualified",
    hsa: "Health savings account",
    education_529: "529 education",
    able: "ABLE account",
    utma_ugma: "UTMA / UGMA",
    inherited_ira: "Inherited IRA",
    inherited_roth_ira: "Inherited Roth IRA",
    bank_deposit: "Bank deposit",
    equity_compensation: "Equity compensation",
  },

  product_type: {
    stock: "Stock",
    etf: "ETF",
    mutual_fund: "Mutual fund",
    money_market_fund: "Money market fund",
    individual_treasury: "Treasury",
    bank_deposit: "Bank deposit",
    cd: "Certificate of deposit",
    crypto_spot: "Crypto",
    gold_spot: "Gold",
    fixed_annuity: "Fixed annuity",
    variable_annuity: "Variable annuity",
    income_annuity: "Income annuity",
    indexed_annuity: "Indexed annuity",
  },

  exposure_class: {
    individual_stock: "Individual stock",
    us_large_cap: "US large cap",
    us_growth_nasdaq: "US growth / Nasdaq",
    us_total_mid_small: "US mid & small cap",
    international_equity: "International equity",
    bonds_nominal: "Nominal bonds",
    tips: "TIPS",
    cash_and_t_bills: "Cash & T-bills",
    balanced_target_date: "Balanced / target date",
    real_estate_listed: "Listed real estate",
    gold_and_commodities: "Gold & commodities",
    crypto: "Crypto",
    annuity: "Annuity",
    bank_deposit_cd: "Bank deposit / CD",
  },

  data_domain: {
    equities_and_indices: "Equities & indices",
    etfs_and_mutual_funds: "ETFs & mutual funds",
    bonds_nominal_treasuries: "Bonds & Treasuries",
    tips: "TIPS",
    cash_and_t_bills: "Cash & T-bills",
    gold_and_commodities: "Gold & commodities",
    bitcoin_ethereum: "Bitcoin & Ethereum",
    real_estate_listed: "Listed real estate",
    annuities: "Annuities",
  },

  tax_bucket: {
    taxable: "Taxable",
    tax_deferred: "Tax-deferred",
    tax_free: "Tax-free",
    after_tax_deferred_growth: "After-tax, deferred growth",
  },

  owner: { primary: "Primary", spouse: "Spouse", joint: "Joint", trust: "Trust" },

  registration: {
    individual: "Individual",
    joint: "Joint",
    community_property: "Community property",
    trust: "Trust",
  },

  scope: { in_scope: "In scope", held_away: "Held away", restricted: "Restricted" },

  basis_status: { known: "Known", unknown: "Unknown", not_applicable: "Not applicable" },

  how_acquired: {
    purchase: "Purchase",
    gift: "Gift",
    inheritance: "Inheritance",
    reinvested_dividends: "Reinvested dividends",
    employer_plan: "Employer plan",
    exchange_1035: "1035 exchange",
    rollover: "Rollover",
    other: "Other",
  },

  exit_kind: {
    none: "None",
    redemption_fee: "Redemption fee",
    deferred_sales_charge: "Deferred sales charge",
    surrender_charge: "Surrender charge",
    early_withdrawal_penalty: "Early-withdrawal penalty",
  },

  applies_to: { sale: "Sale", withdrawal: "Withdrawal", both: "Sale & withdrawal" },

  perf_kind: {
    price_series: "Price series",
    labelled_proxy: "Labelled proxy",
    crediting_rate: "Crediting rate",
    deposit_rate: "Deposit rate",
  },

  character_source: {
    per_payment_data: "Per-payment data",
    annual_fund_percentages: "Annual fund percentages",
    assumption: "Assumption",
    unknown: "Unknown",
  },

  redemption_frequency: {
    daily: "Daily", monthly: "Monthly", quarterly: "Quarterly", other: "Other",
  },

  relationship: { child: "Child", parent: "Parent", other: "Other" },

  business_entity_type: {
    sole_proprietor: "Sole proprietor",
    partnership: "Partnership",
    s_corp: "S corporation",
    c_corp: "C corporation",
    other: "Other",
  },

  income_basis: { pre_tax: "Before tax", after_tax: "After tax" },

  /* The two ways a client can describe what retirement costs them. Worded as
     the client would say it, not as the schema spells it: nobody outside this
     building says "withdrawal rate" or "income need annual amount". */
  spending_mode: {
    amount: "An amount a year",
    rate: "A share of the portfolio",
  },

  risk_direction: { less: "Less", same: "Same", more: "More" },

  equity_comp_type: { rsu: "RSU", iso: "ISO", nso: "NSO", espp: "ESPP" },

  tax_flags: {
    qsbs: "QSBS",
    qof: "Opportunity fund",
    k1_reporting: "K-1 reporting",
    collectible: "Collectible",
    foreign_tax_paid: "Foreign tax paid",
    purchased_within_30_days: "Bought within 30 days",
  },

  action_type: {
    keep: "Keep as is",
    sell_all: "Sell all",
    sell_part: "Sell part",
    exchange_1035: "1035 exchange",
    convert_to_roth: "Convert to Roth",
    roll_over: "Roll over",
    replace: "Replace",
    add_new: "Add new",
  },

  funding: {
    outside_cash: "Outside cash",
    sale_of_taxable_holdings: "Sale of taxable holdings",
    withheld: "Withheld from proceeds",
  },

  timing: {
    immediate: "Immediate",
    phased: "Phased",
    next_tax_year: "Next tax year",
  },

  bool: { true: "Yes", false: "No" },
};

/** `us_large_cap` → `Us large cap`. Last resort for an unmapped value. */
function humanize(v: string): string {
  const s = v.replace(/_/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Display label for a machine value. Falls back rather than rendering blank. */
export function lab(group: string, value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  return GROUPS[group]?.[value] ?? humanize(value);
}

/** All values in a group, for building a select. */
export function values(group: string): string[] {
  return Object.keys(GROUPS[group] ?? {});
}

/** Label plus the raw value, for places where both matter (e.g. states). */
export function labWithCode(group: string, value: string): string {
  const l = lab(group, value);
  return l === value ? l : `${l} (${value})`;
}


/* ---------------------------------------------------------------------------
   WEB-31. Engine and schema codes, in words.

   `standard_errors`, `conservation_gap_usd`, `assumed:transferable_in_kind`,
   `Route B`, `_pi_schema()` and `validators/rules.py` were all printed to
   advisors as-is. A code is precise and unreadable; the sentence is what the
   person deciding needs. The raw code stays behind the schema-paths toggle.
--------------------------------------------------------------------------- */

const PLAIN: Record<string, string> = {
  standard_errors: "how far the simulated outcomes spread",
  conservation_gap_usd: "money unaccounted for after the move",
  conservation_ok: "every dollar is accounted for",
  max_weight_error: "largest gap from the target mix",
  max_weight_deviation_usd: "largest gap from the target mix, in dollars",
  pi_reached: "the proposed mix was actually reached",
  min_holding_usd: "smallest position left after the move",
  no_negative_holdings: "no position went below zero",
  no_loss_sale_with_rebuy: "no loss was sold and bought straight back",
  tax_withheld_excess_usd: "tax withheld beyond what is owed",
  tax_funded_by_the_portfolio: "the tax was paid from the portfolio",
  outside_cash_within_tax_paid: "outside cash covered no more than the tax",
  "assumed:transferable_in_kind": "assumed the account can move without selling",
  "cost.not_priced": "the engine could not price this",
  "cost.untrusted": "the engine priced this but does not vouch for it",
  "candidate.not_priced": "this candidate was never priced",
  "metric.not_scored": "not scored",
  "decision.not_scored": "the decision engine did not score this",
  "projection.refused": "the retirement engine refused this portfolio",
  "projection.never_depletes": "the money never ran out in any simulated life",
  "backtest.refused": "the back-test refused this candidate",
  "retirement.refused": "the retirement check refused this candidate",
  "gate.failed": "failed a suitability rule",
  "scoring.keep_beats_all": "keeping beat every proposal",
  "scoring.forced_move": "a move was required: keeping breaks the client's own limit",
  "plan.no_trades_today": "nothing to trade today",
  "pricing.none_succeeded": "no proposal could be priced",
  "weights.untickered_excluded": "holdings without a ticker were left out of the pricing",
  "run.server_restarted": "the server restarted while this was running",
};

/** A code in plain words, or the code itself when we have no sentence yet. */
export function plain(code: string | null | undefined): string {
  if (!code) return "";
  return PLAIN[code] ?? code.replace(/[_.]/g, " ");
}
