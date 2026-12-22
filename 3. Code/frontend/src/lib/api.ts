import type { Draft } from "./store";
import type { CiAccount } from "./ci-store";
import type { Proposal } from "./pi-store";

/**
 * Empty string in production: FastAPI serves this build from its own origin,
 * so requests are same-origin and need no CORS. In development, point this at
 * the Python server (see .env.local.example).
 */
const BASE = process.env.NEXT_PUBLIC_API_URL ?? "";

/**
 * The sample dashboard's run id.
 *
 * `/analysis-example` shows a finished analysis to someone who has not run
 * one -- the landing page's "See a sample" used to point at `/analysis`,
 * which without a `?run=` id can only say "No run selected", and with the API
 * down cannot say anything at all. So the artifacts of one real run are
 * committed under `public/sample/` and served as static files.
 *
 * The id is intercepted here rather than in the dashboard: every artifact
 * read in the app goes through `getArtifact`, so the sample reaches the page
 * by the same path a live run does -- same adapter, same guards, same "not
 * available" wherever the engine could not compute something. A sample that
 * took a shortcut around the adapter would be a drawing of the dashboard
 * rather than the dashboard.
 */
export const SAMPLE_RUN = "sample";

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly params: Record<string, unknown> = {},
    /** The HTTP status, kept because the code alone does not separate the two
     *  reasons an artifact is unreadable. The server answers 409
     *  `run_not_complete` while the engines are still working and 404
     *  `not_found` for a run or a file that will never arrive -- one is worth
     *  waiting for and the other is not, and both used to arrive here as the
     *  same thrown error. 0 means the request never got a reply at all. */
    readonly status = 0,
  ) {
    super(message);
  }
}

async function json<T>(res: Response): Promise<T> {
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    // One envelope everywhere: {error:{code,message,params}}. We branch on the
    // code and write the sentence ourselves.
    const e = (body as { error?: { code: string; message: string; params?: Record<string, unknown> } } | null)?.error;
    throw new ApiError(
      e?.code ?? "http_error",
      e?.message ?? `${res.status} ${res.statusText}`,
      e?.params ?? {},
      res.status,
    );
  }
  return body as T;
}

/* ---------------------------------------------------------------------------
   Three speeds. The screens map onto them exactly, so don't collapse them
   into one call -- the first two must stay instant.
--------------------------------------------------------------------------- */

export type RunStatus = "queued" | "running" | "complete" | "failed";

/** One line of the engine's own log: what happened, when. */
export type LogLine = {
  t: number;
  event: "queued" | "started" | "stage" | "candidates" | "complete" | "failed" | "cancelled" | string;
  stage?: string;
  done?: number;
  total?: number;
  eta_s?: number;
  elapsed_s?: number;
  count?: number;
  verdict?: string;
  engine?: string;
  estimated?: boolean;
  [k: string]: unknown;
};

/** One stage of the three-stage pipeline, as the server reports it. */
export type PipelineStage = {
  name: "optimiser" | "projection" | "decision";
  label: string;
  status: string;
  /** No longer able to change. A disabled stage is terminal as "skipped". */
  terminal: boolean;
  started_at: number | null;
  finished_at: number | null;
  seconds: number | null;
  done: number | null;
  total: number | null;
  detail: string;
};

export type RunState = {
  run_id: string;
  status: RunStatus;
  /** `status` is the OPTIMISER's status only -- a run reads "complete" with
   *  two stages still to go. `pipeline` is how far the whole thing got. */
  pipeline: PipelineStage[];
  pipeline_done: boolean;
  stage: string;
  done: number;
  total: number;
  /** True when the stage is inferred from elapsed time, not reported by the engine. */
  estimated: boolean;
  eta_s: number | null;
  elapsed_s: number | null;
  engine: { name: string; version: string } | null;
  error: { code: string; reason?: { code: string } } | null;
  log: LogLine[];
  log_total: number;
};

