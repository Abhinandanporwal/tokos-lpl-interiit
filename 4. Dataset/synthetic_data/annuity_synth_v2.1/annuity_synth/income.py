"""Income annuity payout rates and the value of a held income stream, on ANY date in the data, for any ages, sexes,
payout option, guarantee period, COLA, joint life, deferral and death benefit."""
from __future__ import annotations

from . import maths
from .config import Config
from .market import Market
from .mortality import Mortality


class IncomePricer:
    def __init__(self, market: Market, mortality: Mortality, cfg: Config | None = None):
        self.mk, self.m = market, mortality
        self.cfg = cfg or market.cfg
        self.p = self.cfg.a["income_annuity_pricing"]

    def _curve(self, date, cola):
        return self.mk.real_spot(str(date)[:10]) if cola == "cpi" else self.mk.spot(str(date)[:10])

    def factor(self, date, age, sex=None, *, option="life_only", certain_years=0, cola=None, joint_age=None,
               joint_sex=None, survivor_pct=1.0, defer_years=0, band="base", health_mult=1.0, basis="annuitant"):
        """PV of 1 a year paid monthly in arrears (real terms when cola == 'cpi')."""
        year = int(str(date)[:4])
        spread = self.cfg.band(self.p["insurer_spread"], band)
        q1 = self.m.q_path(basis, sex, int(round(age)), year, float(health_mult))
        q2 = self.m.q_path(basis, joint_sex, int(round(joint_age)), year, 1.0) if joint_age is not None else None
        life = option != "period_certain"
        g = 0.0 if cola in (None, "none", "cpi") else float(cola)
        return maths.annuity_factor(self._curve(date, cola), spread, q1, q2, survivor_pct=survivor_pct,
                                    defer_years=int(defer_years), certain_years=int(certain_years), cola=g, life=life,
                                    horizon_years=(int(defer_years) + int(certain_years)) if not life else None)

    def payout_rate(self, date, age, sex=None, *, death_benefit="none", band="base", **kw) -> float:
        """Annual income per 1 of premium for a NEW contract bought on `date`. death_benefit: 'none' or
        'return_of_premium' (refund of premium on death before income starts; deferred contracts only)."""
        load = self.cfg.band(self.p["premium_load"], band)
        f = self.factor(date, age, sex, band=band, **kw)
        rop = 0.0
        if death_benefit == "return_of_premium" and kw.get("defer_years", 0) > 0:
            year = int(str(date)[:4])
            q1 = self.m.q_path("annuitant", sex, int(round(age)), year, float(kw.get("health_mult", 1.0)))
            rop = maths.rop_death_benefit_cost(self._curve(date, kw.get("cola")), self.cfg.band(self.p["insurer_spread"], band), q1, int(kw["defer_years"]))
        return (1.0 - load - rop) / f

    def value_of_income(self, date, annual_income, age, sex=None, **kw) -> float:
        """What a held income stream is worth to its owner: PV at the base spread, no premium load."""
        kw.setdefault("band", "base")
        return float(annual_income) * self.factor(date, age, sex, **kw)
