/* ---------------------------------------------------------------------------
   The analysis dashboard's view of the engine artifacts.

   Two files drive the whole page: comparison.json (the scorecard, one entry
   per portfolio, each carrying its own projection and back-test figures) and
   decision.json (the verdict and the final portfolio).

   Money still arrives as a Quantity -- {value: string|null, tier} -- and
   `tier: 9` means "not computed", which is NOT zero. `num()` is the single
   place that unwraps one, so a null never silently becomes 0 on the page.
--------------------------------------------------------------------------- */

export type Quantity = {
  value: string | number | null;
  basis?: string | null;
  tier?: number | null;
  caveat?: string | null;
  source_ref?: string | null;
};

/** The three kinds of portfolio the engine compares, and their colour slot. */
export type Kind = "current" | "advisor" | "optimiser";
export const KIND_CLASS: Record<Kind, "cur" | "pro" | "rec"> = {
  current: "cur",
  advisor: "pro",
  optimiser: "rec",
};
export const KIND_NAME: Record<Kind, string> = {
  current: "Current",
  advisor: "Proposed",
  optimiser: "Optimised",
};

export type Fan = {
  ages: number[];
  lowest_tenth: number[];
  middle: number[];
  highest_tenth: number[];
  basis?: string;
};

/* One row per age, 66 of them. Every field is optional because the engine
   states a different set depending on the phase -- and because the previous
   shape named fields this engine does not emit (`withdrawn_from_portfolio_net`,
   `annuity_income`, `other_income`), which is why the income band rendered
   with only one bar in it: the others read undefined and took zero width. */
export type CashflowRow = {
  age: number;
  phase: string;
  /** What the client needs that year, after tax. */
  target_amount_after_tax?: number;
  /** What they actually get, after tax. */
  net_spendable_after_tax?: number;
  /** Taken out of the portfolio before tax. The engine states gross, not net. */
  withdrawn_from_portfolio_gross?: number;
  tax_total?: number;
  tax_federal?: number;
  tax_state?: number;
  social_security?: number;
  required_distribution?: number;
  wages?: number;
  contributions?: number;
  shortfall?: number;
  /** Share of simulated futures short that year. `1 - share_short` is the
   *  success rate at that age, and agrees with `success_by_age`. */
  share_short?: number;
  wealth_end?: number;
  wealth_p10?: number;
  [k: string]: number | string | undefined;
};

/** The end of the plan, as three numbers rather than a curve.
 *
 *  The projection engine reports wealth at the last age only: p10, median and
 *  p90, each a single Quantity. There is no per-age wealth series anywhere in
 *  the artifacts, so this is given as what it is instead of being stretched
 *  into a fan that was never simulated. */
export type WealthEnd = {
  lowest_tenth: number | null;
  middle: number | null;
  highest_tenth: number | null;
};

export type Retirement = {
  paths?: number;
  last_age?: number;
  success_probability?: number;
  /** The standard error on success_probability. 100 paths is not many, and a
   *  probability quoted without its error invites more confidence than it has
   *  earned. */
  success_probability_stderr?: number;
  wealth_end?: WealthEnd;
  success_by_age?: Record<string, number>;
  if_it_runs_out_age?: { middle?: number; lowest_tenth?: number; paths?: number } | null;
  unfunded_share?: number;
  wealth_fan?: Fan;
  wealth_fan_after_tax?: Fan;
  /** Wealth at the plan's final age, stated by the engine. Equals the fan's
   *  last point on every row checked, but it is the stated field and so the
   *  one to read: a run may carry it without carrying the fan. */
  wealth_at_last_age_after_tax?: { middle?: number; lowest_tenth?: number; highest_tenth?: number } | null;
  lifetime_tax_median?: number | null;
  lifetime_tax_federal_median?: number | null;
  lifetime_tax_state_median?: number | null;
  lifetime_costs_median?: number | null;
  /** Tax AND costs over the whole plan. Distinct from the tax-only figures. */
  lifetime_tax_and_costs_median?: number | null;
  need_covered_share?: number;
  essential_spending_met?: number | boolean;
  withdrawals_by_pool_median?: Record<string, number>;
  yearly_amount?: { lowest_tenth?: number; middle?: number; highest_tenth?: number };
  cashflow_by_age?: CashflowRow[];
};

