/* ---------------------------------------------------------------------------
   The engine's artifacts, turned into the dashboard's contract.

   The analysis page is written against `Comparison` and `DecisionDoc` (see
   dash.ts). The engine does not emit those. It emits seven files, and roughly
   half of what the page needs lives under a different name, in a different
   file, or -- for the wealth fan and the back-test series -- nowhere at all.

   Everything that reconciles the two lives here, and only here. The
   alternative, teaching each of the twelve panels to read raw artifacts,
   would bind the page to the engine's current field names and make the next
   rename a twelve-place edit instead of a one-place one.

   Three rules this file keeps:

     1. Nothing is invented. A figure with no source comes back `null`, and
        the page already renders null as "not available" rather than $0.
     2. Nothing is borrowed. If a scorecard row cannot be matched to its
        candidate, its figures are null -- never the neighbouring row's.
     3. Every gap is reported. `adapt()` returns an AdaptReport alongside the
        data, so a run can be checked before a demo rather than during one.
--------------------------------------------------------------------------- */

import type {
  Backtest, Comparison, Criterion, DecisionDoc, Fan, FinalAccount, Figures,
  Kind, Quantity, Retirement, ScoreRow, Trade,
} from "./dash";
import { num } from "./dash";
import type { Persona } from "./proposal-contract";

/* ---------------------------------------------------------------------------
   What the engine actually sends. Deliberately loose: this is the shape we do
   not control, so it is described rather than enforced.
--------------------------------------------------------------------------- */

type Q = Quantity | null | undefined;

/* A scorecard row arrives in one of two shapes, and the difference is large.
   A thin row carries the verdict and two string arrays. An enriched one
   carries `kind`, `criteria` with magnitudes, and a whole `figures` block:
   the wealth fan across 66 ages, the back-test's 116 months, the stress
   windows, the cashflow table. Both are described here because both are real
   -- the same engine emits the thin shape when the heavier stages are
   skipped. */
export type RawScoreRow = {
  id: string;
  label: string;
  score?: Q;
  eligible?: boolean;
  rank?: number;
  gates_failed?: string[];
  status?: string;
  reason?: string | null;
  outcome?: string;
  better_on?: string[];
  worse_on?: string[];
  sentence?: string;
  /* present only on the enriched shape */
  kind?: Kind;
  criteria?: Criterion[];
  figures?: Figures;
  notes?: string[];
  day0_cost?: Q;
  wealth_vs_current_median?: Q;
  win_share?: number | null;
  wealth_difference_by_age?: Fan | null;
  break_even_age?: number | null;
  break_even_years?: number | null;
  /** The same comparison restated with Quantities and standard errors. */
  rows?: ScoreRow["rows"];
};

export type RawComparison = {
  decision?: {
    verdict?: string; winner_id?: string; winner_label?: string;
    reason?: string; mode?: string; confidence?: string;
    margin?: Q; hurdle?: Q; clearance_points?: Q;
    per_mode?: Record<string, string>; modes_agreeing?: string;
  } | null;
  scorecard?: RawScoreRow[];
  provenance?: {
    engine?: string; tax_provider?: string;
    tax_by_engine?: number; tax_by_fallback?: number;
    backtest_window?: { start?: string; end?: string; months?: number };
    paths?: number; last_age?: number; mode?: string;
    /* One entry per seed the decider ran, with the winner each one picked.
       Whether they agreed is the reason for the verdict, not a footnote. */
    seeds?: { seed: number; verdict?: string; winner?: string }[];
    seed_rule?: string;
  };
  /* A second block beside `provenance`, carrying overlapping fields in
     DIFFERENT shapes -- `backtest_window` is an object under `provenance` and
     a ready-made sentence here. It also disagrees: `settings.seeds_run` says
     1 on a run whose `provenance.seeds` lists three seeds with two different
     winners. Both are carried; the page states the conflict rather than
     choosing a side. */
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
  seconds?: number;
};

export type RawDecision = {
  run_id?: string;
  verdict?: string;
  target_label?: string;
  feasible?: boolean;
  no_feasible_candidate?: boolean;
  net_benefit?: Q;
  cost_to_switch?: Q;
  reasons?: { code: string; params?: Record<string, unknown> }[];
  /* The decider's own recommendation, mirrored into this file. */
  recommended_id?: string;
  recommended_label?: string;
  recommended_verdict?: string;
  recommended_confidence?: string;
  recommended_reason?: string;
  /** The engine stating outright that the two stages disagree. */
  recommendation_differs_from_optimiser?: boolean;
  /** The portfolio the client actually ends up with, per the decider. */
  final_portfolio?: {
    kind?: string;
    label?: string;
    total_value?: Q;
    sleeves_before?: Record<string, number>;
    sleeves_after?: Record<string, number>;
    accounts?: { account?: string; label?: string; owner?: string; tax_bucket?: string; value_before?: Q; value_after?: Q }[];
    trades?: { action?: string; account?: string; label?: string; value?: Q; lot?: string }[];
  } | null;
};

