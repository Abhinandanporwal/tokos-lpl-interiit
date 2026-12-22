import { z } from "zod";

/* ---------------------------------------------------------------------------
   Current-investment input schema.

   Mirrors ci.schema.json 0.1.0 (accounts[] → holdings[] → lots[]). Enum values
   are copied from that file verbatim -- do not invent or abbreviate them. Three
   were wrong in the first draft of the UI (`traditional_401k`,
   `non_qualified_annuity`, `annuity_contract`), which is exactly the class of
   bug this file exists to stop.

   Money here is a NUMBER, because that is what ci.schema.json says:
   `money = { type: "number", minimum: 0 }`. Note this differs from the tax
   engine's boundary, which refuses floats and wants Decimal -- the conversion
   happens Python-side, where the loaders already parse with
   `parse_float=Decimal`. Do not "fix" one to match the other; they are two
   different contracts.
--------------------------------------------------------------------------- */

const money = z.number().min(0);
const moneyOrNull = z.number().min(0).nullable();
const dateOrNull = z
  .string()
  .regex(/^\d{4}-\d{2}-\d{2}$/, "must be YYYY-MM-DD")
  .nullable();

/* ── enums (verbatim from ci.schema.json) ─────────────────────────────── */

export const ACCOUNT_TYPE = [
  "taxable_brokerage", "traditional_ira", "roth_ira", "rollover_ira", "sep_ira",
  "simple_ira", "plan_401k_traditional", "plan_401k_roth", "plan_403b",
  "plan_457b_governmental", "plan_457b_nongovernmental", "annuity_qualified",
  "annuity_nonqualified", "hsa", "education_529", "able", "utma_ugma",
  "inherited_ira", "inherited_roth_ira", "bank_deposit", "equity_compensation",
] as const;

export const PRODUCT_TYPE = [
  "stock", "etf", "mutual_fund", "money_market_fund", "individual_treasury",
  "bank_deposit", "cd", "crypto_spot", "gold_spot", "fixed_annuity",
  "variable_annuity", "income_annuity", "indexed_annuity",
] as const;

export const EXPOSURE_CLASS = [
  "individual_stock", "us_large_cap", "us_growth_nasdaq", "us_total_mid_small",
  "international_equity", "bonds_nominal", "tips", "cash_and_t_bills",
  "balanced_target_date", "real_estate_listed", "gold_and_commodities",
  "crypto", "annuity", "bank_deposit_cd",
] as const;

export const DATA_DOMAIN = [
  "equities_and_indices", "etfs_and_mutual_funds", "bonds_nominal_treasuries",
  "tips", "cash_and_t_bills", "gold_and_commodities", "bitcoin_ethereum",
  "real_estate_listed", "annuities",
] as const;

export const TAX_BUCKET = ["taxable", "tax_deferred", "tax_free", "after_tax_deferred_growth"] as const;
export const OWNER = ["primary", "spouse", "joint", "trust"] as const;
export const REGISTRATION = ["individual", "joint", "community_property", "trust"] as const;
export const SCOPE = ["in_scope", "held_away", "restricted"] as const;
export const BASIS_STATUS = ["known", "unknown", "not_applicable"] as const;
export const HOW_ACQUIRED = [
  "purchase", "gift", "inheritance", "reinvested_dividends", "employer_plan",
  "exchange_1035", "rollover", "other",
] as const;
export const EXIT_KIND = [
  "none", "redemption_fee", "deferred_sales_charge", "surrender_charge",
  "early_withdrawal_penalty",
] as const;
export const PERF_KIND = ["price_series", "labelled_proxy", "crediting_rate", "deposit_rate"] as const;
export const CHARACTER_SOURCE = ["per_payment_data", "annual_fund_percentages", "assumption", "unknown"] as const;

/* ── lot ──────────────────────────────────────────────────────────────── */

export const Lot = z
  .object({
    lot_id: z.string().max(40),
    acquisition_date: dateOrNull,
    units: z.number().min(0).nullable(),
    market_value: money,
    basis_total: moneyOrNull,
    basis_status: z.enum(BASIS_STATUS),
    how_acquired: z.enum(HOW_ACQUIRED).nullable(),
    donor_basis: moneyOrNull,
    gift_date_value: moneyOrNull,
    date_of_death_value: moneyOrNull,
  })
  .superRefine((lot, ctx) => {
    // The engine's rule, enforced at the edge: a basis is either supplied or
    // explicitly declared unknown. It is never silently zero.
    if (lot.basis_status === "known" && lot.basis_total === null) {
      ctx.addIssue({
        code: "custom",
        path: ["basis_total"],
        message: "basis_status is 'known' but no basis was given",
      });
    }
    if (lot.basis_status !== "known" && lot.basis_total !== null) {
      ctx.addIssue({
        code: "custom",
        path: ["basis_status"],
        message: "a basis was given, so basis_status should be 'known'",
      });
    }
    // Gifts and inheritances carry their own basis rules.
    if (lot.how_acquired === "gift" && lot.donor_basis === null) {
      ctx.addIssue({
        code: "custom",
        path: ["donor_basis"],
        message: "a gifted lot needs donor_basis",
      });
    }
    if (lot.how_acquired === "inheritance" && lot.date_of_death_value === null) {
      ctx.addIssue({
        code: "custom",
        path: ["date_of_death_value"],
        message: "an inherited lot needs date_of_death_value (stepped-up basis)",
      });
    }
  });