export type StressRow = {
  return?: number;
  max_drawdown?: number;
  months_to_recover?: number;
  benchmark_60_40?: number;
};

export type Backtest = {
  window?: { kind?: string; label?: string; start?: string; end?: string; months?: number };
  volatility?: number;
  max_drawdown?: number;
  fee_and_cost_drag?: number;
  /** What the portfolio was worth at the start of the window, and what it
   *  finished at once fees and tax were taken off. */
  start_value?: number;
  end_value_after_tax?: number;
  /** Growth a year over the window, after fees. Stated by the engine, so it
   *  is preferred over annualising the chart ourselves. */
  cagr_net_fees?: number;
  fees_paid?: number;
  tax_drag?: number;
  locked_share?: number | null;
  locked_frees_on?: string | null;
  allocation_start?: Record<string, number>;
  allocation_end?: Record<string, number>;
  stress?: Record<string, StressRow>;
  charts?: {
    months?: string[];
    /** Seven series on this engine: `gross`, `net_fees`, `net_tax`,
     *  `drift_net_fees`, `after_tax`, and two benchmarks -- `60_40_VTI_BND`
     *  and `IVV_SP500`. */
    growth_of_1?: Record<string, number[]>;
    underwater?: number[];
    rolling_12m_return?: (number | null)[];
    rolling_12m_volatility?: (number | null)[];
  };
};

/** The benchmark series the engine ships inside `growth_of_1`, and how to
 *  name them on screen. These are reference lines, not portfolios, so they
 *  are kept apart from the three compared options. */
export const BENCHMARKS: { key: string; name: string }[] = [
  { key: "60_40_VTI_BND", name: "60/40 benchmark" },
  { key: "IVV_SP500", name: "S&P 500" },
];

export type Day0 = {
  amount?: number | null;
  by_category?: Record<string, number>;
  share_of_value?: number | null;
  source?: string;
};

export type Gate = {
  pass?: boolean;
  warn?: boolean;
  value?: number | string | null;
  limit?: number | string | null;
  text?: string;
};

/** The tax the switch itself costs, stated separately from the day-one bill.
 *  Null on the runs checked, which is "not computed", not "no tax". */
export type TaxBlock = {
  day0_tax?: Quantity | number | null;
};

export type Figures = {
  retirement?: Retirement;
  backtest?: Backtest;
  day0?: Day0;
  tax?: TaxBlock;
  suitability?: Record<string, Gate>;
  value_given_up?: Quantity | number | null;
  placement_gap_usd?: number | null;
};

export type Criterion = {
  crit: string;
  d?: number | null;
  se?: number | null;
  status: "better" | "worse" | "same" | "tie" | string;
  /** the proposal's own level */
  a?: number | null;
  /** the current portfolio's level */
  b?: number | null;
  n?: number;
  paired_by?: string;
};

export type ScoreRow = {
  id: string;
  label: string;
  kind: Kind;
  status: string;
  outcome: string;
  /** The engine's own ordering of its shortlist. Used to decide which
   *  candidate stands for the optimiser when the verdict names none. */
  rank?: number;
  criteria?: Criterion[];
  notes?: string[];
  day0_cost?: Quantity;
  wealth_vs_current_median?: Quantity;
  wealth_basis?: string;
  break_even_age?: number | null;
  break_even_years?: number | null;
  /** DERIVED, not stated by the engine: the first age at which this
   *  portfolio's median after-tax wealth reaches the current portfolio's.
   *  Set by the adapter only when the run states no `break_even_age`, and
   *  labelled as a median crossing wherever it is shown -- the engine's
   *  break-even compares paths pairwise, which is a different statistic. */
  median_crossover_age?: number | null;
  /** True when the crossing is the very first age on the grid: the portfolio
   *  was never behind, so there is nothing to pay back. */
  median_crossover_from_start?: boolean;
  win_share?: number | null;
  /** The engine's own horizon comparison against staying put, in dollars at
   *  5, 10 and 20 years. It replaces the driver waterfall, which has no
   *  source in any artifact. */
  advantage?: { y5: number | null; y10: number | null; y20: number | null };
  wealth_difference_by_age?: Fan;
  /** The same comparison as `criteria`, stated again with its magnitudes as
   *  Quantities and a standard error beside each one. Carried so a criterion
   *  can show the uncertainty the engine attached to it rather than a bare
   *  better/worse badge. */
  rows?: {
    crit: string;
    status?: string;
    difference?: Quantity | null;
    standard_error?: Quantity | number | null;
  }[];
  figures?: Figures;
};

