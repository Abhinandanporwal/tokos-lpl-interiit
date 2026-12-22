"""annuity_synth: synthetic annuity and longevity logic for the LPL engines.

    from annuity_synth import Synth
    s = Synth()                                   # finds the data root (or Synth(data_root=...))
    s.longevity.report(s.household(persona))     # horizon, checkpoints, survival
    s.income.payout_rate(s.market.latest_date, 65)  # any date in the data, any age, option
    s.indexed.solve_terms(date, "FIA_CAP_1Y")     # caps solved from the option budget
    s.contracts.complete_contract(account, holding, valuation_date, persona)

Every number comes from config/assumptions.json and config/catalogue.json; every market input from the data root.
"""
from __future__ import annotations

from .config import Config, find_data_root
from .market import Market
from .mortality import Mortality
from .longevity import Longevity, Household, household_from_persona
from .income import IncomePricer
from .variable import VariableAnnuity
from .glwb import GLWB
from .indexed import IndexCrediting
from .fixed import FixedAnnuity
from .contracts import Contracts

__version__ = "2.1"
LABEL = "synthetic (SYNTHETIC_ANNUITY_LONGEVITY v2.1)"


class Synth:
    def __init__(self, data_root=None, config_dir=None):
        self.cfg = Config(config_dir)
        self.market = Market(self.cfg, data_root)
        by = self.cfg.a["mortality"]["table_base_year"]["value"]
        base_year = int(self.market.latest_date[:4]) if by == "year_of_latest_market_data" else int(by)
        self.mortality = Mortality(self.cfg, base_year)
        self.longevity = Longevity(self.mortality, self.cfg)
        self.income = IncomePricer(self.market, self.mortality, self.cfg)
        self.va = VariableAnnuity(self.market, self.cfg)
        self.glwb = GLWB(self.income, self.cfg)
        self.indexed = IndexCrediting(self.market, self.cfg)
        self.fixed = FixedAnnuity(self.market, self.cfg)
        self.contracts = Contracts(self)

    def household(self, persona: dict, valuation_date: str | None = None) -> Household:
        return household_from_persona(persona, self.cfg, valuation_date)
