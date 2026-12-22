/* The investor proposal's data contract.
 *
 * These types are PROPOSAL_FIELDS.md written down: the shapes the proposal
 * reads, named as that document names them. They describe the artifacts the
 * server writes since the engine upgrade of 3 Dec 2026 (optimiser V24,
 * retirement V27, comparison V33). A run made before it lacks several of
 * these fields, which is why every one of them is optional below.
 *
 * Everything optional, deliberately. A run that predates a field, or a
 * two-way run with no optimiser, must render the page rather than crash it,
 * and the missing value must read "not available" rather than 0. The helpers
 * at the bottom are the only sanctioned way to turn one of these into text,
 * so that rule holds in one place instead of at four hundred call sites.
 */

import { num } from "./format";

/** A figure that may legitimately be absent. `null` means "the run did not
 *  produce this", never "zero". */
export type Num = number | null | undefined;

export type Fan = {
  ages?: number[];
  middle?: number[];
  lowest_tenth?: number[];
  highest_tenth?: number[];
};

export type Retirement = {
  paths?: number;
  last_age?: number;
  /** After tax: what the client can actually spend. */
  wealth_fan_after_tax?: Fan;
  /** Before tax: the same paths, gross. */
  wealth_fan?: Fan;
  success_by_age?: Record<string, number>;
  cashflow_by_age?: CashflowRow[];
  yearly_amount?: { middle?: Num; lowest_tenth?: Num; highest_tenth?: Num };
  need_covered_share?: Num;
  essential_spending_met?: Num;
  if_it_runs_out_age?: { middle?: Num; paths?: Num };
  withdrawals_by_pool_median?: Record<string, number>;
  lifetime_tax_federal_median?: Num;
  lifetime_tax_state_median?: Num;
  lifetime_costs_median?: Num;
  lifetime_tax_and_costs_median?: Num;
  success_probability?: Num;
  unfunded_share?: Num;
  wealth_at_last_age_after_tax?: { middle?: Num };
};

export type CashflowRow = {
  age?: number;
  target_amount_after_tax?: Num;
  social_security?: Num;
};

export type Backtest = {
  window?: { start?: string; end?: string; months?: number; label?: string; kind?: string };
  start_value?: Num;
  end_value_after_tax?: Num;
  allocation_start?: Record<string, number>;
  charts?: { months?: string[]; growth_of_1?: { after_tax?: number[]; net_fees?: number[] } };
  fees_paid?: Num;
  fee_and_cost_drag?: Num;
  tax_drag?: Num;
  cagr_net_fees?: Num;
  max_drawdown?: Num;
  locked_share?: Num;
  locked_frees_on?: string | null;
  stress?: Record<string, { return?: Num; months_to_recover?: Num; benchmark_60_40?: Num }>;
};

/** One criterion of the dominance comparison. `a` is the proposal, `b` the
 *  current portfolio, per PROPOSAL_FIELDS.md. */
export type Criterion = {
  crit?: string;
  status?: "better" | "same" | "worse" | string;
  a?: Num;
  b?: Num;
  d?: Num;
  se?: Num;
  worst_age?: Num;
  best_age?: Num;
};

export type Day0 = {
  amount?: Num;
  share_of_value?: Num;
  by_category?: Record<string, number>;
};

export type ScoreEntry = {
  /** Which of the three portfolios this is. The page keys everything off it. */
  kind?: "current" | "advisor" | "optimiser" | string;
  label?: string;
  /** The decider's own row id (D01, D02, ...). The only stable handle on a
   *  row: `label` is a string the engine is free to retitle, and two rows can
   *  share one. Needed since a run can carry more than one advisor proposal
   *  and the document has to say which of them it is about. */
  id?: string;
  rank?: Num;
  break_even_age?: Num;
  wealth_difference_by_age?: { ages?: number[]; middle?: number[] };
  paired_vs_ci?: { lifetime_tax_lower_share?: Num };
  figures?: {
    retirement?: Retirement;
    backtest?: Backtest;
    day0?: Day0;
    tax?: { day0_tax?: Num };
    placement_gap_usd?: Num;
  };
  criteria?: Criterion[];
};

export type RunSettings = {
  paths?: Num;
  last_age?: Num;
  last_age_source?: string;
  seeds_run?: Num;
  seeds?: { basis?: string };
  backtest_window?: string;
  mode?: string;
};

