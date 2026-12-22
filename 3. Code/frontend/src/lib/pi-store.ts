"use client";

import type { CiAccount } from "./ci-store";
import { memGet, memSet } from "./mem";

/* ---------------------------------------------------------------------------
   Proposed investment.

   A PI is a CI-shaped record. `m0_intake._pi_schema()` is a deep copy of the
   CI schema with exactly two differences: `pi_portfolio_id` replaces
   `ci_portfolio_id`, and the generation tier gains "stress_test". So the same
   editor, the same validators and the same roll-up apply to both sides, and
   `validate_inputs()` checks them with the same code path.
--------------------------------------------------------------------------- */

export type Proposal = {
  pi_portfolio_id: string;
  label: string;
  accounts: CiAccount[];
  /** WEB-05, for proposals. The uploaded CI-shaped record, kept whole and sent
   *  as-is, so the engines price the advisor's own file rather than a version
   *  of it rebuilt from what the table can hold (fees, custodian, units,
   *  tickers, lot detail and annuity facts are all lost in that rebuild).
   *  Cleared the moment the proposal is edited: see `upd` in proposals/page. */
  record?: Record<string, unknown> | null;
};

let seq = 0;

export const newProposal = (label: string): Proposal => ({
  pi_portfolio_id: `PI_${Date.now().toString(36).toUpperCase()}${seq++}`,
  label,
  accounts: [],
});

const KEY = "na.pi.proposals";

export function savePi(ps: Proposal[]) {
  memSet(KEY, ps);
}

export function loadPi(): Proposal[] | null {
  return memGet<Proposal[]>(KEY);
}
