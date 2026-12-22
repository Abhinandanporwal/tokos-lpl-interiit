"use client";

import { z } from "zod";
import { ACCOUNT_TYPE, PRODUCT_TYPE, BASIS_STATUS, HOW_ACQUIRED, TAX_BUCKET,
         EXPOSURE_CLASS } from "./ci-schema";
import { numInput } from "./format";
import { memClear, memGet, memSet } from "./mem";

/* ---------------------------------------------------------------------------
   Current investment, as the UI holds it.

   A flattened view of ci.schema.json 0.1.0 -- enough to render and edit, with
   the rest of the schema's 208 fields carried through untouched in `extra` so
   an uploaded file round-trips without losing anything we do not display.
--------------------------------------------------------------------------- */

export type CiLot = {
  lot_id: string;
  acquisition_date: string | null;
  how_acquired: string | null;
  units: string | null;
  market_value: string;
  basis_total: string | null;
  basis_status: "known" | "unknown" | "not_applicable";
};

export type CiHolding = {
  holding_id: string;
  holding_name: string;
  product_type: string;
  /** What the holding is exposed to. WEB-03: product_type cannot carry this --
   *  AGG and VTI are both "etf" -- so without it the normaliser sent every
   *  fund as us_large_cap and a bond fund was priced with the equity return. */
  exposure_class: string | null;
  ticker: string | null;
  market_value: string;
  lots: CiLot[];
};

export type CiAccount = {
  account_id: string;
  account_type: string;
  tax_bucket: string;
  owner: string;
  scope: string;
  value: string;
  facts: [string, string][];
  /** WEB-06. Annuity terms, for annuity_* account types only. Without a
   *  crediting rate the retirement engine refuses the whole portfolio. */
  crediting_rate: string | null;
  investment_in_contract: string | null;
  holdings: CiHolding[];
};

/* ── upload parsing ───────────────────────────────────────────────────── */

const Lot = z.object({
  lot_id: z.string().optional(),
  acquisition_date: z.string().nullable().optional(),
  how_acquired: z.string().nullable().optional(),
  units: z.union([z.number(), z.string()]).nullable().optional(),
  market_value: z.union([z.number(), z.string()]),
  basis_total: z.union([z.number(), z.string()]).nullable().optional(),
  basis_status: z.enum(BASIS_STATUS),
});

const Holding = z.object({
  holding_id: z.string().optional(),
  holding_name: z.string(),
  product_type: z.enum(PRODUCT_TYPE),
  exposure_class: z.enum(EXPOSURE_CLASS).nullable().optional(),
  product_ref: z.object({ ticker: z.string().nullable().optional() }).optional(),
  market_value: z.union([z.number(), z.string()]),
  lots: z.array(Lot).min(1),
});

const Account = z.object({
  account_id: z.string(),
  account_type: z.enum(ACCOUNT_TYPE),
  tax_bucket: z.enum(TAX_BUCKET),
  owner: z.string(),
  scope: z.string().optional(),
  value: z.union([z.number(), z.string()]),
  holdings: z.array(Holding),
});

const Ci = z.object({
  accounts: z.array(Account).min(1, "the file contains no accounts"),
});

/** Root keys ci.schema.json requires. Missing ones warn rather than block:
 *  the UI can render without them, but the engine will refuse the file. */
const ROOT_REQUIRED = [
  "schema_version", "ci_id", "persona_id", "persona_schema_version",
  "variant_id", "origin", "generation", "valuation_date", "tax_year",
  "dollar_basis", "total_value", "wealth_reconciliation", "value_by_scope",
  "aggregates", "accounts", "derived", "provenance", "unknown_fields",
];

/* Numbers out of an uploaded ci.json go into form fields, so they take the
   display ceiling: at most MAX_DP decimals, the rounded approximation past
   it. Non-numeric values are passed through untouched. */
const str = (v: unknown): string => {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") return numInput(v);
  return String(v).replace(/,/g, "");
};

/**
 * Parse an uploaded ci.json.
 * Validates the parts the UI relies on and reports the rest by JSON pointer,
 * rather than failing with a single unhelpful "invalid file".
 */
const CI_RECORD_KEY = "na.ci.record";