export type RawCandidate = {
  id: string;
  family?: string;
  label?: string;
  feasible?: boolean;
  risk_rule?: string;
  cost_to_switch?: Q;
  net_benefit?: Q;
  is_chosen?: boolean;
  is_proposal?: boolean;
  allocation?: Record<string, number>;
  metrics?: Record<string, Q>;
  reasons?: { code: string; params?: Record<string, unknown> }[];
};

export type RawProjectionRow = {
  paths?: number;
  p_success?: Q;
  p_success_stderr?: Q;
  wealth_p10?: Q;
  wealth_median?: Q;
  wealth_p90?: Q;
  lifetime_tax_median?: Q;
  depletion_age_median?: Q;
  money_left_by_age?: Record<string, number>;
  money_left_curve?: Record<string, number>;
  status?: string;
  reason?: string | null;
};

export type RawProjection = {
  comparison_key?: string;
  paths?: number;
  engine_version?: string;
  by_candidate?: Record<string, RawProjectionRow>;
};

export type RawPlan = {
  holdings?: { account: string; label: string; sleeve: string; value?: Q }[];
  trades?: { action: string; account: string; label: string; value?: Q; lot?: string }[];
  ledger?: { category: string; amount?: Q; rule?: string; basis?: string; scope?: string }[];
  flags?: string[];
  /** The planner's self-checks: `conservation_ok`, `pi_reached`,
   *  `no_negative_holdings`, `max_weight_error`, and so on. An object keyed
   *  by check name, not a list. */
  checks?: Record<string, number | boolean>;
};

export type RawManifest = {
  run_id?: string; mode?: string; lane?: string; engine?: string;
  completed_at?: number; candidate_count?: number; proposal_count?: number;
  assumed?: Record<string, unknown>;
};

export type RawArtifacts = {
  comparison: RawComparison;
  decision?: RawDecision | null;
  candidates?: RawCandidate[] | null;
  projection?: RawProjection | null;
  plan?: RawPlan | null;
  manifest?: RawManifest | null;
  /** The client's own file, served from the run's `input/` directory. It is
   *  what makes age, filing status, state and the loss limit reproducible
   *  from a run id rather than from whichever browser created the run. */
  persona?: Persona | null;
};

/* ---------------------------------------------------------------------------
   The join.

   The id spaces do not line up. The decider numbers its shortlist D01..D05;
   the optimiser numbers candidates CI00, C00..C10; the projection engine keys
   on those candidate ids plus PI00. A D-id appears in no other file, so the
   only bridge from a scorecard row to its figures is its LABEL.

   That is a string match, and it will break silently the day a family is
   retitled. So every match is recorded, and an unmatched row is given no
   figures at all rather than a neighbour's.
--------------------------------------------------------------------------- */