/** Starts the pipeline. Returns at once with an id -- the run itself takes minutes. */
export async function startRun(input: {
  persona: Draft | Record<string, unknown>;
  accounts: CiAccount[];
  /** A full CI record when one was uploaded and not edited (WEB-05). */
  ci?: Record<string, unknown>;
  /** The WIRE shape, not the store's `Proposal`: a proposal travels as its
   *  uploaded record when it has one and was not edited, and as the table's
   *  accounts otherwise. The server applies the same rule to `ci` above. */
  proposals: {
    label: string;
    accounts: CiAccount[];
    record?: Record<string, unknown>;
  }[];
  mode?: "full" | "quick";
  /** Money held outside this review, from the uploaded record's
   *  `wealth_reconciliation.excluded_value`. The server cannot derive it from
   *  `accounts` -- that is what makes it excluded -- and without it the record
   *  it rebuilds is out by exactly this much, so the engine refuses the whole
   *  portfolio: "total value plus excluded value does not match the persona's
   *  investable wealth within the tolerance". */
  excluded_value?: number | string | null;
  /** Which of the persona's two spending figures the engine is to act on
   *  (RE-172). The schema requires both numbers, so neither can be omitted
   *  or nulled -- this says which one is read. `withdrawal_rate` spends
   *  `rate x wealth` and only reports the yearly amount; `income_need`
   *  spends the yearly amount and never reads the rate. It mirrors the
   *  spending question the advisor answered on the client form, and without
   *  it that answer was lost here and the engine's own default applied. */
  spending_mode?: "withdrawal_rate" | "income_need";
}): Promise<{ run_id: string; status: RunStatus; cached: boolean }> {
  const res = await fetch(`${BASE}/v1/runs`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ mode: "full", ...input }),
  });
  return json(res);
}

/**
 * Status plus the log. `since` is how many lines we already hold, so each poll
 * carries only what is new rather than the whole history every time.
 */
export async function getRun(runId: string, since = 0): Promise<RunState> {
  return json<RunState>(await fetch(`${BASE}/v1/runs/${runId}?since=${since}`));
}

export async function cancelRun(runId: string): Promise<void> {
  await fetch(`${BASE}/v1/runs/${runId}`, { method: "DELETE" }).catch(() => null);
}

/** Artifacts are immutable and content-addressed, so they cache forever.
 *
 *  `signal` lets a caller drop a read it no longer wants -- the analysis page
 *  starts eight of these at once, and changing `?run=` mid-flight used to
 *  leave all eight running with only a boolean to ignore their answers. */
export async function getArtifact<T>(runId: string, name: string, signal?: AbortSignal): Promise<T> {
  if (runId === SAMPLE_RUN) {
    const res = await fetch(`/sample/${name}`, { signal });
    if (!res.ok) throw new ApiError("not_found", `sample ${name} missing`, {}, res.status);
    return res.json() as Promise<T>;
  }
  return json<T>(await fetch(`${BASE}/v1/runs/${runId}/artifact/${name}`, { signal }));
}

/**
 * Poll until the run ends, handing back every new log line as it appears.
 * Returns a function that stops the poll.
 *
 * The interval is a deliberate 1.2s: the engine's own stages are seconds to
 * minutes apart, so polling faster would only add requests, not information.
 */
export function pollRun(
  runId: string,
  onUpdate: (state: RunState, fresh: LogLine[]) => void,
  onDone: (state: RunState) => void,
  intervalMs = 1200,
  /** Wait for all three stages, not just the optimiser. The optimiser is
   *  ~a third of the pipeline; stopping there reports a finished run while
   *  the projection and the comparison are still being computed. */
  untilPipelineDone = false,
): () => void {
  let seen = 0;
  let stopped = false;
  let misses = 0;

  const tick = async () => {
    if (stopped) return;
    try {
      const state = await getRun(runId, seen);
      seen = state.log_total;
      misses = 0;
      onUpdate(state, state.log);
      const finished = untilPipelineDone
        ? state.pipeline_done
        : state.status === "complete" || state.status === "failed";
      if (finished) {
        stopped = true;
        onDone(state);
        return;
      }
    } catch {
      // A dropped poll is normal; a server that is gone is not. Give up rather
      // than spin forever on a dead endpoint.
      if (++misses >= 10) {
        stopped = true;
        onDone({
          run_id: runId, status: "failed", pipeline: [], pipeline_done: true,
          stage: "", done: 0, total: 1,
          estimated: true, eta_s: null, elapsed_s: null, engine: null,
          error: { code: "unreachable" }, log: [], log_total: seen,
        });
        return;
      }
    }
    setTimeout(tick, intervalMs);
  };

  tick();
  return () => {
    stopped = true;
  };
}

/* ---------------------------------------------------------------------------
   What a finished run holds.
--------------------------------------------------------------------------- */

export type Quantity = {
  value: string | null;      // a decimal STRING, or null meaning "not computable"
  basis?: string | null;
  tier?: number | null;
  caveat?: string | null;
};