/** WEB-05. The uploaded CI, kept whole. The editor works on the flattened
 *  CiAccount[] because that is what a table can edit, but an untouched upload
 *  is sent exactly as it arrived -- fees, exit terms, income character,
 *  account facts and excluded_value included. */
export function saveCiRecord(raw: Record<string, unknown> | null) {
  if (raw) memSet(CI_RECORD_KEY, raw);
  else memClear(CI_RECORD_KEY);
}

/** Money the client holds outside this review, as the uploaded record states
 *  it. Read it from here rather than re-deriving it: it is NOT in `accounts`
 *  -- `value_by_scope.held_away` is a breakdown OF the accounts and counting
 *  that as excluded double-counts it -- and every caller that posts a
 *  portfolio has to send it, or the server rebuilds a record that cannot
 *  reconcile and the engine refuses the whole thing. */
export function excludedValue(): number {
  const rec = loadCiRecord() as
    { wealth_reconciliation?: { excluded_value?: number } } | null;
  return Number(rec?.wealth_reconciliation?.excluded_value ?? 0);
}

export function loadCiRecord(): Record<string, unknown> | null {
  return memGet<Record<string, unknown>>(CI_RECORD_KEY);
}

/** One lot for each holding that has none, so a target portfolio parses.
 *  Mirrors `fill_new_buy_lots` in api/app/normalise/ci.py: bought at the
 *  valuation date, so in a taxable account cost equals value and the gain is
 *  zero; outside one there is no gain to track. Returns a copy. */
function withNewBuyLots(raw: unknown): unknown {
  if (!raw || typeof raw !== "object") return raw;
  const doc = JSON.parse(JSON.stringify(raw)) as {
    valuation_date?: string;
    accounts?: {
      tax_bucket?: string;
      holdings?: { holding_id?: string; market_value?: unknown; units?: unknown; lots?: unknown[] }[];
    }[];
  };
  const when = doc.valuation_date ?? null;
  (doc.accounts ?? []).forEach((a, ai) =>
    (a.holdings ?? []).forEach((h, hi) => {
      if (Array.isArray(h.lots) && h.lots.length) return;
      const taxable = a.tax_bucket === "taxable";
      const mv = Number(h.market_value ?? 0) || 0;
      h.lots = [{
        lot_id: `${h.holding_id || `A${ai}H${hi}`}L1`,
        acquisition_date: when,
        units: h.units ?? null,
        market_value: mv,
        basis_total: taxable ? mv : null,
        basis_status: taxable ? "known" : "not_applicable",
        how_acquired: taxable ? "purchase" : null,
        donor_basis: null,
        gift_date_value: null,
        date_of_death_value: null,
      }];
    }),
  );
  return doc;
}

export function parseCiJson(
  text: string,
  /** A PROPOSED portfolio is a target: the holdings it adds are not owned
   *  yet, so they arrive with no tax lot, and every CI schema the engines
   *  ship requires `lots` with minItems 1. With this set, a lot-less holding
   *  is given one for the editable view rather than the file being refused.
   *  The uploaded record itself (`raw`) is NOT touched -- the server supplies
   *  the same lot on the way to the engines and records it in `provenance`,
   *  so the advisor's file travels as written. Off for a current portfolio:
   *  a holding the client already owns and cannot date is a gap in the
   *  record, not a purchase. */
  opts: { newBuyLots?: boolean } = {},
):
  | { ok: true; accounts: CiAccount[]; raw: Record<string, unknown>; warnings: string[] }
  | { ok: false; errors: string[] } {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { ok: false, errors: ["not valid JSON"] };
  }

  const forParse = opts.newBuyLots ? withNewBuyLots(raw) : raw;
  const r = Ci.safeParse(forParse);
  if (!r.success) {
    return {
      ok: false,
      errors: r.error.issues.slice(0, 8).map((i) => `${i.path.join(".") || "root"}: ${i.message}`),
    };
  }

  const present = new Set(Object.keys(raw as Record<string, unknown>));
  const absent = ROOT_REQUIRED.filter((k) => !present.has(k));
  const warnings = absent.length
    ? [`${absent.length} root field${absent.length > 1 ? "s" : ""} the engine requires are absent: ${absent.join(", ")}`]
    : [];

  const accounts: CiAccount[] = r.data.accounts.map((a, ai) => ({
    account_id: a.account_id,
    account_type: a.account_type,
    tax_bucket: a.tax_bucket,
    owner: a.owner,
    scope: a.scope ?? "in_scope",
    value: str(a.value),
    facts: [],
    crediting_rate: null,
    investment_in_contract: null,
    holdings: a.holdings.map((h, hi) => ({
      holding_id: h.holding_id ?? `H${ai}_${hi}`,
      holding_name: h.holding_name,
      product_type: h.product_type,
      exposure_class: h.exposure_class ?? null,
      ticker: h.product_ref?.ticker ?? null,
      market_value: str(h.market_value),
      lots: h.lots.map((l, li) => ({
        lot_id: l.lot_id ?? `L${ai}_${hi}_${li}`,
        acquisition_date: l.acquisition_date ?? null,
        how_acquired: l.how_acquired ?? null,
        units: l.units === null || l.units === undefined ? null : str(l.units),
        market_value: str(l.market_value),
        basis_total:
          l.basis_total === null || l.basis_total === undefined ? null : str(l.basis_total),
        basis_status: l.basis_status,
      })),
    })),
  }));

  return { ok: true, accounts, raw: raw as Record<string, unknown>, warnings };
}