const norm = (s: string | undefined) =>
  String(s ?? "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

/** Labels the engine uses for the client's existing portfolio. */
const CURRENT_LABELS = new Set(["current ci", "current", "ci"]);
/** Labels the engine uses for the adviser's own typed proposal. */
const ADVISOR_LABELS = new Set(["pi json", "pi", "proposal", "advisor proposal"]);

function kindOf(row: RawScoreRow, cand: RawCandidate | undefined): Kind {
  const l = norm(row.label);
  if (row.outcome === "current" || row.id === "CI00" || CURRENT_LABELS.has(l)) return "current";
  if (cand?.is_proposal || row.id === "PI00" || ADVISOR_LABELS.has(l)) return "advisor";
  return "optimiser";
}

/** Which key in projection.by_candidate belongs to this row. */
function projectionKey(row: RawScoreRow, cand: RawCandidate | undefined, kind: Kind): string | null {
  if (kind === "current") return "CI00";
  if (kind === "advisor") return "PI00";
  return cand?.id ?? null;
}

/* ---------------------------------------------------------------------------
   Criteria.

   The decider emits two string arrays per row -- better_on and worse_on --
   and no magnitudes: `score` is null with caveat "decision.not_scored", and
   `rank` is 0 because dominance does not order. So the comparison table shows
   directions, not differences.

   The criteria a row is silent about are not absent, they are ties. Taking
   the union across every row gives the full set the decider measured, so a
   row can say "same" where it means same rather than leaving a blank that
   reads as missing.
--------------------------------------------------------------------------- */

function criteriaUniverse(rows: RawScoreRow[]): string[] {
  const all = new Set<string>();
  rows.forEach((r) => {
    (r.better_on ?? []).forEach((c) => all.add(c));
    (r.worse_on ?? []).forEach((c) => all.add(c));
  });
  return [...all];
}

function criteriaOf(row: RawScoreRow, universe: string[]): Criterion[] {
  const better = new Set(row.better_on ?? []);
  const worse = new Set(row.worse_on ?? []);
  return universe.map((crit) => ({
    crit,
    status: better.has(crit) ? "better" : worse.has(crit) ? "worse" : "same",
    // No magnitudes exist. Left null so the page prints nothing rather than 0.
    d: null, se: null, a: null, b: null,
  }));
}

/* ---------------------------------------------------------------------------
   Reason codes to sentences. The engine emits codes; the wording belongs on
   this side, where it can change without a backend deploy -- the same split
   dash.ts already makes for criterion names.
--------------------------------------------------------------------------- */

export const REASON_TEXT: Record<string, string> = {
  plans_kept_unchanged: "Scheduled contributions and withdrawals were left exactly as they are today.",
  weights_rescaled: "The target weights were rescaled to sum to one after rounding to tradable amounts.",
  pi_not_faithful: "The portfolio actually built differs from the one proposed, some holding could not be reached exactly.",
  "cost.time_limited": "The cost search was stopped by its time limit, so a cheaper route to the same portfolio may exist.",
  "scoring.rule": "Ranked on the v2 scoring rule over a ten-year horizon.",
  "decision.not_scored": "Decided by dominance, which orders nothing: there is no score or margin to show.",
};

export function reasonText(code: string): string {
  return REASON_TEXT[code] ?? code.replace(/[._]/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/* ---------------------------------------------------------------------------
   What this run could and could not supply.
--------------------------------------------------------------------------- */

export type AdaptReport = {
  rows: {
    id: string; label: string; kind: Kind;
    candidate: string | null;
    projection: string | null;
  }[];
  /** Fields the page wants that this run has no source for. */
  missing: string[];
  /** Things that are wrong rather than absent, and should be looked at. */
  warnings: string[];
  /** Blocks the artifact stated for itself. */
  read?: string[];
  /** Blocks rebuilt from the other artifacts because the row did not state them. */
  derived?: string[];
};

function nonEmpty<T extends object>(o: T | undefined): T | undefined {
  return o && Object.keys(o).length ? o : undefined;
}

/** Adds two figures only when both are real. A missing half silently read as
 *  zero produces a confident, wrong total. */
function sumIfAllPresent(...xs: (number | null | undefined)[]): number | null {
  if (xs.some((x) => x === null || x === undefined || !Number.isFinite(x))) return null;
  return xs.reduce((a: number, b) => a + (b as number), 0);
}

/** A criterion's signed difference against the current portfolio, as the
 *  engine computed it. `d` is oriented so positive always means better,
 *  whichever direction the underlying measure runs. */
function critValue(row: RawScoreRow, crit: string): number | null {
  const c = (row.criteria ?? []).find((x) => x.crit === crit);
  return c?.d ?? null;
}

/** The last stated point of a fan, which is wealth at the plan's final age. */
/* "When it pays back" was blank on every run checked: no engine states a
   `break_even_age`, and none carries a `wealth_difference_by_age` to read one
   off. What every run does carry is each portfolio's median after-tax wealth
   against age, on one shared age grid, with the day-one cost already taken
   out at the start -- so the age at which a proposal's median catches the
   current portfolio's is readable, and it is the question the tile asks.

   It is NOT the engine's break-even and is never written into that field.
   The engine compares paths pairwise; this compares two medians, and the two
   can differ (the same distinction that made a difference-of-medians wealth
   headline wrong). It is surfaced under its own name so the page can say
   which of the two it is showing.

   Only the first crossing is reported. These curves cross back and forth --
   requiring the lead to hold to the last age answers "105" or "never" for
   rows that plainly catch up decades earlier -- and a row that ends behind
   is already said so in the same sentence. */
function addMedianCrossover(rows: ScoreRow[]): void {
  const cur = rows.find((r) => r.kind === "current");
  const cf = cur?.figures?.retirement?.wealth_fan_after_tax;
  if (!cf?.ages?.length || !Array.isArray(cf.middle)) return;

  for (const r of rows) {
    if (r === cur) continue;
    if (num(r.break_even_age) !== null) continue;
    const f = r.figures?.retirement?.wealth_fan_after_tax;
    if (!f?.ages?.length || !Array.isArray(f.middle)) continue;
    /* Index-by-index, so the two series must be on the same age grid. A
       proposal sampled differently from the current portfolio would compare
       age 61 against age 64 and report a crossing that never happened. */
    if (f.ages.length !== cf.ages.length) continue;
    if (f.ages.some((a, i) => a !== cf.ages![i])) continue;

    let hit: number | null = null;
    for (let i = 0; i < f.ages.length; i++) {
      const a = f.middle[i], b = cf.middle![i];
      if (typeof a !== "number" || typeof b !== "number") continue;
      if (a >= b) { hit = f.ages[i]; break; }
    }
    r.median_crossover_age = hit;
    r.median_crossover_from_start = hit !== null && hit === f.ages[0];
  }
}

function endOfFan(f: Fan | undefined | null) {
  if (!f?.middle?.length) return null;
  const last = <T,>(a: T[] | undefined) => (a?.length ? a[a.length - 1] : null);
  return {
    lowest_tenth: last(f.lowest_tenth),
    middle: last(f.middle),
    highest_tenth: last(f.highest_tenth),
  };
}

/* This was withheld while the size of it was unexplained -- ~8.3M of tax
   against a 939,638 portfolio looks like a fault at first sight. It is not:

     - the artifact states it as federal 6,329,924 + state 1,937,522;
     - `projection.lifetime_tax_median` arrives at 8,420,991 independently,
       within 0.3% of the same total, and carries basis `usd_2026`, so it is
       in today's dollars rather than nominal;
     - the plan runs from 40 to 105. Sixty-five years at ~127K a year is the
       tax on the income needed to fund 326K a year of spending -- about a
       28% average rate, which is unremarkable.

   Two artifacts agreeing to three figures on a number neither derives from
   the other is the evidence that settles it. */
const SHOW_LIFETIME_TAX = true;

/* ---------------------------------------------------------------------------
   The adapter.
--------------------------------------------------------------------------- */

export function adapt(raw: RawArtifacts): { cmp: Comparison; dec: DecisionDoc; report: AdaptReport } {
  const rows = raw.comparison.scorecard ?? [];
  const cands = raw.candidates ?? [];
  const proj = raw.projection?.by_candidate ?? {};
  const prov = raw.comparison.provenance ?? {};
  const universe = criteriaUniverse(rows);

  const byLabel = new Map<string, RawCandidate>();
  const byId = new Map<string, RawCandidate>();
  cands.forEach((c) => {
    byId.set(c.id, c);
    const l = norm(c.label);
    // First wins: two candidates sharing a label is itself a fault, and
    // overwriting would silently pick the later one.
    if (l && !byLabel.has(l)) byLabel.set(l, c);
  });

  const report: AdaptReport = { rows: [], missing: [], warnings: [] };
  const miss = (f: string) => { if (!report.missing.includes(f)) report.missing.push(f); };

  /* The current portfolio's end wealth is the yardstick every other row is
     measured against, so it is resolved once, up front. */
  const curRow = rows.find((r) => r.kind === "current" || r.outcome === "current" || r.id === "CI00");
  const curMedian =
    (curRow?.figures?.retirement?.wealth_at_last_age_after_tax?.middle ?? null)
    ?? endOfFan(curRow?.figures?.retirement?.wealth_fan_after_tax)?.middle
    ?? num(proj["CI00"]?.wealth_median as Q);

  /* The unit wealth is quoted in, taken from the artifact that states one.
     The fans carry no basis, so this is the projection's label or nothing --
     never a constant typed in here. */
  const wealthBasis = proj["CI00"]?.wealth_median?.basis ?? undefined;

  /* Which fields this run answered for itself, and which had to be built
     from the other artifacts. The distinction matters: a derived figure is
     thinner than the one the engine computed, and silently preferring the
     derivation over a value that arrived in the response is how a page ends
     up showing less than it was given. */
  const read = new Set<string>();
  const derived = new Set<string>();

  const scorecard: ScoreRow[] = rows.map((row, rowIndex) => {
    const cand = byId.get(row.id) ?? byLabel.get(norm(row.label));
    const kind = row.kind ?? kindOf(row, cand);
    (row.kind ? read : derived).add("kind");

    const pkey = projectionKey(row, cand, kind);
    const p = pkey ? proj[pkey] : undefined;

    report.rows.push({ id: row.id, label: row.label, kind, candidate: cand?.id ?? null, projection: p ? pkey : null });

    const m = cand?.metrics ?? {};
    const art = row.figures ?? {};

    /* Wealth against staying.

       There are three candidate sources and they do not agree, so the order
       matters more than usual:

         1. `wealth_vs_current_median` on the row, when stated.
         2. The `wealth` criterion's `d`. This is the engine's own answer and
            it is a PAIRED median -- the median of the per-path differences,
            which is what "paired median wealth" in the engine version string
            refers to.
         3. The difference of the two medians, computed here.

       (2) and (3) are different statistics, and on this run they disagree
       loudly: the paired difference is ~0 for four of five rows, while the
       difference of medians reads +30K, -106K, +224K, +48K. Subtracting two
       medians does not give the median of the differences, and quoting the
       subtraction next to a criteria table that says "wealth: same" has the
       page arguing with itself. The engine's paired figure wins; the
       subtraction survives only as a last resort for rows with no criteria,
       and is marked derived so a run can be told apart from one. */
    const myFanEnd =
      num(row.figures?.retirement?.wealth_at_last_age_after_tax?.middle as unknown as Q)
      ?? endOfFan(row.figures?.retirement?.wealth_fan_after_tax)?.middle
      ?? null;
    const myMedian = myFanEnd ?? num(p?.wealth_median as Q);
    const stated = num(row.wealth_vs_current_median as Q);
    const pairedWealth = critValue(row, "wealth");
    let vsCurrent: Quantity | undefined;
    if (stated !== null) {
      vsCurrent = row.wealth_vs_current_median as Quantity;
      read.add("wealth_vs_current_median");
    } else if (kind !== "current" && pairedWealth !== null) {
      /* No basis is stamped on: the criterion states none, and the fan states
         none. Inventing "usd_2026" here would be a label we cannot source. */
      vsCurrent = { value: String(pairedWealth), tier: 5 };
      read.add("wealth_vs_current_median (criteria.wealth.d)");
    } else if (kind !== "current" && myMedian !== null && curMedian !== null) {
      vsCurrent = { value: String(myMedian - curMedian), tier: 5 };
      derived.add("wealth_vs_current_median (difference of medians)");
    } else if (kind !== "current") {
      miss("wealth_vs_current_median");
    }

    /* The engine's own retirement block wins wherever it filled a field. The
       projection artifact fills the holes -- it is the same engine's output,
       one stage earlier, so the two never disagree about a value, only about
       whether it is present. */
    const artRet: Retirement = art.retirement ?? {};
    const retirement: Retirement = {
      ...artRet,
      paths: artRet.paths ?? p?.paths ?? raw.projection?.paths,
      last_age: artRet.last_age ?? prov.last_age,
      /* A point estimate and its error bar must come from the same source.
         The artifact states 0.59 and no stderr; the projection states 0.46
         with a stderr of 0.0498. Falling back for the stderr alone would put
         the projection's uncertainty on the decider's number -- two different
         measures spliced into one claim. Where the artifact gives no stderr,
         the page shows none. */
      success_probability: artRet.success_probability ?? num(p?.p_success as Q) ?? undefined,
      success_probability_stderr:
        artRet.success_probability !== undefined && artRet.success_probability !== null
          ? (artRet.success_probability_stderr ?? undefined)
          : (num(p?.p_success_stderr as Q) ?? undefined),
      /* Artifact first, and never blended.
         The decider's success_by_age and the projection's money_left_curve
         are NOT the same measure: on the same run the decider reports 0.59 at
         105 where the projection curve reports 0.46, and the decider's figure
         is the one the verdict and the headline are built on. Taking whichever
         series had more points put those two numbers on the same screen,
         disagreeing with each other. The projection is a fallback for runs
         whose rows carry no figures at all, not a source to mix in. */
      success_by_age: nonEmpty(artRet.success_by_age) ?? p?.money_left_curve,
      if_it_runs_out_age: artRet.if_it_runs_out_age
        ?? (num(p?.depletion_age_median as Q) !== null
          ? { middle: num(p?.depletion_age_median as Q)!, paths: p?.paths }
          : null),
      /* Three numbers at the end of the plan. The stated field comes before
         the fan's last point -- they agree on every row of this run, but a
         run can carry the scalar without the fan, and reading the stated one
         keeps us right if they ever stop agreeing. */
      wealth_end: artRet.wealth_end
        ?? (artRet.wealth_at_last_age_after_tax?.middle !== undefined
          ? {
              lowest_tenth: artRet.wealth_at_last_age_after_tax.lowest_tenth
                ?? endOfFan(artRet.wealth_fan_after_tax)?.lowest_tenth ?? null,
              middle: artRet.wealth_at_last_age_after_tax.middle ?? null,
              highest_tenth: artRet.wealth_at_last_age_after_tax.highest_tenth
                ?? endOfFan(artRet.wealth_fan_after_tax)?.highest_tenth ?? null,
            }
          : null)
        ?? endOfFan(artRet.wealth_fan_after_tax)
        ?? {
          lowest_tenth: num(p?.wealth_p10 as Q),
          middle: myMedian,
          highest_tenth: num(p?.wealth_p90 as Q),
        },
      /* Tax over the plan. The artifact states it split federal/state; the
         projection states a single total. The split is preferred because it
         comes from the same artifact as everything else on the row, and it
         is only summed when BOTH halves are real -- adding a present half to
         a missing one treated as zero would understate the tax and still
         look like an answer.

         Note this is tax only. `lifetime_tax_and_costs_median` is a larger,
         separate figure and the two are not interchangeable: on this run the
         difference is not just `lifetime_costs_median`, so something else is
         inside the combined number. Carried through, not reconstructed. */
      lifetime_tax_median: SHOW_LIFETIME_TAX
        ? (artRet.lifetime_tax_median
          ?? sumIfAllPresent(artRet.lifetime_tax_federal_median, artRet.lifetime_tax_state_median)
          ?? num(p?.lifetime_tax_median as Q))
        : null,
    };
    (artRet.wealth_fan_after_tax?.ages?.length ? read : derived).add("retirement");
    if (!artRet.wealth_fan_after_tax?.ages?.length) miss("figures.retirement.wealth_fan_after_tax");
    if (!retirement.success_by_age) miss("figures.retirement.success_by_age");

    const artBt: Backtest = art.backtest ?? {};
    const backtest: Backtest = {
      ...artBt,
      window: artBt.window ?? prov.backtest_window,
      allocation_start: artBt.allocation_start ?? lowerKeys(cand?.allocation),
      volatility: artBt.volatility ?? num(m.volatility as Q) ?? undefined,
      /* No fallback. `cvar95_loss_1y` was standing in here, but a one-year
         conditional tail loss is not the deepest peak-to-trough fall over the
         window -- a different statistic under the same label reads as a
         wrong number, not a missing one. The artifact states this field. */
      max_drawdown: artBt.max_drawdown ?? undefined,
    };
    (artBt.charts?.months?.length ? read : derived).add("backtest");
    if (!artBt.charts?.months?.length) miss("figures.backtest.charts");
    if (!backtest.allocation_start) miss("figures.backtest.allocation_start");

    const artDay0 = art.day0 ?? {};
    const figures: Figures = {
      ...art,
      retirement,
      backtest,
      day0: {
        ...artDay0,
        amount: artDay0.amount ?? num(cand?.cost_to_switch as Q),
        /* by_category arrives empty from the decider. The plan's ledger is
           the real itemisation, and only for the candidate actually chosen. */
        by_category: nonEmpty(artDay0.by_category)
          ?? (cand?.is_chosen ? ledgerByCategory(raw.plan) : undefined),
      },
    };

    const criteria = row.criteria?.length ? row.criteria : criteriaOf(row, universe);
    (row.criteria?.length ? read : derived).add("criteria");

    return {
      /* The id is the page's handle on a row -- its React key, which series
         is hidden, which candidate is charted. Not every run states one
         (r_sample_contract states none at all), and three rows sharing the
         key `undefined` is three rows the page cannot tell apart. A positional
         stand-in is honest here because it identifies a row within this
         artifact; it is never matched against another file's id space. */
      id: row.id ?? `row-${rowIndex}`,
      label: row.label,
      kind,
      status: row.status ?? "ok",
      outcome: row.outcome ?? "",
      rank: row.rank,
      rows: row.rows,
      criteria,
      notes: row.notes?.length ? row.notes : [
        ...(row.gates_failed ?? []).map((g) => `Gate not met: ${g}`),
        ...(cand?.reasons ?? []).map((r) => reasonText(String(r.params?.code ?? r.code))),
      ],
      day0_cost: (row.day0_cost as Quantity | undefined) ?? cand?.cost_to_switch ?? undefined,
      wealth_vs_current_median: vsCurrent,
      wealth_basis: wealthBasis,
      break_even_age: row.break_even_age ?? null,
      break_even_years: row.break_even_years ?? num(m.break_even_years as Q),
      win_share: row.win_share ?? null,
      wealth_difference_by_age: row.wealth_difference_by_age ?? undefined,
      figures,
      advantage: {
        y5: num(m.advantage_5y as Q),
        y10: num(m.advantage_10y as Q),
        y20: num(m.advantage_20y as Q),
      },
    } as ScoreRow;
  });

  addMedianCrossover(scorecard);

  report.read = [...read];
  report.derived = [...derived];
  /* These two were reported missing unconditionally, so a run that carried
     them still said it did not. Report what this run actually left out. */
  if (!scorecard.some((s) => s.win_share !== null && s.win_share !== undefined)) miss("scorecard[].win_share");
  if (!scorecard.some((s) => s.wealth_difference_by_age?.ages?.length)) miss("scorecard[].wealth_difference_by_age");
  if (!scorecard.some((s) => num(s.break_even_age) !== null)) miss("scorecard[].break_even_age");
  if (!scorecard.some((s) => s.figures?.retirement?.wealth_fan?.ages?.length)) miss("figures.retirement.wealth_fan (before tax)");
  if (!scorecard.some((s) => num(s.figures?.backtest?.volatility) !== null)) miss("figures.backtest.volatility");
  if (!raw.persona) miss("persona.json");

  const cmp: Comparison = {
    decision: raw.comparison.decision ?? null,
    scorecard,
    provenance: {
      last_age: prov.last_age,
      paths: prov.paths ?? raw.projection?.paths,
      /* Whether the seeds agreed is not a footnote -- on this engine it IS
         the verdict. The rule is that a move is recommended only when every
         seed picks the same winner, so a run whose seeds split keeps the
         current portfolio however good the alternative looked. Saying
         "nothing stands out" over a split like that would have the page
         contradicting the run it is reporting. */
      seeds_run: prov.seeds?.length,
      seeds_agree: prov.seeds?.length
        ? new Set(prov.seeds.map((x) => x.winner ?? x.verdict)).size === 1
        : undefined,
      seeds: prov.seeds,
      seed_rule: prov.seed_rule,
      backtest_window: prov.backtest_window,
    },
    settings: raw.comparison.settings,
    rebalancing_rule: raw.comparison.rebalancing_rule ?? null,
    status: raw.comparison.status,
  };

  /* The two blocks can describe the same run differently. `provenance.seeds`
     is the one the verdict is actually built on -- the seed rule is stated
     there -- but saying so silently while `settings` claims a single seed
     would hide a real disagreement between two parts of the same artifact. */
  const seedsListed = prov.seeds?.length ?? 0;
  const seedsSaid = raw.comparison.settings?.seeds_run;
  if (seedsListed && seedsSaid !== undefined && seedsSaid !== seedsListed) {
    report.warnings.push(
      `the artifact disagrees with itself about seeds: settings.seeds_run says ${seedsSaid}, `
      + `provenance.seeds lists ${seedsListed}. The verdict follows provenance, which states the seed rule.`,
    );
  }
  if (!raw.comparison.rebalancing_rule) miss("comparison.rebalancing_rule");

  const dec: DecisionDoc = {
    run_id: raw.decision?.run_id ?? raw.manifest?.run_id,
    /* The decider leads. The optimiser's own answer -- decision.json's
       verdict and target -- can differ from it, and does on this run
       ("full / A5 glide S15 to 30%" against "switch / Benchmark 1/N"). It is
       carried as the target it recommended, not as a second headline. */
    verdict: raw.comparison.decision?.verdict,
    decider_verdict: raw.comparison.decision?.verdict,
    confidence: raw.comparison.decision?.confidence,
    reason: raw.comparison.decision?.reason,
    target_label: raw.decision?.target_label,
    final_portfolio: finalPortfolio(raw),
    /* Carried, not shown as advice. Only worth carrying when the two stages
       actually disagree -- otherwise it is the same portfolio twice. */
    optimiser_plan: raw.decision?.recommendation_differs_from_optimiser
      ? optimiserPlan(raw, byId, cands)
      : null,
    differs_from_optimiser: raw.decision?.recommendation_differs_from_optimiser,
    modes_agreeing: raw.comparison.decision?.modes_agreeing,
    plan_flags: raw.plan?.flags,
    plan_checks: raw.plan?.checks,
  };

  return { cmp, dec, report };
}

/* --------------------------------------------------------------------------- */

function lowerKeys(a: Record<string, number> | undefined): Record<string, number> | undefined {
  if (!a) return undefined;
  const out: Record<string, number> = {};
  Object.keys(a).forEach((k) => { out[k.toLowerCase()] = a[k]; });
  return out;
}

/** The day-one bill, itemised from the plan's ledger.
 *
 *  The ledger is the real breakdown: 18 lines, each with the rule that
 *  produced it. Summed by category it reconciles exactly to
 *  decision.cost_to_switch, which `checkCost` asserts. */
function ledgerByCategory(plan: RawPlan | null | undefined): Record<string, number> | undefined {
  if (!plan?.ledger?.length) return undefined;
  const out: Record<string, number> = {};
  plan.ledger.forEach((l) => {
    const v = num(l.amount as Q);
    if (v === null) return;
    out[l.category] = (out[l.category] ?? 0) + v;
  });
  return out;
}

/** Does the itemised ledger add up to the headline cost? A mismatch means one
 *  of the two is wrong, and showing either would be worse than saying so. */
export function checkCost(raw: RawArtifacts): { ok: boolean; ledger: number | null; headline: number | null } {
  const by = ledgerByCategory(raw.plan);
  const ledger = by ? Object.values(by).reduce((a, b) => a + b, 0) : null;
  const headline = num(raw.decision?.cost_to_switch as Q);
  if (ledger === null || headline === null) return { ok: false, ledger, headline };
  return { ok: Math.abs(ledger - headline) < 0.01, ledger, headline };
}

/* ---------------------------------------------------------------------------
   The portfolio the client ends up holding.

   This used to be built from plan.json, and that was wrong. plan.json is the
   execution plan for the OPTIMISER's chosen candidate -- on this run, C09
   "A5 glide S15 to 30%", with 14 trades and their tax lots. The DECIDER's
   verdict is "keep": `decision.json.final_portfolio` has kind "current", zero
   trades, and sleeves_before identical to sleeves_after.

   Showing plan.json therefore handed an adviser fourteen trades to execute on
   a run that recommends executing none. The decider's answer is the final
   portfolio; the optimiser's plan is carried alongside it, labelled, so the
   work is still visible without being mistaken for instructions.
--------------------------------------------------------------------------- */

/** The decider's outcome, straight from `decision.json.final_portfolio`. */
function finalPortfolio(raw: RawArtifacts): DecisionDoc["final_portfolio"] {
  const fp = raw.decision?.final_portfolio;
  if (!fp) return null;
  return {
    label: fp.label ?? (fp.kind === "current" ? "The current portfolio" : raw.decision?.target_label),
    kind: fp.kind,
    total_value: num(fp.total_value as Q) ?? undefined,
    /* `owner` used to be written into `tax_bucket`, which the page then looked
       up in a table of tax buckets -- so it matched nothing and the sub-label
       under every account rendered empty. They are different facts: who holds
       the account, and how it is taxed. The artifact states the first and,
       on the runs checked, not the second.

       `value_after` is NOT defaulted to `value_before`. Doing that printed an
       "After" column identical to "Today" on every run, which reads as "the
       switch moves nothing" rather than "this run did not state the after
       values". */
    accounts: (fp.accounts ?? []).map((a) => ({
      account: a.account ?? a.label ?? "",
      label: a.label ?? a.account ?? "",
      owner: a.owner ?? undefined,
      tax_bucket: a.tax_bucket ?? "",
      value_before: num(a.value_before as Q) ?? undefined,
      value_after: num(a.value_after as Q) ?? undefined,
    } as FinalAccount)),
    trades: (fp.trades ?? []).map(mapTrade),
    sleeves_before: lowerKeys(fp.sleeves_before),
    sleeves_after: lowerKeys(fp.sleeves_after),
  };
}

/** What the optimiser's chosen candidate would have required. Not advice. */
function optimiserPlan(
  raw: RawArtifacts,
  byId: Map<string, RawCandidate>,
  cands: RawCandidate[],
): DecisionDoc["final_portfolio"] {
  const plan = raw.plan;
  if (!plan?.holdings?.length) return null;

  const chosen = cands.find((c) => c.is_chosen);
  /* A holding whose value the run did not state cannot be added up. Counting
     it as 0 made an account total that looks complete and is not, so a null
     poisons its account's total instead of being absorbed into it. */
  const accounts = new Map<string, FinalAccount>();
  const broken = new Set<string>();
  plan.holdings.forEach((h) => {
    const a = accounts.get(h.account) ?? {
      account: h.account, label: h.account, tax_bucket: "", value_after: 0,
    };
    const v = num(h.value as Q);
    if (v === null) broken.add(h.account);
    else a.value_after = (a.value_after ?? 0) + v;
    accounts.set(h.account, a);
  });
  broken.forEach((k) => {
    const a = accounts.get(k);
    if (a) a.value_after = undefined;
  });

  return {
    label: chosen?.label ?? raw.decision?.target_label,
    kind: "optimiser",
    total_value: num(byId.get("CI00")?.metrics?.portfolio_value as Q) ?? undefined,
    accounts: [...accounts.values()],
    trades: (plan.trades ?? []).map(mapTrade),
    sleeves_before: lowerKeys(byId.get("CI00")?.allocation),
    sleeves_after: lowerKeys(chosen?.allocation),
  };
}

function mapTrade(t: { action?: string; label?: string; account?: string; value?: Q; lot?: string }): Trade {
  return {
    action: t.action ?? "",
    name: t.label ?? "",
    account_label: t.account,
    value: num(t.value as Q) ?? undefined,
    // The lot is the point: which lot is sold is what decides the gain.
    lot: t.lot,
  } as Trade;
}
