/* GENERATED -- do not edit by hand.
 *
 * Source: TAX_DATA_FINAL/tax/ENGINE/current_values.csv, `recommended = 1` rows only.
 * Regenerate with tools/gen_state_tax.py when the tax package is rebuilt.
 *
 * `tier` is the tax team's evidence tier: 1 = official 2026 final … 9 = unverified.
 * Show it. A rate without its tier is a claim this UI has no standing to make.
 */

export type StateTax = {
  kind: "none" | "flat" | "progressive" | "unknown";
  /** Fraction, e.g. 0.0495. Only set when `kind` is "flat". */
  rate: number | null;
  /** Distinct recommended bracket rates found. */
  brackets: number;
  tier: number;
  tierLabel: string;
};

export const STATE_TAX: Record<string, StateTax> = {
  "AL": {
    "kind": "progressive",
    "rate": null,
    "brackets": 3,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "AK": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  },
  "AZ": {
    "kind": "flat",
    "rate": 0.025,
    "brackets": 3,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "AR": {
    "kind": "flat",
    "rate": 0.02,
    "brackets": 1,
    "tier": 7,
    "tierLabel": "tax team, SECONDARY source (Tax Foundation), unverified"
  },
  "CA": {
    "kind": "progressive",
    "rate": null,
    "brackets": 9,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "CO": {
    "kind": "flat",
    "rate": 0.044,
    "brackets": 0,
    "tier": 2,
    "tierLabel": "official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document"
  },
  "CT": {
    "kind": "progressive",
    "rate": null,
    "brackets": 7,
    "tier": 2,
    "tierLabel": "official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document"
  },
  "DE": {
    "kind": "progressive",
    "rate": null,
    "brackets": 6,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "DC": {
    "kind": "progressive",
    "rate": null,
    "brackets": 7,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "FL": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  },
  "GA": {
    "kind": "flat",
    "rate": 0.0499,
    "brackets": 6,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "HI": {
    "kind": "progressive",
    "rate": null,
    "brackets": 12,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "ID": {
    "kind": "flat",
    "rate": 0.053,
    "brackets": 3,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "IL": {
    "kind": "flat",
    "rate": 0.0495,
    "brackets": 0,
    "tier": 2,
    "tierLabel": "official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document"
  },
  "IN": {
    "kind": "flat",
    "rate": 0.0295,
    "brackets": 0,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "IA": {
    "kind": "flat",
    "rate": 0.038,
    "brackets": 1,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "KS": {
    "kind": "progressive",
    "rate": null,
    "brackets": 2,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "KY": {
    "kind": "flat",
    "rate": 0.035,
    "brackets": 6,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "LA": {
    "kind": "flat",
    "rate": 0.03,
    "brackets": 0,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "ME": {
    "kind": "progressive",
    "rate": null,
    "brackets": 4,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "MD": {
    "kind": "progressive",
    "rate": null,
    "brackets": 10,
    "tier": 2,
    "tierLabel": "official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document"
  },
  "MA": {
    "kind": "progressive",
    "rate": null,
    "brackets": 2,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "MI": {
    "kind": "unknown",
    "rate": null,
    "brackets": 0,
    "tier": 9,
    "tierLabel": "not in the dataset"
  },
  "MN": {
    "kind": "progressive",
    "rate": null,
    "brackets": 4,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "MS": {
    "kind": "flat",
    "rate": 0.04,
    "brackets": 1,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "MO": {
    "kind": "progressive",
    "rate": null,
    "brackets": 8,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "MT": {
    "kind": "progressive",
    "rate": null,
    "brackets": 9,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "NE": {
    "kind": "progressive",
    "rate": null,
    "brackets": 5,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "NV": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  },
  "NH": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  },
  "NJ": {
    "kind": "progressive",
    "rate": null,
    "brackets": 9,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "NM": {
    "kind": "progressive",
    "rate": null,
    "brackets": 6,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "NY": {
    "kind": "progressive",
    "rate": null,
    "brackets": 9,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "NC": {
    "kind": "flat",
    "rate": 0.045,
    "brackets": 0,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "ND": {
    "kind": "progressive",
    "rate": null,
    "brackets": 8,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "OH": {
    "kind": "progressive",
    "rate": null,
    "brackets": 3,
    "tier": 2,
    "tierLabel": "official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document"
  },
  "OK": {
    "kind": "progressive",
    "rate": null,
    "brackets": 4,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "OR": {
    "kind": "progressive",
    "rate": null,
    "brackets": 4,
    "tier": 2,
    "tierLabel": "official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document"
  },
  "PA": {
    "kind": "flat",
    "rate": 0.0307,
    "brackets": 0,
    "tier": 3,
    "tierLabel": "official, latest year found (older than 2026), or loop-verified undated"
  },
  "RI": {
    "kind": "progressive",
    "rate": null,
    "brackets": 3,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "SC": {
    "kind": "progressive",
    "rate": null,
    "brackets": 2,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "SD": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  },
  "TN": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  },
  "TX": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  },
  "UT": {
    "kind": "flat",
    "rate": 0.0445,
    "brackets": 0,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "VT": {
    "kind": "progressive",
    "rate": null,
    "brackets": 4,
    "tier": 2,
    "tierLabel": "official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document"
  },
  "VA": {
    "kind": "progressive",
    "rate": null,
    "brackets": 4,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "WA": {
    "kind": "progressive",
    "rate": null,
    "brackets": 2,
    "tier": 6,
    "tierLabel": "consistent with the latest official document, which is not a 2026 one"
  },
  "WV": {
    "kind": "progressive",
    "rate": null,
    "brackets": 10,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "WI": {
    "kind": "progressive",
    "rate": null,
    "brackets": 4,
    "tier": 1,
    "tierLabel": "official 2026 document (final)"
  },
  "WY": {
    "kind": "none",
    "rate": null,
    "brackets": 0,
    "tier": 5,
    "tierLabel": "derived from a verified statement or schedule (weaker)"
  }
};

/** One line for the UI, with the evidence tier attached. */
export function stateTaxNote(code: string): string {
  const s = STATE_TAX[code];
  if (!s) return "";
  if (s.kind === "none") return `no state income tax · tier ${s.tier}`;
  if (s.kind === "flat") return `flat ${(s.rate! * 100).toFixed(2)}% · tier ${s.tier}`;
  if (s.kind === "progressive") return `${s.brackets} brackets · tier ${s.tier}`;
  return "not in the tax dataset";
}