/* ── totals ───────────────────────────────────────────────────────────── */

const n = (s: string) => (s === "" ? 0 : Number(s));

/* ── the input policy, said at the point of entry ──────────────────────── */

/* Spot gold and spot crypto are not investable wealth on this platform, and
   the engine acts on that before anything else runs: `pipeline/input_policy.py`
   takes them out of the record, drops an account that held nothing else, and
   moves the money to "assets outside the review". Every figure the client is
   ever shown is therefore about the REST of the portfolio.

   This mirrors that rule so the form can say so while the advisor is typing,
   rather than letting them enter $650K of bitcoin, reconcile it against the
   persona, wait out a seven-minute run and then meet a smaller total with no
   explanation. The two lists are copied from the engine's module and must not
   drift: if the engine's widen, widen these.

   It is deliberately NOT a rule violation. The record is valid, the run will
   go ahead, and the client keeps the asset -- it is simply not modelled. */
export const SET_ASIDE_PRODUCT_TYPES = ["crypto_spot", "gold_spot"];
export const SET_ASIDE_TICKERS =
  ["BTC", "ETH", "BTCUSDT", "ETHUSDT", "USDT", "GOLD_PRICE"];

/** Does the engine's input policy take this holding out of the analysis?
 *
 *  An ETF *on* gold or bitcoin (GLD, IAU, SGOL, IBIT, FBTC …) is a fund the
 *  platform holds and is modelled as any other fund, so `product_type` and
 *  not the name is what decides. */
export function isSetAside(h: CiHolding): boolean {
  return SET_ASIDE_PRODUCT_TYPES.includes(h.product_type)
    || SET_ASIDE_TICKERS.includes((h.ticker ?? "").trim().toUpperCase());
}

export type SetAsideItem = {
  accountId: string;
  holdingId: string;
  name: string;
  ticker: string | null;
  productType: string;
  value: number;
};

/** What the engine would take out, and what is left to model. */
export function setAsideSummary(accounts: CiAccount[]) {
  const items: SetAsideItem[] = [];
  const emptied: string[] = [];

  for (const a of accounts) {
    const spot = a.holdings.filter(isSetAside);
    if (spot.length === 0) continue;
    for (const h of spot) {
      items.push({
        accountId: a.account_id || "(unnamed account)",
        holdingId: h.holding_id,
        name: h.holding_name || h.ticker || "holding",
        ticker: h.ticker,
        productType: h.product_type,
        value: n(h.market_value),
      });
    }
    // An account left holding nothing leaves the record altogether, so the
    // advisor should see the account go, not just the line inside it.
    if (spot.length === a.holdings.length) emptied.push(a.account_id || "(unnamed account)");
  }

  const total = accounts.reduce((t, a) => t + n(a.value), 0);
  const setAside = items.reduce((t, i) => t + i.value, 0);
  return {
    items,
    emptied,
    /** dollars the engine will not model */
    setAside,
    /** dollars it will */
    modelled: total - setAside,
    /** the share of the entered portfolio that goes unmodelled, 0 when empty */
    share: total > 0 ? setAside / total : 0,
    any: items.length > 0,
  };
}