export type Candidate = {
  id: string;
  family: string;
  label: string;
  feasible: boolean;
  risk_rule: "pass" | "fail" | null;
  cost_to_switch: Quantity;
  net_benefit: Quantity;
  p_success: string | null;
  delta_pts: string | null;
  volatility: string | null;
  is_chosen: boolean;
  is_proposal: boolean;
  /** Share of the portfolio by sleeve, fractions summing to 1. */
  allocation: Record<string, number>;
  metrics: Record<string, Quantity>;
  reasons: { code: string; params?: Record<string, unknown> }[];
};

/** How to reach the recommendation, and what each line of the bill is for. */
export type Plan = {
  holdings: { account: string; label: string; sleeve: string | null; value: Quantity }[];
  trades: {
    action: "sell" | "buy";
    account: string;
    label: string;
    value: Quantity;
    /** Set when the engine chose a specific tax lot -- which lot is sold
     *  decides the gain, so it is shown rather than summed away. */
    lot: string | null;
  }[];
  ledger: {
    category: string;
    amount: Quantity;
    rule: string | null;
    basis: string | null;
    scope: string | null;
  }[];
  flags: string[];
  checks: Record<string, boolean | number | string>;
};

/** What one candidate holds, and the trades that reach it. Fetched beside the
 *  candidate list and read only when a row is opened. */
export type Portfolio = {
  holdings: { account: string; label: string; sleeve: string | null; value: Quantity }[];
  trades: {
    action: "sell" | "buy";
    account: string;
    label: string;
    value: Quantity;
    lot: string | null;
  }[];
};

/* ---------------------------------------------------------------------------
   Projections: what becomes of a portfolio over the client's life.

   Its own service, not a stage of a run -- so the portfolio step can ask
   "will this last?" before anyone has proposed an alternative.
--------------------------------------------------------------------------- */

export type Projection = {
  paths: number;
  /** 1 - the share of simulated paths where the money ran short. */
  p_success: Quantity;
  /** At p = 0 or 1 this is a one-sided bound (rule of three), not a standard
   *  error -- the caveat says which, and the page must not print "+/-" for it. */
  p_success_stderr: Quantity;
  wealth_p10: Quantity;
  wealth_median: Quantity;
  wealth_p90: Quantity;
  lifetime_tax_median: Quantity;
  /** Absent when no path ever ran out: "never" is not an age. */
  depletion_age_median: Quantity;
  money_left_by_age: Record<string, number>;
  /** {age: share of paths still holding money}, every projected age. The age
   *  where this starts to fall IS the answer to "how long will it last". */
  money_left_curve: Record<string, number>;
  /** Money by age, not the chance of having some: the tenth, the middle and
   *  the ninetieth of every simulated path at each age. `n` is how many paths
   *  stood behind that age. Absent on runs projected before it was carried. */
  wealth_by_age?: {
    ages: number[];
    p10: number[];
    p50: number[];
    p90: number[];
    n: number[];
  };
  status: "ok" | "skipped" | "failed";
  reason: { code: string; params?: Record<string, unknown> } | null;
};

export type ProjectionSet = {
  comparison_key: string;
  paths: number;
  engine_version: string;
  by_candidate: Record<string, Projection>;
  status: "ok" | "partial" | "unavailable";
  reasons: { code: string; params?: Record<string, unknown> }[];
  seconds: number;
};

export type ProjectionRun = {
  projection_id: string;
  status: string;      // queued | claimed | running | ok | partial | unavailable | failed
  done: number;
  total: number;
  paths: number | null;
  portfolios: number | null;
  error: { code: string; reason?: { code: string } } | null;
};

/** Project one portfolio. Returns at once with an id; the work is minutes. */
export async function startProjection(input: {
  persona: Draft | Record<string, unknown>;
  accounts: CiAccount[];
  /** The whole uploaded record. Preferred over `accounts`: sent whole,
   *  nothing is rebuilt server-side, so nothing can be lost. */
  ci?: Record<string, unknown>;
  paths?: number;
  /** Money held outside this review, from the uploaded record's
   *  `wealth_reconciliation.excluded_value`. The server cannot derive it from
   *  `accounts` -- that is what makes it excluded -- and without it the record
   *  it rebuilds is out by exactly this much, so the engine refuses the whole
   *  portfolio: "total value plus excluded value does not match the persona's
   *  investable wealth within the tolerance". */
  excluded_value?: number | string | null;
}): Promise<{ projection_id: string; status: string; cached: boolean }> {
  const res = await fetch(`${BASE}/v1/projections`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(input),
  });
  return json(res);
}