export type ProposalComparison = {
  /** What the run was computed with, in the contract's shape. Preferred over
   *  `provenance`, which predates it and whose `backtest_window` is an
   *  OBJECT `{start, end, months}` -- handing that to React threw "Objects
   *  are not valid as a React child" and took the whole page down. */
  settings?: RunSettings;
  decision?: {
    verdict?: string;            // keep | switch | no_suitable_candidate
    winner_id?: string;
    winner_label?: string;
    confidence?: string;
    reason?: string;
  };
  scorecard?: ScoreEntry[];
  rebalancing_rule?: string;
  provenance?: {
    paths?: Num;
    last_age?: Num;
    seeds_run?: Num;
    seeds?: { basis?: string };
    backtest_window?: string;
    mode?: string;
  } | string;
};

export type FinalPortfolio = {
  kind?: string;
  total_value?: Num;
  sleeves_before?: Record<string, number>;
  sleeves_after?: Record<string, number>;
  accounts?: { label?: string; owner?: string; value_before?: Num }[];
  trades?: { account?: string; value?: Num; executed_by?: string }[];
};

export type ProposalDecision = {
  final_portfolio?: FinalPortfolio;
};

export type Persona = {
  valuation_date?: string;
  tax_year?: Num;
  household?: {
    filing_status?: string;
    state?: string;
    primary?: { date_of_birth?: string; retirement_age?: Num };
  };
  risk?: { max_tolerable_loss?: Num; change_vs_current?: string };
};

/* ---- the only sanctioned way to render one of these ------------------- */

/** The house rule, in one place: a value the run did not produce says so.
 *  Never 0, never an em-dash the reader mistakes for a minus sign.
 *
 *  Two words ("not available") wrapped to two lines in every narrow table
 *  cell and tile on the five printed sheets, which is most of what pushed
 *  sheets 4 and 5 past their fixed height. In a cell the short form says the
 *  same thing in one line. */
export const MISSING = "na";

/** The same fact inside running prose, where "na" would not read as English:
 *  "The breakdown is not available for this run." Sentences are rare and
 *  never sit in a narrow column, so they can afford the words. */
export const MISSING_PROSE = "not available";

/** Render-safe text from a field whose shape we do not control.
 *
 *  The engines' artifacts are not written to this contract yet, so a field
 *  the document expects to be a string can arrive as an object -- the older
 *  `provenance.backtest_window` is `{start, end, months}`. React throws on
 *  that ("Objects are not valid as a React child") and the whole five-page
 *  document goes white. Every value read from an artifact into running text
 *  goes through here, so the worst case is one cell reading "not available"
 *  instead of a blank page. */
export function text(v: unknown): string {
  if (v === null || v === undefined) return MISSING;
  if (typeof v === "string") return v.trim() || MISSING;
  // Artifact floats carry full precision (0.7183333333333334). Past MAX_DP
  // the figure is rounded and the field shows the approximation.
  if (typeof v === "number") return Number.isFinite(v) ? num(v) : MISSING;
  if (typeof v === "boolean") return v ? "yes" : "no";
  // An object where a sentence was expected: describe it if it is obviously
  // a window, otherwise refuse rather than print "[object Object]".
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    if (typeof o.label === "string") return o.label;
    if (o.start && o.end) {
      return `${o.start}..${o.end}${o.months ? ` (${o.months} months)` : ""}`;
    }
  }
  return MISSING;
}

export const has = (v: Num): v is number =>
  v !== null && v !== undefined && Number.isFinite(Number(v));

export function money(v: Num, opts: { cents?: boolean; sign?: boolean } = {}): string {
  if (!has(v)) return MISSING;
  const n = Number(v);
  const body = Math.abs(n).toLocaleString("en-US", {
    minimumFractionDigits: opts.cents ? 2 : 0,
    maximumFractionDigits: opts.cents ? 2 : 0,
  });
  const lead = n < 0 ? "−$" : opts.sign ? "+$" : "$";
  return `${lead}${body}`;
}

/** Compact money for chart axes and tight cells: $3.57M, $472K. */
export function moneyShort(v: Num): string {
  if (!has(v)) return MISSING;
  const n = Number(v), a = Math.abs(n), s = n < 0 ? "−" : "";
  if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e3) return `${s}$${Math.round(a / 1e3)}K`;
  return `${s}$${Math.round(a)}`;
}

/** A share held as a fraction (0.154) rendered as 15.4%. */
export function pct(v: Num, dp = 1): string {
  if (!has(v)) return MISSING;
  return `${(Number(v) * 100).toFixed(dp)}%`;
}

/** Percentage POINTS of difference, signed: +4.5 pts. */
export function pts(v: Num, dp = 1): string {
  if (!has(v)) return MISSING;
  const n = Number(v) * 100;
  return `${n >= 0 ? "+" : "−"}${Math.abs(n).toFixed(dp)} pts`;
}

