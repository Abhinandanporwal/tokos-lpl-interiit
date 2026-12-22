"""Trade costs of rebalancing trades, read from the transition engine's cost book (final cost data) for one scenario.

Per trade (one purchase or one sale) of a product:
    fixed  = its LPL SAM trade charge (cost rule T-row, dollars)
    rate   = half its full bid-ask spread  +  its exchange fee per leg (crypto: 0.1% a leg; no other product has one)
    cost   = min(fixed + rate x amount, amount)
Scenario `base` is the default. `favours` / `against` are the cost data's own low and high figures for the same columns
(they are named by their effect on a transition: favours = cheaper trading). The back-test reports the trade-cost band by
re-running the full period under both (decision B42).

Not charged, with the reason: fund expense ratios (inside prices, A3); front loads and redemption fees of mutual funds
(waived inside an advisory account; redemption fees apply only to short holding periods, and a rebalancing sale sells the
oldest-held fund units); market impact (no volume data in the bundle).
"""
from __future__ import annotations

SCENARIOS = ("favours", "base", "against")


def _pct(x):
    try:
        return float(x) / 100.0 if x not in (None, "") else 0.0
    except ValueError:
        return 0.0


class TradeCosts:
    def __init__(self, book, scn="base"):
        if scn not in SCENARIOS:
            raise ValueError(f"cost scenario must be one of {SCENARIOS}")
        self.book, self.scn = book, scn

    def __getattr__(self, k):                 # exit_rate, rule, flags_for,... come from the cost book unchanged
        return getattr(self.book, k)

    def scenario(self, scn):
        return TradeCosts(self.book, scn)

    def known(self, t):
        return self.book.known(t)

    def trade_charge(self, t, scn=None):
        return self.book.trade_charge(t, scn or self.scn)

    def exchange_fee(self, t, scn=None):
        p = self.book.prod.get(t)
        return _pct(p.get("exchange_fee_percent_per_leg_" + (scn or self.scn))) if p else 0.0

    def half_spread(self, t, scn=None):
        """proportional cost of one leg: half spread plus exchange fee"""
        return self.book.half_spread(t, scn or self.scn) + self.exchange_fee(t, scn)
