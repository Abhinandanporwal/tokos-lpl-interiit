"use client";

import type { CiAccount } from "./ci-store";

/* ---------------------------------------------------------------------------
   The axis every portfolio is compared on.

   Coarse on purpose: this is the finest split derivable from what the CI form
   actually collects. `exposure_class` would separate US from international
   equity, but the form does not ask for it and no ticker catalogue is wired
   in, so a bond ETF and an equity ETF are both just "etf" here.

   That limitation is stated on the chart rather than hidden, because a
   confident-looking allocation chart built on a guess is worse than a coarse
   one that admits what it is.
--------------------------------------------------------------------------- */

export const SLEEVES = ["Equity", "Bonds", "Cash", "Annuity", "Alternatives"] as const;
export type Sleeve = (typeof SLEEVES)[number];

const OF_PRODUCT: Record<string, Sleeve> = {
  stock: "Equity",
  etf: "Equity",
  mutual_fund: "Equity",
  individual_treasury: "Bonds",
  money_market_fund: "Cash",
  bank_deposit: "Cash",
  cd: "Cash",
  fixed_annuity: "Annuity",
  variable_annuity: "Annuity",
  income_annuity: "Annuity",
  indexed_annuity: "Annuity",
  crypto_spot: "Alternatives",
  gold_spot: "Alternatives",
};

const num = (v: string | null | undefined) =>
  v === null || v === undefined ? 0 : Number(String(v).replace(/[^0-9.-]/g, "")) || 0;

/** Fractions by sleeve, summing to 1 (or all zero for an empty portfolio). */
export function allocationOf(accounts: CiAccount[]): Record<Sleeve, number> {
  const dollars = Object.fromEntries(SLEEVES.map((s) => [s, 0])) as Record<Sleeve, number>;

  for (const a of accounts) {
    for (const h of a.holdings ?? []) {
      const sleeve = OF_PRODUCT[h.product_type] ?? "Alternatives";
      // Value from the lots up, so a mistyped holding total cannot skew the mix.
      const fromLots = (h.lots ?? []).reduce((t, l) => t + num(l.market_value), 0);
      dollars[sleeve] += fromLots || num(h.market_value);
    }
  }

  const total = SLEEVES.reduce((t, s) => t + dollars[s], 0);
  if (!total) return dollars;
  return Object.fromEntries(
    SLEEVES.map((s) => [s, dollars[s] / total]),
  ) as Record<Sleeve, number>;
}

export const totalOf = (accounts: CiAccount[]) =>
  accounts.reduce(
    (t, a) =>
      t +
      (a.holdings ?? []).reduce(
        (h, x) =>
          h + ((x.lots ?? []).reduce((l, y) => l + num(y.market_value), 0) || num(x.market_value)),
        0,
      ),
    0,
  );