/** The one sentence this policy is allowed to be summarised in. Kept here so
 *  the two editors and the proposal document cannot word it differently. */
export const SET_ASIDE_RULE =
  "Spot crypto and physical gold are not modelled: they are too volatile to "
  + "project, and there is no return, risk or tax treatment for them we would "
  + "stand behind. The client keeps them — they are simply set aside, and "
  + "every figure from here on describes the rest of the portfolio.";

export function ciTotals(accounts: CiAccount[]) {
  const bucket = (b: string) =>
    accounts.filter((a) => a.tax_bucket === b).reduce((t, a) => t + n(a.value), 0);

  const unknowns = accounts.reduce(
    (t, a) =>
      t +
      a.holdings.reduce(
        (u, h) => u + h.lots.filter((l) => l.basis_status === "unknown").length,
        0,
      ),
    0,
  );

  return {
    total: accounts.reduce((t, a) => t + n(a.value), 0),
    accounts: accounts.length,
    holdings: accounts.reduce((t, a) => t + a.holdings.length, 0),
    taxable: bucket("taxable"),
    deferred: bucket("tax_deferred"),
    roth: bucket("tax_free"),
    unknowns,
  };
}

export const usdShort = (v: number) =>
  v >= 1_000_000
    ? `$${(v / 1_000_000).toFixed(2)}M`
    : v >= 1_000
      ? `$${Math.round(v / 1_000)}K`
      : `$${v}`;

/* ── persistence ──────────────────────────────────────────────────────── */

const KEY = "na.ci.accounts";

export function saveCi(a: CiAccount[]) {
  memSet(KEY, a);
}

export function loadCi(): CiAccount[] | null {
  return memGet<CiAccount[]>(KEY);
}

export { HOW_ACQUIRED };


/* ---------------------------------------------------------------------------
   Creating rows.

   `tax_bucket` is never asked for -- it follows from `account_type`, and asking
   twice is how the two end up disagreeing. Note `annuity_nonqualified` maps to
   `after_tax_deferred_growth`: the premium is after-tax basis and only the
   growth is deferred, which is exactly what that fourth bucket is for.
--------------------------------------------------------------------------- */

const BUCKET_FOR: Record<string, string> = {
  taxable_brokerage: "taxable",
  bank_deposit: "taxable",
  utma_ugma: "taxable",
  equity_compensation: "taxable",

  traditional_ira: "tax_deferred",
  rollover_ira: "tax_deferred",
  sep_ira: "tax_deferred",
  simple_ira: "tax_deferred",
  plan_401k_traditional: "tax_deferred",
  plan_403b: "tax_deferred",
  plan_457b_governmental: "tax_deferred",
  plan_457b_nongovernmental: "tax_deferred",
  annuity_qualified: "tax_deferred",
  inherited_ira: "tax_deferred",

  roth_ira: "tax_free",
  plan_401k_roth: "tax_free",
  inherited_roth_ira: "tax_free",
  hsa: "tax_free",
  education_529: "tax_free",
  able: "tax_free",

  annuity_nonqualified: "after_tax_deferred_growth",
};

export const bucketFor = (accountType: string) => BUCKET_FOR[accountType] ?? "taxable";

/** A lot needs a basis only where a capital gain can exist. */
export const defaultBasisStatus = (bucket: string): CiLot["basis_status"] =>
  bucket === "taxable" ? "known" : "not_applicable";

let seq = 0;
const id = (p: string) => `${p}${Date.now().toString(36)}${(seq++).toString(36)}`;

export function newLot(bucket: string): CiLot {
  return {
    lot_id: id("L"),
    acquisition_date: null,
    how_acquired: "purchase",
    units: null,
    market_value: "",
    basis_total: null,
    basis_status: defaultBasisStatus(bucket),
  };
}

export function newHolding(bucket: string): CiHolding {
  return {
    holding_id: id("H"),
    holding_name: "",
    product_type: "etf",
    exposure_class: null,
    ticker: null,
    market_value: "",
    lots: [newLot(bucket)],
  };
}

