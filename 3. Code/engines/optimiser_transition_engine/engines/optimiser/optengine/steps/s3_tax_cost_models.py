"""Step 3: the household's TaxModel and CostModel (spec D3, section 5), plus the profile fields v4.3's pipeline set right
after M4: contributions with M4's AGI as MAGI, and the after-tax need (pre-tax need less the tax a retiree pays on it).
A team engine passed to Engine(tax=..., costs=...) replaces the default here.
"""
from __future__ import annotations

from ..config import get, to_v43_view
from ..contracts import TaxCostModels
from ..data_bundle import PATHS
from ..interfaces.costs import DefaultCostModel
from ..interfaces.tax import DefaultTaxModel, ci_yield_splits
from ..lib.m0_intake import household_contributions
from ..lib.m1_screening import split_yield
from .deposits import deposit_returns


def run(rd, intake, persona: dict, master, syn: dict, cfg: dict, tax=None, costs=None) -> TaxCostModels:
    """Builds both models; updates intake.household in place exactly where v4.3 did (before any later step reads it)."""
    hh = intake.household
    if tax is None:
        args = (rd, rd.path(PATHS["tax_tables"]), hh, intake.lots, ci_yield_splits(intake.lots, master, syn, split_yield, deposit_returns(intake)), syn)
        kw = dict(tax_year=get(cfg, "run.tax_year"), tiebreak=get(cfg, "tax.source_tiebreak"), bump=get(cfg, "tax.loop.bump_size"), wash_sale=get(cfg, "tax.wash_sale_exact"),
                  birth_year=int(persona["household"]["primary"]["date_of_birth"][:4]))
        if cfg.get("tax", {}).get("model", "old") == "transition":      # D-032: the switch-year tax of the transition engine; everything yearly stays M4
            from ..interfaces.transition_tax import TransitionTaxModel
            tax = TransitionTaxModel(*args, persona=persona, **kw)
        else:
            tax = DefaultTaxModel(*args, **kw)
    # owner P2 (15 Nov 2026): steps 3-4 read only TaxModel methods; a team model missing one fails here, not silently
    missing = [a for a in ("marginal_rates", "retirement_rate", "price", "linearise", "drag", "agi", "base_income",
                           "retirement_need_tax", "federal_bracket_rate") if not callable(getattr(tax, a, None))]
    if missing:
        raise TypeError(f"the TaxModel lacks {', '.join(missing)} (interfaces/tax.py TaxModel)")
    if costs is None:
        costs = DefaultCostModel(rd, rd.path(PATHS["cost_data"]), get(cfg, "costs.case"), get(cfg, "costs.advisory_fee_new"))
    c = get(cfg, "intake.contributions")
    if c["magi_is_agi"] and c["on"]:
        # v4.1 (owner 15 Nov 2026): Roth / IRA phase-outs on the tax model's AGI
        hh["contributions"] = household_contributions(persona, to_v43_view(cfg), magi=tax.agi())
    need_tax = tax.retirement_need_tax()
    #  audit: a need stated after tax IS the after-tax target (v4.3 took tax off it a second time)
    hh["income_need_after_tax"] = (hh["income_need"] if hh.get("income_need_basis") == "after_tax"
                                   else max(hh["income_need"] - need_tax, 0.0))   # v3.2 after-tax spending target
    hh["need_tax_year1"] = need_tax
    return TaxCostModels(tax=tax, costs=costs)
