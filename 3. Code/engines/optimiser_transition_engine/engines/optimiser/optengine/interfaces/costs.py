"""CostModel: the transition-cost interface (spec D3). The default wraps COSTS_V2 through the cost tables copied from v4.3
(optengine/lib/costs.py) and reproduces v4.3's charges; the transition team's engine replaces it later.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

import pandas as pd

from ..lib.costs import Costs, ci_fee_by_position


@runtime_checkable
class CostModel(Protocol):
    def per_dollar(self, instrument: str) -> float: ...           # half spread + exchange fee, per leg
    def ticket(self, instrument: str) -> float: ...               # SAM ticket charge, dollars per trade
    def exit_fee(self, lot) -> float: ...                         # exit / surrender charge, fraction of the lot sold
    def closure_fee(self, account) -> float: ...                  # account-closure fee, dollars
    def advisory_fee_new(self) -> float: ...                      # fee on moved assets (A01), fraction a year
    def fee_ci(self, lots: pd.DataFrame, accounts: pd.DataFrame) -> dict: ...   # client's current fee by (instrument, bucket)
    def plan_fee(self, account) -> float | None: ...             #: employer plan's yearly fee rate; None = unknown


class DefaultCostModel:
    """COSTS_V2 at one cost case. `tables` is the shared Costs object (step 3 builds one per household: its `flags`
    collect the household's missing-product notes)."""

    def __init__(self, rd, cost_dir, case: str = "base", advisory_fee_override: float | None = None):
        self.tables = Costs(cost_dir, case, rd=rd)
        self._fee_override = advisory_fee_override

    def per_dollar(self, instrument: str) -> float:
        return self.tables.per_dollar(instrument)

    def ticket(self, instrument: str) -> float:
        return self.tables.ticket(instrument)

    def exit_fee(self, lot) -> float:
        return float(lot["exit_fee_pct"]) if pd.notna(lot["exit_fee_pct"]) else 0.0   # step 1 labels its basis

    def closure_fee(self, account=None) -> float:
        return self.tables.termination_fee()

    def advisory_fee_new(self) -> float:
        return self.tables.advisory_fee_new(self._fee_override)

    def plan_fee(self, account) -> float | None:
        """ (CI_FINAL plan_fee): the employer plan's own yearly fee as a rate of the account's balance; None = unknown
        (PARAMETERS.md: "empty means unknown, never zero"). Owner P1 (15 Nov 2026): reported only, never charged (under D6
        every book keeps the same plan balance); a rate and a dollar amount given together are summed (amount / day-0 value)."""
        rate, amount, value = account.get("plan_fee_rate"), account.get("plan_fee_amount"), float(account.get("value") or 0.0)
        parts = []
        if rate is not None and not pd.isna(rate):
            parts.append(float(rate))
        if amount is not None and not pd.isna(amount) and value > 0:
            parts.append(float(amount) / value)
        return sum(parts) if parts else None

    def plan_fee_dollars(self, accounts: pd.DataFrame) -> tuple[float, list]:
        """Yearly plan fee in dollars at day-0 balances (the same in every book, P1) and the plan accounts whose fee is
        unknown. Reported on every PI."""
        total, unknown = 0.0, []
        for r in accounts.to_dict("records"):
            if not str(r.get("account_type", "")).startswith("plan_"):
                continue
            f = self.plan_fee(r)
            if f is None:
                unknown.append(r["account_id"])
            else:
                total += f * float(r.get("value") or 0.0)
        return total, unknown

    def fee_ci(self, lots: pd.DataFrame, accounts: pd.DataFrame) -> dict:
        return ci_fee_by_position(lots, accounts)

    @property
    def flags(self) -> set:
        return self.tables.flags