export type Comparison = {
  decision?: {
    verdict?: string;
    winner_id?: string;
    winner_label?: string;
    reason?: string;
    mode?: string;
    confidence?: string;
  } | null;
  scorecard?: ScoreRow[];
  provenance?: {
    last_age?: number;
    paths?: number;
    seeds_run?: number;
    seeds_agree?: boolean;
    /** One entry per seed, with the winner it picked. A split is the reason
     *  for a "keep" verdict, so the page needs the detail, not just a flag. */
    seeds?: { seed: number; verdict?: string; winner?: string }[];
    /** The engine's own statement of how seeds decide a verdict. */
    seed_rule?: string;
    backtest_window?: { start?: string; end?: string; months?: number };
  };
  /** The artifact's second account of its own run. Overlaps `provenance` and
   *  can disagree with it; both are carried so the page can say so. Note
   *  `backtest_window` here is a ready-made sentence, not the object
   *  `provenance` carries -- handing the wrong one to React threw "Objects
   *  are not valid as a React child". */
  settings?: {
    paths?: number;
    last_age?: number;
    last_age_source?: string | null;
    seeds_run?: number;
    seeds?: { basis?: string } | null;
    backtest_window?: string | { start?: string; end?: string; months?: number } | null;
    mode?: string;
  };
  rebalancing_rule?: string | null;
  status?: string;
};

export type FinalAccount = {
  account: string;
  label: string;
  /** Who holds it. Stated by the artifact; distinct from how it is taxed. */
  owner?: string;
  tax_bucket: string;
  client_executes?: boolean;
  value_before?: number;
  value_after?: number;
};

export type Trade = {
  action: string;
  name: string;
  account_label?: string;
  executed_by?: string;
  value?: number;
  /** Which tax lot is being sold. This is the part that decides the gain, so
   *  it travels with the trade rather than being summarised away. */
  lot?: string;
};

export type FinalPortfolio = {
  label?: string;
  kind?: string;
  total_value?: number;
  accounts?: FinalAccount[];
  trades?: Trade[];
  sleeves_before?: Record<string, number>;
  sleeves_after?: Record<string, number>;
  placement_gap_usd?: number | null;
};

export type DecisionDoc = {
  run_id?: string;
  verdict?: string;
  decider_verdict?: string;
  confidence?: string;
  reason?: string;
  target_label?: string;
  /** What the client ends up holding, per the DECIDER. On a "keep" verdict
   *  this is the current portfolio and `trades` is empty. */
  final_portfolio?: FinalPortfolio | null;
  /** What the OPTIMISER's chosen candidate would have required instead.
   *  Present only when the two engines disagree, and never to be shown as
   *  instructions -- these are trades the run does not recommend. */
  optimiser_plan?: FinalPortfolio | null;
  /** The artifact's own statement that the two engines disagree. */
  differs_from_optimiser?: boolean;
  /** Why the decider landed where it did, e.g. "seeds disagree (2 different
   *  winners)". */
  modes_agreeing?: string;
  /** Assumptions the planner had to make, and its self-checks. */
  plan_flags?: string[];
  plan_checks?: Record<string, number | boolean>;
};

/* ---------------------------------------------------------------------------
   Formatting. Every one of these returns `null` for "we do not have it", so a
   caller has to decide what absence looks like rather than printing a zero.
--------------------------------------------------------------------------- */

