"""Fixed (MYGA / MVA) annuities: new-money spread measured from the catalogue, new-money and renewal rates on any date,
the market value adjustment of any contract with an issue date, and the nonforfeiture minimum."""
from __future__ import annotations

import datetime as dt

import numpy as np

from .config import Config
from .market import Market


class FixedAnnuity:
    def __init__(self, market: Market, cfg: Config | None = None):
        self.mk = market
        self.cfg = cfg or market.cfg
        self.p = self.cfg.a["fixed_and_mva"]

    def new_money_spreads(self) -> dict:
        """{term: median catalogue rate - Treasury par of the same term on the catalogue's as-of date} (DATA - DATA)."""
        rates, as_of = self.mk.fixed_rate_catalogue()
        return {t: float(np.median(v)) - self.mk.par(as_of, t) for t, v in sorted(rates.items())}

    def new_money_rate(self, date, term: float) -> float:
        sp = self.new_money_spreads()
        ts = sorted(sp)
        return self.mk.par(date, term) + float(np.interp(term, ts, [sp[t] for t in ts]))

    def renewal_rate(self, date, band="base", gmir: float | None = None) -> float:
        rd = self.p["renewal_discount_below_new_money"]
        g = self.p["gmir_default"]["value"] if gmir is None else gmir
        return max(g, self.new_money_rate(date, rd["reference_term_years"]) - rd["value"][band])

    def mva_factor(self, issue_date, guarantee_years: float, valuation_date, i: float | None = None) -> dict:
        """((1+i)/(1+j+k))^n - 1. i = Treasury par at issue for the guarantee period (or the contract's own index rate),
        j = Treasury par now for the remaining years, n = remaining years. Positive values are limited to the surrender
        charge by the caller (mva_positive_limited_to_surrender_charge)."""
        iss = dt.date.fromisoformat(str(issue_date)[:10])
        val = dt.date.fromisoformat(str(valuation_date)[:10])
        n = guarantee_years - (val - iss).days / 365.25
        if n <= 0:
            return {"factor": 0.0, "remaining_years": 0.0, "i": None, "j": None}
        i_ = self.mk.par(iss, guarantee_years) if i is None else i
        j_ = self.mk.par(val, max(n, 1 / 12))
        k = self.p["mva_k"]["value"]
        return {"factor": ((1 + i_) / (1 + j_ + k)) ** n - 1, "remaining_years": n, "i": i_, "j": j_, "k": k}

    def nonforfeiture_rate(self, date) -> float:
        nf = self.p["nonforfeiture"]
        return min(max(self.mk.par(date, nf["rate_reference_term_years"]) - nf["rate_offset"], nf["rate_floor"]), nf["rate_cap"])

    def nonforfeiture_minimum(self, premium: float, years: float, issue_date) -> float:
        nf = self.p["nonforfeiture"]
        return nf["share_of_premium"] * premium * (1 + self.nonforfeiture_rate(issue_date)) ** years