export const age = (v: Num): string => (has(v) ? `${Math.round(Number(v))}` : MISSING);

/** Find one of the three portfolios. Returns undefined for a two-way run
 *  asked for its optimiser, which every caller must tolerate. */
export const byKind = (c: ProposalComparison | null, kind: string): ScoreEntry | undefined =>
  (c?.scorecard ?? []).find((s) => s.kind === kind);

/** Every advisor proposal in the run, in the order the engine listed them. */
export const advisorRows = (c: ProposalComparison | null): ScoreEntry[] =>
  (c?.scorecard ?? []).filter((s) => s.kind === "advisor");

/** Which advisor proposal this document is about.
 *
 *  The report is uniform: three columns on every sheet, current against one
 *  proposal against the optimiser. A run may carry more than one proposal, so
 *  something has to choose, and `byKind` used to -- by taking whichever came
 *  first in the array. That is not a choice, it is an accident of ordering,
 *  and it disagreed with the dashboard, which picks on merit. Worse, sheet 5
 *  resolves its headline from `decision.winner_label` independently, so the
 *  conclusion could describe one proposal while the four sheets before it
 *  described another.
 *
 *  One rule, used by both: the advisor's explicit choice if they made one,
 *  else the proposal the decision names, else the best-ranked. */
export function pickAdvisor(
  c: ProposalComparison | null,
  preferId?: string | null,
): ScoreEntry | undefined {
  const rows = advisorRows(c);
  if (!rows.length) return undefined;
  if (preferId) {
    const want = rows.find((s) => s.id === preferId);
    if (want) return want;
  }
  const d = c?.decision ?? {};
  return (
    rows.find((s) => !!s.id && s.id === d.winner_id)
    ?? rows.find((s) => !!s.label && s.label === d.winner_label)
    ?? [...rows].sort((a, b) => (Number(a.rank ?? 99)) - (Number(b.rank ?? 99)))[0]
  );
}

export const criterion = (s: ScoreEntry | undefined, k: string): Criterion | undefined =>
  (s?.criteria ?? []).find((r) => r.crit === k);

/** The page's colour rule for a basis row: red only when every criterion in
 *  the group is worse, green only when every one is better, neutral for a
 *  mix or a tie. Stated once because four sections depend on it agreeing. */
export function groupTone(rows: (Criterion | undefined)[]): "worse" | "better" | "mixed" {
  const live = rows.filter(Boolean) as Criterion[];
  if (!live.length) return "mixed";
  if (live.every((r) => r.status === "worse")) return "worse";
  if (live.every((r) => r.status === "better")) return "better";
  return "mixed";
}

/** Age today from a date of birth, or null if it cannot be read. */
export function ageFromDob(dob?: string): number | null {
  if (!dob) return null;
  const d = new Date(dob);
  if (Number.isNaN(d.getTime())) return null;
  const now = new Date();
  let a = now.getFullYear() - d.getFullYear();
  const m = now.getMonth() - d.getMonth();
  if (m < 0 || (m === 0 && now.getDate() < d.getDate())) a -= 1;
  return a;
}

export const FILING: Record<string, string> = {
  married_joint: "married filing jointly",
  married_filing_jointly: "married filing jointly",
  married_separate: "married filing separately",
  single: "single",
  head_of_household: "head of household",
  qualifying_widow: "qualifying surviving spouse",
};

export const STATE: Record<string, string> = {
  CA: "California", NY: "New York", TX: "Texas", FL: "Florida", WA: "Washington",
  MA: "Massachusetts", IL: "Illinois", NJ: "New Jersey", PA: "Pennsylvania",
  VA: "Virginia", CO: "Colorado", GA: "Georgia", NC: "North Carolina",
  OH: "Ohio", MI: "Michigan", AZ: "Arizona", OR: "Oregon", MD: "Maryland",
};


/**
 * Do this client's own records declare themselves generated?
 *
 * The guideline asks that synthetic data be clearly labelled, and none of the
 * 38 PDFs printed for the client pack carried any such wording
 * (APP_PROBLEMS A19). It is READ, never assumed: a persona and a CI carry a
 * `provenance` array whose entries name a `source_type`, and the generated
 * clients mark fields `synthetic` there. A record with no such entry is left
 * unlabelled -- stamping "synthetic" on a real client's proposal would be the
 * worse error of the two.
 */
export function declaresSynthetic(...records: unknown[]): boolean {
  return records.some((rec) => {
    const prov = (rec as { provenance?: unknown } | null | undefined)?.provenance;
    if (!Array.isArray(prov)) return false;
    return prov.some(
      (p) => (p as { source_type?: unknown })?.source_type === "synthetic",
    );
  });
}
