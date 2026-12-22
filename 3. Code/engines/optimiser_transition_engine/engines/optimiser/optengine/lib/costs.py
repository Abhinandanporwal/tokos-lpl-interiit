"""Transaction and recurring costs from COSTS_V2 (user decisions 13 Nov 2026, COSTS_V2/README_COSTS_V2.md).

Reads the two engine tables only: COST_TIERS_RULES.csv (rules with favours / base / against values) and
COST_TABLE_BY_PRODUCT.csv (per-product SAM trade charge, full bid-ask spread, crypto exchange fee).
Units: the tables use PERCENT (0.11 = 0.11%); everything returned here is a FRACTION or dollars.
Rules applied (README 'How to read them'): a spread is a FULL spread, half is charged per leg, both legs pay; the fund
expense ratio is never charged (F01, it is inside the price history); a recurring cost is counted only if the return
series of that holding is gross of it (I03).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

CASES = ("favours", "base", "against")


def _tables(cost_dir: str, rd) -> tuple[pd.DataFrame, pd.DataFrame]:   # optengine: no module cache; read via rd
    d = Path(cost_dir)
    read = lambda f: rd.csv(d / f, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return read("COST_TIERS_RULES.csv").set_index("rule_id"), read("COST_TABLE_BY_PRODUCT.csv").set_index("product_id")


class Costs:
    def __init__(self, cost_dir: str | Path, case: str = "base", *, rd):
        if case not in CASES:
            raise ValueError(case)
        self.rules, self.prod = _tables(str(cost_dir), rd)
        self.case = case
        self.flags: set[str] = set()

    def _rule(self, rid: str) -> float:
        col = {"favours": "favours_transition_value", "base": "base_value", "against": "against_transition_value"}[self.case]
        v = self.rules.loc[rid, col]
        return float(v) if v != "" else 0.0

    # ---- one-off, per dollar traded
    def half_spread(self, t: str) -> float:
        """Half the full bid-ask spread (fraction), charged on each leg. Mutual / money-market funds: 0 (priced at NAV)."""
        if t not in self.prod.index:
            self.flags.add(f"{t}: not in COST_TABLE_BY_PRODUCT; ETF assumption P02 spread used")
            return self._rule("P02") / 100 / 2
        v = self.prod.loc[t, f"spread_full_percent_{self.case}"]
        return float(v) / 100 / 2 if v != "" else 0.0

    def exchange_fee(self, t: str) -> float:
        if t not in self.prod.index:
            return 0.0
        v = self.prod.loc[t, f"exchange_fee_percent_per_leg_{self.case}"]
        return float(v) / 100 if v != "" else 0.0

    def per_dollar(self, t: str) -> float:
        return self.half_spread(t) + self.exchange_fee(t)

    # ---- one-off, per trade (fixed dollars)
    def ticket(self, t: str) -> float:
        if t not in self.prod.index:
            return self._rule("T03")
        v = self.prod.loc[t, f"sam_trade_charge_usd_{self.case}"]
        return float(v) if v != "" else 0.0

    # ---- recurring
    def advisory_fee_new(self, override: float | None = None) -> float:
        """A01: advisory fee on assets moved into the advisory program (fraction a year). 1.00% base (user decision)."""
        return override if override is not None else self._rule("A01") / 100

    def advisory_fee_band(self) -> tuple[float, float, float]:
        r = self.rules.loc["A01"]
        return tuple(float(r[c]) / 100 for c in ("favours_transition_value", "base_value", "against_transition_value"))

    def account_fees_new(self, n_retirement_accounts: int, moved_value: float) -> float:
        """C01 ($60 a year per SAM retirement account) + C02 (small-account fee below $100,000), dollars a year."""
        return self._rule("C01") * n_retirement_accounts + (self._rule("C02") if 0 < moved_value < 100000 else 0.0)

    def termination_fee(self) -> float:
        """C03 / C04: $125 when the transition closes or fully transfers a current account."""
        return self._rule("C03")


def ci_fee_by_position(lots: pd.DataFrame, accounts: pd.DataFrame) -> dict:
    """C07: the advisory fee the client already pays, by (instrument, bucket), from the client record (None -> 0, flagged)."""
    fee = accounts.set_index("account_id").advisory_fee.map(lambda x: float(x) if x not in (None, "") and pd.notna(x) else 0.0)
    out = {}
    for (t, b), g in lots.groupby(["instrument", "account_bucket"]):
        w = g.value.values
        f = g.account_id.map(fee).fillna(0.0).values
        out[(t, b)] = float((w * f).sum() / max(w.sum(), 1e-9))
    return out


def with_deposit_rates(fee_ci: dict, lots: pd.DataFrame, cash_mu: float, one_year: bool = False) -> dict:
    """v4 deposit_rate: a kept bank deposit / CD earns its recorded rate, not the cash proxy (T-bill) return M2 gives
    CASH_SWEEP. The gap (cash_mu - rate), value-weighted over the CI position, joins the per-position charge that
    fee_rate_of_positions applies to KEPT CI dollars only; cash newly bought into CASH_SWEEP still earns the proxy.
    one_year (v4 cd_maturity, M3's one-year horizon): a CD's gap counts only for the months before it matures (generator
    deposit note: 'a CD earns its rate until maturity, then the savings or cash-proxy rate'); M6 does it year by year."""
    if "deposit_rate" not in lots:
        return fee_ci
    out = dict(fee_ci)
    d = lots[lots.deposit_rate.notna()]
    for (t, b), g in d.groupby(["instrument", "account_bucket"]):
        tot = float(lots.value[(lots.instrument == t) & (lots.account_bucket == b)].sum())
        f = (np.where(g.deposit_kind == "cd", np.clip(g.deposit_months.fillna(12.0) / 12.0, 0.0, 1.0), 1.0)
             if one_year and "deposit_months" in g else 1.0)
        out[(t, b)] = out.get((t, b), 0.0) + float(((cash_mu - g.deposit_rate) * g.value * f).sum()) / max(tot, 1e-9)
    return out


def fee_rate_of_positions(positions: pd.Series, ci_held: pd.Series, fee_ci: dict, fee_new: float) -> pd.Series:
    """Recurring advisory fee rate per (instrument, bucket): kept CI dollars pay the client's own fee (C07), dollars moved
    in pay the program fee (A01). kept = min(position, CI holding of the same instrument in the same bucket)."""
    out = {}
    for k, v in positions.items():
        if v <= 0:
            continue
        kept = min(v, float(ci_held.get(k, 0.0)))
        out[k] = (kept * fee_ci.get(k, 0.0) + (v - kept) * fee_new) / v
    return pd.Series(out, dtype=float)