export function newAccount(accountType: string): CiAccount {
  const bucket = bucketFor(accountType);
  return {
    account_id: "",
    account_type: accountType,
    tax_bucket: bucket,
    owner: "primary",
    scope: "in_scope",
    value: "",
    facts: [],
    crediting_rate: null,
    investment_in_contract: null,
    holdings: [newHolding(bucket)],
  };
}

/**
 * Roll values up from the leaves.
 *
 * A holding is worth the sum of its lots; an account the sum of its holdings.
 * Deriving them means the "values reconcile" check can never fail because of a
 * typo, and the advisor types one number per lot instead of three.
 */
export function recompute(accounts: CiAccount[]): CiAccount[] {
  const sum = (xs: string[]) =>
    xs.reduce((t, v) => t + (v === "" ? 0 : Number(v)), 0);

  return accounts.map((a) => {
    const holdings = a.holdings.map((h) => ({
      ...h,
      market_value: String(sum(h.lots.map((l) => l.market_value))),
    }));
    return { ...a, holdings, value: String(sum(holdings.map((h) => h.market_value))) };
  });
}


/* ---------------------------------------------------------------------------
   Cross-field rules.

   A port of the subset of CI_FINAL/validators/rules.py that applies to what
   this form collects. These are the rules JSON Schema cannot express, and the
   engine runs the full set -- so anything flagged here would be rejected there.
--------------------------------------------------------------------------- */

/** Filing statuses the persona schema gives a spouse object. */
const FILING_WITH_SPOUSE = ["married_joint", "married_separate"];

/** Things worth saying that must NOT stop the advisor.
 *
 *  WEB-06 put the missing crediting rate in `checkCi`, which blocks, because
 *  the retirement engine of the time refused the ENTIRE portfolio over it.
 *  It does not any more: V9 let variable annuities and income contracts
 *  through, and from V17 the synthetic package supplies the terms a record
 *  lacks. Asked directly, engine V18 projects CL042 -- $573,651 of
 *  nonqualified annuity, no crediting rate, no contract block at all -- with
 *  status `ok`.
 *
 *  So the rule was costing eight of the hundred client files their whole
 *  analysis to prevent a refusal that no longer happens. The engine is the
 *  authority on what it will refuse, and when it does refuse it says so and
 *  the page shows that. This stays as a note because a stated crediting rate
 *  is still better than a synthetic one.
 */
export function ciWarnings(accounts: CiAccount[]): string[] {
  const w: string[] = [];
  for (const a of accounts) {
    if (["annuity_qualified", "annuity_nonqualified"].includes(a.account_type)
        && !a.crediting_rate) {
      w.push(`${a.account_id || "(unnamed account)"}: this annuity states no crediting `
             + `rate, so its terms come from the synthetic package and are labelled `
             + `synthetic wherever they are used`);
    }
  }
  return w;
}

