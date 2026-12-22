/* ---------------------------------------------------------------------------
   Shapes coming from the Python engine.

   THE ONE RULE: money and other exact quantities arrive as STRINGS, not
   numbers. The backend computes with Decimal at precision 60; turning that
   into a JavaScript float at the boundary silently reintroduces the exact
   error the engine was built to avoid. Convert to a number only at the moment
   of display, and never do arithmetic on these values in the browser.
--------------------------------------------------------------------------- */

/** Evidence tier: 1 = official 2026 final … 9 = unverified. Lower is better. */
export type Tier = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9;

/**
 * A quantity with its provenance.
 * `value: null` means "could not be computed". It is NEVER zero.
 */
export interface Quantity {
  value: string | null;
  basis?: string;
  tier?: Tier;
  caveat?: string;
  source_ref?: string;
}

export type Verdict = "retain" | "partial" | "full";
export type RiskRule = "pass" | "fail";
export type RunStatus = "queued" | "running" | "complete" | "failed";

/** A machine-readable reason. The frontend owns the sentence, not the engine. */
export interface Reason {
  code: string;
  params?: Record<string, string | number>;
}

export interface Candidate {
  id: string;
  family: string;
  label: string;
  p_success: string;
  delta_pts: string;
  volatility: string;
  risk_rule: RiskRule;
  feasible: boolean;
  cost_to_switch: Quantity;
  net_benefit: Quantity;
  is_chosen?: boolean;
  is_proposal?: boolean;
}

export interface Decision {
  run_id: string;
  verdict: Verdict;
  target_label: string;
  feasible: boolean;
  no_feasible_candidate?: boolean;
  p_success_current: string;
  p_success_recommended: string;
  delta_pts: string;
  standard_errors: string;
  net_benefit: Quantity;
  cost_to_switch: Quantity;
  rejected_best?: { label: string; p_success: string; reason: Reason };
}

export interface Manifest {
  run_id: string;
  mode: "full" | "quick";
  lane: "replay" | "live";
  pkg_version: string;
  data_version: string;
  policy_id: string;
  completed_at: string;
  candidate_count: number;
  proposal_count: number;
}

/** One line of artifacts/<run_id>/stream.jsonl, emitted per candidate by M3. */
export interface StreamTick {
  seq: number;
  id: string;
  family: string;
  volatility: number;
  p_success: number;
  risk_rule: RiskRule;
  t_ms: number;
}