/** Unwrap a Quantity or a raw number. `tier: 9` and null both mean unknown. */
export function num(v: Quantity | number | string | null | undefined): number | null {
  if (v === null || v === undefined) return null;
  if (typeof v === "object") {
    if (v.value === null || v.value === undefined || v.tier === 9) return null;
    v = v.value;
  }
  const x = Number(v);
  return Number.isFinite(x) ? x : null;
}

/** Compact dollars: $8.3K, $1.24M. `sign` forces a + on positives. */
export function money(v: Quantity | number | null | undefined, sign = false): string | null {
  let n = num(v);
  if (n === null) return null;
  if (Math.abs(n) < 0.5) n = 0;
  const a = Math.abs(n);
  const s = n < 0 ? "−" : sign ? "+" : "";
  let t: string;
  if (a >= 1e6) t = `${(a / 1e6).toFixed(a >= 1e7 ? 1 : 2)}M`;
  else if (a >= 1e4) t = `${Math.round(a / 1e3)}K`;
  else if (a >= 1e3) t = `${(a / 1e3).toFixed(1)}K`;
  else t = String(Math.round(a));
  return `${s}$${t}`;
}

export function pct(v: Quantity | number | null | undefined, d = 0, sign = false): string | null {
  const n = num(v);
  if (n === null) return null;
  const s = n < 0 ? "−" : sign && n > 0 ? "+" : "";
  return `${s}${(Math.abs(n) * 100).toFixed(d)}%`;
}

/** Axis dollars: always K or M, never a long number against a gridline. */
export function kfmt(v: number): string {
  const a = Math.abs(v);
  return `${v < 0 ? "−" : ""}$${a >= 1e6 ? `${(a / 1e6).toFixed(1)}M` : `${Math.round(a / 1e3)}K`}`;
}

const MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2022-09" -> "Sep 22" */
export function mlabel(m: string | undefined): string {
  const s = String(m ?? "");
  return s.length >= 7 ? `${MONTH[Number(s.slice(5, 7)) - 1]} ${s.slice(2, 4)}` : s;
}

/** "2026-12-01" -> "1 December 2026". Parsed by hand, not by `Date`:
 *  `new Date("2026-12-01")` is UTC midnight and prints as the previous day
 *  west of Greenwich, which would silently move a valuation date. */
export function dprose(d: string | undefined | null): string {
  const s = String(d ?? "");
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  if (!m) return s;
  const name = MONTH_LONG[Number(m[2]) - 1];
  return name ? `${Number(m[3])} ${name} ${m[1]}` : s;
}

/** Engine identifiers do not belong in a sentence an adviser shows a client.
 *  `last_age_source` arrives as "... (synthetic (SYNTHETIC_ANNUITY_LONGEVITY
 *  v2.1))": the basis is worth printing, the build tag of the table it came
 *  from is not, and the doubled bracket reads as a formatting failure. Only a
 *  parenthetical that is mostly SHOUTING_SNAKE_CASE is dropped, so a source
 *  written in plain words survives untouched. */