export function checkCi(
  accounts: CiAccount[],
  valuationDate: string,
  /** The persona's filing status, when it is known. Some rules are about the
   *  two records agreeing, and the engine refuses the pair, not the CI. */
  filingStatus?: string,
): string[] {
  const p: string[] = [];
  const val = valuationDate ? new Date(valuationDate) : null;

  // The engine rejects a joint or spouse-owned account when the persona has no
  // spouse. Nothing can be derived to fix it: either the filing status is
  // wrong or the owner is, and only the advisor knows which.
  if (filingStatus && !FILING_WITH_SPOUSE.includes(filingStatus)) {
    const owned = accounts.filter((a) => a.owner === "spouse" || a.owner === "joint");
    if (owned.length) {
      p.push(
        `${owned.length} account${owned.length > 1 ? "s are" : " is"} owned ${
          owned.length > 1 ? "" : "by "
        }"${owned[0].owner}" (${owned.map((a) => a.account_id || "unnamed").join(", ")}), but the ` +
        `persona files as "${filingStatus}" and so has no spouse, change the filing status or the owner`,
      );
    }
  }

  const accIds = accounts.map((a) => a.account_id).filter(Boolean);
  if (new Set(accIds).size !== accIds.length) p.push("duplicate account_id");
  if (accounts.some((a) => !a.account_id)) p.push("every account needs an account_id");

  const holdIds = accounts.flatMap((a) => a.holdings.map((h) => h.holding_id));
  if (new Set(holdIds).size !== holdIds.length) p.push("duplicate holding_id");

  for (const a of accounts) {
    const aid = a.account_id || "(unnamed account)";

    const want = bucketFor(a.account_type);
    if (a.tax_bucket !== want) {
      p.push(`${aid}: ${a.account_type} needs tax bucket ${want}, not ${a.tax_bucket}`);
    }

    const taxable = a.tax_bucket === "taxable";

    for (const h of a.holdings) {
      const hid = h.holding_id;
      if (!h.holding_name) p.push(`${hid}: a holding needs a name`);

      if (!taxable && h.lots.length !== 1) {
        p.push(`${hid}: a holding outside a taxable account has exactly one lot`);
      }

      // WEB-03. Every other product_type maps to exactly one exposure, but a
      // fund can be anything: AGG and VTI are both "etf". Blocking is the
      // point -- the old silent us_large_cap default priced bond funds with
      // the equity return and nothing on screen said so.
      if (["etf", "mutual_fund"].includes(h.product_type) && !h.exposure_class) {
        p.push(`${h.holding_name || hid}: choose what this fund is invested in `
               + `(a bond fund priced as equity changes every projected return)`);
      }

      const annuityProduct = ["fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity"]
        .includes(h.product_type);
      const annuityAccount = ["annuity_qualified", "annuity_nonqualified"].includes(a.account_type);
      if (annuityProduct && !annuityAccount) {
        p.push(`${hid}: an annuity product sits in an annuity account`);
      }

      for (const l of h.lots) {
        if (taxable && l.basis_status === "not_applicable") {
          p.push(`${l.lot_id}: basis is applicable in a taxable account`);
        }
        if (!taxable && l.basis_status !== "not_applicable") {
          p.push(`${l.lot_id}: basis is an account fact outside a taxable account`);
        }
        if (l.basis_status === "unknown" && l.basis_total !== null) {
          p.push(`${l.lot_id}: basis_status unknown but a basis is given`);
        }
        if (l.basis_status === "known" && (l.basis_total === null || l.basis_total === "")) {
          p.push(`${l.lot_id}: basis_status known but no basis`);
        }
        if (val && l.acquisition_date && new Date(l.acquisition_date) > val) {
          p.push(`${l.lot_id}: acquired after the valuation date`);
        }
      }
    }
  }
  return p;
}

/** Which basis statuses a bucket permits. Taxable gets a real basis or an
 *  honest unknown; everything else has no capital gain to track. */
export const basisOptions = (bucket: string): CiLot["basis_status"][] =>
  bucket === "taxable" ? ["known", "unknown"] : ["not_applicable"];

/**
 * Re-file an account's lot basis after its `account_type` -- and so its
 * `tax_bucket` -- has changed.
 *
 * The editor only offers the statuses the new bucket permits (`basisOptions`),
 * but lots entered BEFORE the change keep whatever they had. An account typed
 * as a taxable brokerage with a $20,000 basis and then switched to a
 * non-qualified annuity kept `basis_status: "known"`, which is the one thing
 * the engine refuses outright: "basis is an account fact outside a taxable
 * account". The run starts and dies in intake seconds later.
 *
 * The basis is not simply discarded. For a non-qualified annuity the after-tax
 * premium has a proper home in the schema -- `account_facts.annuity
 * .investment_in_contract`, which the browser already carries as
 * `investment_in_contract` -- so it is moved there when that field is empty.
 * It is what makes part of a later withdrawal tax-free; dropping it would
 * understate the tax for the rest of the plan.
 */