export async function getProjection(id: string): Promise<ProjectionRun> {
  return json<ProjectionRun>(await fetch(`${BASE}/v1/projections/${id}`));
}

export async function getProjectionResult(id: string): Promise<ProjectionSet> {
  return json<ProjectionSet>(
    await fetch(`${BASE}/v1/projections/${id}/artifact/projection.json`));
}

/**
 * Poll until it finishes. Same 1.2s cadence and give-up rule as `pollRun`:
 * a dropped poll is normal, a server that has gone is not.
 */
export function pollProjection(
  id: string,
  onUpdate: (s: ProjectionRun) => void,
  onDone: (s: ProjectionRun) => void,
  intervalMs = 1500,
): () => void {
  let stopped = false;
  let misses = 0;
  const tick = async () => {
    if (stopped) return;
    try {
      const s = await getProjection(id);
      misses = 0;
      onUpdate(s);
      if (["ok", "partial", "unavailable", "failed"].includes(s.status)) {
        stopped = true;
        onDone(s);
        return;
      }
    } catch {
      if (++misses >= 10) {
        stopped = true;
        onDone({ projection_id: id, status: "failed", done: 0, total: 0,
                 paths: null, portfolios: null,
                 error: { code: "unreachable" } });
        return;
      }
    }
    setTimeout(tick, intervalMs);
  };
  tick();
  return () => { stopped = true; };
}

/* ---------------------------------------------------------------------------
   The decision: which portfolio, and how sure.

   A different claim from everything else on the page. The optimiser argues
   "move or don't, by this much money"; this argues "this one, with this
   confidence", weighing suitability and downside alongside wealth. So it has
   its own vocabulary -- keep/switch and a named winner, not retain/partial/full.
--------------------------------------------------------------------------- */

export type Scorecard = {
  id: string;
  label: string;
  score: Quantity;
  eligible: boolean;
  rank: number;
  /** Why a candidate is out. Shown rather than dropped: an absent row reads
   *  as an oversight, a failed gate reads as a judgement. */
  gates_failed: { code: string; params?: Record<string, unknown> }[];
  status: string;
  reason: { code: string; params?: Record<string, unknown> } | null;
  /** Dominance mode does not score. It compares each proposal with the
   *  current portfolio criterion by criterion, so `score` is null and the
   *  reading lives here instead: "dominates" | "dominated" | "trade_off",
   *  or "current" for the portfolio being compared against. Empty under a
   *  weighted mode, where `score` carries the answer. */
  outcome: string;
  better_on: string[];
  worse_on: string[];
  sentence: string;
  /** The criteria themselves, with the two numbers that let a reader check
   *  the call: how large the difference was, and how noisy. "Better on
   *  funded" by 2.0 points with a standard error of 1.4 has barely cleared
   *  the line; by 2.0 with an error of 0.2 has not, and on the page those
   *  were indistinguishable. `difference` is the proposal minus the current
   *  portfolio, signed so that positive is always better for the client. */
  rows: CriterionRow[];
};

export type CriterionRow = {
  crit: string;
  status: string;             // better | worse | same
  difference: Quantity;       // basis "fraction" or a money basis
  standard_error: Quantity;
  current: Quantity | null;
  proposal: Quantity | null;
  n: number | null;
  paired_by: string;
  /** Anything else the criterion reported -- the curve's worst_age,
   *  best_age, ages_worse, ages_better -- kept rather than dropped. */
  detail: Record<string, unknown>;
};

export type ComparisonDecision = {
  verdict: string;            // the engine's own word: keep | switch
  winner_id: string;
  winner_label: string;
  margin: Quantity;           // points clear of the decision line
  hurdle: Quantity;           // how much better a move must be to be worth it
  reason: string;             // the engine's sentence, with the scores in it
  mode: string;
  /** Each mode decides independently; their agreement IS the confidence, so
   *  all three are carried and a dissent is shown, not averaged away. */
  per_mode: Record<string, string>;
  confidence: string;         // HIGH | MEDIUM | LOW
  modes_agreeing: string;     // e.g. "2 of 3"
  clearance_points: Quantity;
};

export type Comparison = {
  decision: ComparisonDecision | null;
  scorecard: Scorecard[];
  status: "ok" | "partial" | "unavailable";
  engine_version: string;
  /** Which engines produced these numbers. On this page the back-test and
   *  projection come from one tax engine and the Day-0 cost from another, and
   *  a reader has to be able to tell them apart. */
  provenance: {
    engine?: string;
    tax_provider?: string;
    tax_by_engine?: number | null;
    tax_by_fallback?: number | null;
    backtest_window?: { start?: string; end?: string; months?: number };
    paths?: number | null;
    last_age?: number | null;
    mode?: string;
  };
  reasons: { code: string; params?: Record<string, unknown> }[];
  seconds: number;
};