export function plainSource(s: string | undefined | null): string {
  return String(s ?? "")
    .replace(/\s*\(\s*[A-Z][A-Z0-9_]{5,}[^()]*\)/g, "")
    .replace(/\(\s*\)/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

/** "2017-03" -> "March 2017".
 *
 *  `mlabel` is sized for a chart axis, where the reader already knows they
 *  are looking at months and the tick has about five characters to work in.
 *  In a sentence the same string reads as a day: "Mar 17 to Oct 26" is a
 *  fortnight, not a decade. Prose gets the long form. */
export function mprose(m: string | undefined): string {
  const s = String(m ?? "");
  if (s.length < 7) return s;
  const i = Number(s.slice(5, 7)) - 1;
  return MONTH_LONG[i] ? `${MONTH_LONG[i]} ${s.slice(0, 4)}` : s;
}

const MONTH_LONG = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

export function yearsWord(n: number | null): string | null {
  if (n === null) return null;
  const r = Math.round(n);
  return `${r} year${r === 1 ? "" : "s"}`;
}

/** Join a list the way a sentence does: "a, b and c". */
export function sentenceList(items: string[]): string {
  return items.join(", ").replace(/, ([^,]*)$/, " and $1");
}

/* ---------------------------------------------------------------------------
   Reading the engine's measures.

   The engine names a criterion `cvar5`; a reader needs "loss in the worst
   months". The frontend owns the sentence, so the mapping lives here.
--------------------------------------------------------------------------- */

const CRIT: Record<string, [string, "usd" | "pct" | "pct1" | "pct2" | ""]> = {
  funded: ["Chance the money lasts", "pct"],
  curve: ["Money lasts at every age", ""],
  unfunded: ["Spending left unpaid", "pct2"],
  wealth: ["Wealth at the last age, after tax", "usd"],
  tax_costs: ["Tax and costs over the plan", "usd"],
  maxdd: ["Deepest fall in the past", "pct"],
  cvar5: ["Loss in the worst months", "pct1"],
  growth: ["Growth a year after fees", "pct1"],
  legacy: ["Chance of leaving the planned inheritance", "pct"],
};

export function critName(c: string, lastAge?: number | null): string {
  const n = CRIT[c]?.[0] ?? c.replace(/_/g, " ");
  return c === "wealth" && lastAge ? `Wealth at ${lastAge}, after tax` : n;
}

export function critValue(c: string, v: number | null | undefined): string {
  const unit = CRIT[c]?.[1];
  if (v === null || v === undefined) return "";
  if (unit === "usd") return money(v) ?? "";
  if (unit === "pct") return pct(v) ?? "";
  if (unit === "pct1") return pct(v, 1) ?? "";
  if (unit === "pct2") return pct(v, 2) ?? "";
  return "";
}

/* ---------------------------------------------------------------------------
   Asset-class grouping for the holdings bars. The engine's exposure classes
   are many; a client reads six.
--------------------------------------------------------------------------- */

export const GROUPS: { name: string; test: RegExp; bg: string; fg: string }[] = [
  { name: "US shares", test: /^us_/, bg: "var(--ac-large)", fg: "var(--ac-large-fg)" },
  { name: "International shares", test: /international|emerging/, bg: "var(--ac-growth)", fg: "var(--ac-on-light)" },
  /* The optimiser reports sleeves ("Equity", "Bonds", "Cash"), not exposure
     classes, and lands here after the two more specific share patterns. */
  { name: "Shares", test: /^equity$|shares|stock/, bg: "var(--ac-growth)", fg: "var(--ac-on-light)" },
  { name: "Bonds", test: /bond|tips|treasur/, bg: "var(--ac-bonds)", fg: "var(--ac-on-light)" },
  { name: "Cash", test: /cash|bank|money_market/, bg: "var(--ac-other)", fg: "var(--ac-on-light)" },
  { name: "Annuity", test: /annuit/, bg: "var(--ac-annuity)", fg: "var(--ac-on-light)" },
  { name: "Real estate", test: /real_estate|reit/, bg: "var(--ac-real)", fg: "var(--ac-on-light)" },
  { name: "Other", test: /./, bg: "var(--ac-other)", fg: "var(--ac-on-light)" },
];

/** Collapse an exposure-class map into the six groups above, first match wins. */
export function grouped(alloc: Record<string, number> | undefined): Record<string, number> {
  const out: Record<string, number> = {};
  Object.keys(alloc ?? {}).forEach((k) => {
    const g = GROUPS.find((G) => G.test.test(k));
    if (g) out[g.name] = (out[g.name] ?? 0) + (alloc as Record<string, number>)[k];
  });
  return out;
}

/** Plain words for the engine's day-one cost categories. */
export const COST_LABEL: Record<string, string> = {
  tax_federal_capital_gain: "Federal tax on gains from selling",
  tax_federal_ordinary: "Federal income tax",
  tax_state: "State tax",
  spread: "Gap between buying and selling prices",
  trade_charge: "Trading fees",
  surrender_charge: "Early-exit charges",
  exit_fee: "Exit fees",
};