export function retagBasis(a: CiAccount): CiAccount {
  const taxable = a.tax_bucket === "taxable";
  let rescued: string | null = null;

  const holdings = a.holdings.map((h) => ({
    ...h,
    lots: h.lots.map((l): CiLot => {
      if (taxable) {
        // Taxable permits known or unknown, never "no basis to track".
        return l.basis_status === "not_applicable"
          ? { ...l, basis_status: "unknown", basis_total: null }
          : l;
      }
      if (l.basis_status === "not_applicable") return l;
      if (l.basis_total && !rescued) rescued = l.basis_total;
      return { ...l, basis_status: "not_applicable", basis_total: null, how_acquired: null };
    }),
  }));

  const isAnnuity = ["annuity_qualified", "annuity_nonqualified"].includes(a.account_type);
  return {
    ...a,
    holdings,
    investment_in_contract:
      isAnnuity && !a.investment_in_contract && rescued
        ? rescued
        : a.investment_in_contract,
  };
}

/* ---------------------------------------------------------------------------
   What the current portfolio already holds in unrealised gain, and what of it
   cannot be moved.

   This is NOT the cost of moving. Turning a gain into a tax bill needs rates,
   brackets, the client's other income, surrender schedules and the order lots
   are sold in -- which is the transition engine's job, and it prices the real
   figure during the run. Estimating it here would be inventing a second tax
   model that disagrees with the one that decides.
--------------------------------------------------------------------------- */

export type LotGain = {
  id: string;
  label: string;
  gain: number;
  /** Held under a year: its loss offsets ordinary income, its gain is taxed
   *  at ordinary rates. Worth marking -- it changes what a sale is worth. */
  shortTerm: boolean;
};

export type GainView = {
  lots: LotGain[];
  totalGain: number;
  totalLoss: number;
  /** Value whose gain cannot be computed because no basis was given. */
  unknownBasisValue: number;
  unknownBasisHoldings: string[];
  /** Annuities and anything else that cannot simply be sold. */
  lockedValue: number;
  lockedLabels: string[];
  /** Value sitting in lots where a capital gain can exist at all -- that is,
   *  everything except `not_applicable`. Zero means no holding in the record
   *  is capable of carrying a gain (a portfolio held entirely in a 401(k),
   *  IRA or Roth), which is a different statement from "the gain is zero" and
   *  has to be shown as one. */
  gainableValue: number;
};

const ANNUITY_TYPES = ["annuity_qualified", "annuity_nonqualified"];

export function embeddedGain(accounts: CiAccount[], valuationDate: string): GainView {
  const asOf = valuationDate ? new Date(valuationDate) : new Date();
  const lots: LotGain[] = [];
  let unknownBasisValue = 0;
  const unknownBasisHoldings: string[] = [];
  let lockedValue = 0;
  const lockedLabels: string[] = [];
  let gainableValue = 0;

  for (const a of accounts) {
    if (ANNUITY_TYPES.includes(a.account_type)) {
      lockedValue += Number(a.value || 0);
      lockedLabels.push(a.account_id || a.account_type);
    }
    for (const h of a.holdings) {
      const name = h.ticker || h.holding_name || "holding";
      for (const l of h.lots) {
        const mv = Number(l.market_value || 0);
        // A gain only exists where a basis is known. "Not applicable" means a
        // wrapper with no capital-gains event at all, which is not the same
        // as "unknown" and must not be counted as either a gain or a gap.
        if (l.basis_status === "not_applicable") continue;
        gainableValue += mv;
        if (l.basis_status !== "known" || l.basis_total === null) {
          unknownBasisValue += mv;
          if (!unknownBasisHoldings.includes(name)) unknownBasisHoldings.push(name);
          continue;
        }
        const gain = mv - Number(l.basis_total || 0);
        const year = l.acquisition_date ? l.acquisition_date.slice(0, 4) : null;
        const held = l.acquisition_date
          ? (asOf.getTime() - new Date(l.acquisition_date).getTime()) / 86_400_000
          : Infinity;
        lots.push({
          id: l.lot_id,
          label: year ? `${name} · ${year}` : name,
          gain,
          shortTerm: held <= 365,
        });
      }
    }
  }

  lots.sort((x, y) => y.gain - x.gain);
  return {
    lots,
    totalGain: lots.filter((l) => l.gain > 0).reduce((s, l) => s + l.gain, 0),
    totalLoss: lots.filter((l) => l.gain < 0).reduce((s, l) => s + l.gain, 0),
    unknownBasisValue,
    unknownBasisHoldings,
    lockedValue,
    lockedLabels,
    gainableValue,
  };
}