export type Decision = {
  run_id: string;
  verdict: "retain" | "partial" | "full" | null;
  target_label: string | null;
  feasible: boolean;
  no_feasible_candidate: boolean;
  p_success_current: string | null;
  p_success_recommended: string | null;
  delta_pts: string | null;
  standard_errors: string | null;
  net_benefit: Quantity | null;
  cost_to_switch: Quantity | null;
  reasons: { code: string; params?: Record<string, unknown> }[];

  /* Everything above describes the OPTIMISER's pick: this file is written by
     the optimiser stage, before the decider has run. The fields below are
     added afterwards, when the decider has an answer, and name what is
     actually recommended. They are absent on runs written before this
     existed and on runs where the decision stage never finished, so every
     reader must tolerate undefined. */
  recommended_id?: string | null;
  recommended_label?: string | null;
  recommended_verdict?: string | null;
  recommended_source?: "decider" | null;
  recommended_reason?: string | null;
  recommended_confidence?: string | null;
  /** True when the two stages picked different portfolios -- compared by
   *  substance, not by label, since each stage spells "keep" its own way.
   *  When true, the optimiser's money figures must not be shown under the
   *  decider's headline. */
  recommendation_differs_from_optimiser?: boolean;
  recommended_better_on?: string[];
  recommended_worse_on?: string[];
};

export type Manifest = {
  /** WEB-07. Every leaf the server had to invent because the form does not
   *  collect it and the schema will not take a null. Grouped by document. */
  assumed?: { persona?: string[]; ci?: string[] };
  run_id: string;
  mode: string;
  lane: string;
  engine: string;
  data_version: string;
  candidate_count: number;
  proposal_count: number;
  seconds: number;
};


/* ── back-test lane ──────────────────────────────────────────────────────
   Its own endpoint because the problem statement asks for back-testing in
   its own right, over configurable periods. The comparison engine runs one
   internally on a single fixed window and the decision adapter keeps two of
   its sixty fields, so nothing reached a screen.
------------------------------------------------------------------------- */

/** One portfolio over one period. Every figure is net of fees, costs and tax
 *  unless its name says gross. `null` where the engine could not compute. */
export type BacktestMetrics = {
  status: string;
  error?: string | null;
  window?: [string, string] | string[];
  cagr_gross?: number | null;
  cagr_net_fees?: number | null;
  cagr_net_tax?: number | null;
  after_tax_cagr_real?: number | null;
  volatility?: number | null;
  max_drawdown?: number | null;
  months_to_recover?: number | null;
  worst_12m?: number | null;
  best_12m?: number | null;
  sharpe?: number | null;
  sortino?: number | null;
  fee_and_cost_drag?: number | null;
  tax_drag?: number | null;
  end_value_after_tax?: number | null;
  start_value?: number | null;
};

export type Backtest = {
  window: string[] | null;
  flags: string[];
  engine_version: string;
  seconds: number;
  by_period: Record<string, {
    span: string[] | null;
    by_portfolio: Record<string, BacktestMetrics>;
  }>;
};

export async function startBacktest(input: {
  persona: Draft | Record<string, unknown>;
  run_id?: string;
  accounts?: CiAccount[];
  portfolios?: Record<string, unknown>;
  years?: number[];
}): Promise<{ backtest_id: string; status: string; cached: boolean }> {
  const res = await fetch(`${BASE}/v1/backtests`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(input),
  });
  return json(res);
}

export function pollBacktest(
  id: string,
  onDone: (ok: boolean, error?: string | null) => void,
  intervalMs = 1500,
): () => void {
  let stopped = false;
  const tick = async () => {
    if (stopped) return;
    try {
      const s = await json<{ status: string; error?: string | null }>(
        await fetch(`${BASE}/v1/backtests/${id}`));
      if (s.status === "ok" || s.status === "failed") {
        stopped = true;
        onDone(s.status === "ok", s.error);
        return;
      }
    } catch {
      /* a dropped poll is normal */
    }
    setTimeout(tick, intervalMs);
  };
  void tick();
  return () => { stopped = true; };
}

export async function getBacktest(id: string): Promise<Backtest> {
  return json<Backtest>(await fetch(`${BASE}/v1/backtests/${id}/artifact/backtest.json`));
}