/* ── holding ──────────────────────────────────────────────────────────── */

export const Holding = z.object({
  holding_id: z.string().max(40),
  holding_name: z.string(),
  product_type: z.enum(PRODUCT_TYPE),
  exposure_class: z.enum(EXPOSURE_CLASS),
  data_domain: z.enum(DATA_DOMAIN),
  product_ref: z.object({
    ticker: z.string().nullable(),
    cusip: z.string().nullable(),
    catalog_id: z.string().nullable(),
  }),
  market_value: money,
  units: z.number().min(0).nullable(),
  performance_source: z.object({
    kind: z.enum(PERF_KIND),
    series_ref: z.string().nullable(),
    first_date: dateOrNull,
    proxy_label: z.string().nullable(),
    proxy_reason: z.string().nullable(),
  }),
  costs: z.object({
    expense_ratio_gross: z.number().nullable(),
    expense_ratio_net: z.number().nullable(),
    fee_12b1: z.number().nullable(),
    front_load: z.number().nullable(),
    cost_to_sell_per_trade: moneyOrNull,
    cost_to_sell_pct: z.number().nullable(),
    expense_source: z.string(),
  }),
  exit_terms: z.object({
    kind: z.enum(EXIT_KIND),
    applies_to: z.enum(["sale", "withdrawal", "both"]).nullable(),
    anchor_date: dateOrNull,
    end_date: dateOrNull,
    schedule: z.array(z.object({ from_year: z.number().int(), rate: z.number() })),
    free_withdrawal_pct: z.number().nullable(),
    market_value_adjustment: z.boolean().nullable(),
  }),
  income: z.object({
    character_source: z.enum(CHARACTER_SOURCE),
  }).passthrough(),
  liquidity: z.object({
    sellable: z.boolean(),
    days_to_sell: z.number().int().nullable(),
    lockup_end_date: dateOrNull,
    redemption_frequency: z.enum(["daily", "monthly", "quarterly", "other"]).nullable(),
  }),
  // Mirrors ci.schema.json: qsbs and qof carry the facts their relief depends
  // on, not just a yes/no, and the remaining four are nullable because an
  // unknown flag is not a false one. Declaring them plain booleans made every
  // engine-shaped ci.json fail to upload.
  tax_flags: z.object({
    qsbs: z.object({
      flag: z.boolean().nullable(),
      issue_date: dateOrNull,
      issuer_gross_assets_at_issue: moneyOrNull,
    }),
    qof: z.object({
      flag: z.boolean().nullable(),
      deferred_gain: moneyOrNull,
      investment_date: dateOrNull,
    }),
    k1_reporting: z.boolean().nullable(),
    collectible: z.boolean().nullable(),
    foreign_tax_paid: z.boolean().nullable(),
    purchased_within_30_days: z.boolean().nullable(),
  }),
  lots: z.array(Lot).min(1, "every holding carries at least one lot"),
});

/* ── account ──────────────────────────────────────────────────────────── */

export const Account = z
  .object({
    account_id: z.string().max(40),
    account_type: z.enum(ACCOUNT_TYPE),
    tax_bucket: z.enum(TAX_BUCKET),
    owner: z.enum(OWNER),
    registration: z.enum(REGISTRATION),
    scope: z.enum(SCOPE),
    custodian_other_firm: z.boolean().nullable(),
    transferable_in_kind: z.boolean().nullable(),
    advisory_fee: z.object({
      rate: z.number().nullable(),
      paid_from_account_id: z.string().nullable(),
    }),
    plan_fee: z.object({
      annual_amount: moneyOrNull,
      rate: z.number().nullable(),
    }),
    value: money,
    account_facts: z.record(z.string(), z.unknown()),
    holdings: z.array(Holding),
  })
  .superRefine((a, ctx) => {
    // Only the taxable sleeve can produce a capital gain, so a known basis
    // anywhere else is a category error rather than a typo.
    if (a.tax_bucket !== "taxable") {
      a.holdings.forEach((h, hi) =>
        h.lots.forEach((l, li) => {
          if (l.basis_status === "known") {
            ctx.addIssue({
              code: "custom",
              path: ["holdings", hi, "lots", li, "basis_status"],
              message: `${a.tax_bucket} accounts have no capital gain, expected 'not_applicable'`,
            });
          }
        }),
      );
    }
  });

export const CurrentInvestment = z.object({
  schema_version: z.literal("0.1.0"),
  ci_id: z.string(),
  persona_id: z.string(),
  valuation_date: z.string(),
  tax_year: z.number().int(),
  total_value: money,
  accounts: z.array(Account).min(1),
});

export type TLot = z.infer<typeof Lot>;
export type THolding = z.infer<typeof Holding>;
export type TAccount = z.infer<typeof Account>;

/** Flatten Zod issues into `path → message` for display next to a field. */
export function issuesByPath(err: z.ZodError): Record<string, string> {
  const out: Record<string, string> = {};
  for (const i of err.issues) out[i.path.join(".")] = i.message;
  return out;
}
