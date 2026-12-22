"""Variable annuities: subaccount proxy blends and the fee drag that turns a proxy's total return into the
contract's net return. Engines compute the proxy total return with their own price machinery (one price source plus
distributions, as the asset data requires) and apply net_return()."""
from __future__ import annotations

from .config import Config
from .market import Market


class VariableAnnuity:
    def __init__(self, market: Market, cfg: Config | None = None):
        self.mk = market
        self.cfg = cfg or market.cfg
        self.cats = {k: v for k, v in self.cfg.c["va_subaccount_categories"].items() if not k.startswith("_")}
        self.classes = {k: v for k, v in self.cfg.c["va_share_classes"].items() if not k.startswith("_")}
        self.riders = self.cfg.c["va_rider_fees"]
        self.a = self.cfg.a["variable_annuity"]

    def blend(self, category: str | None = None, band: str = "base") -> dict:
        """{ticker: weight} for a subaccount category; unknown allocation -> the default of the band."""
        cat = category or self.a["default_allocation_when_unknown"]["value"][band]
        return dict(self.cats[cat])

    def blend_expense_ratio(self, blend: dict) -> float:
        er = self.mk.expense_ratios()
        return sum(w * (er.get(t) or 0.0) for t, w in blend.items())

    def contract_fees(self, share_class: str | None = None, stated: dict | None = None) -> dict:
        """Yearly fee layers. stated = the CI's annual_charges block: a stated (non-null) layer wins over the class."""
        c = dict(self.classes[share_class or self.a["default_share_class_when_unknown"]])
        out = {"mortality_and_expense": c["mortality_and_expense"], "administrative": c["administrative"], "subaccount": c["subaccount"],
               "source": {k: "synthetic share class" for k in ("mortality_and_expense", "administrative", "subaccount")}}
        for k in ("mortality_and_expense", "administrative", "subaccount"):
            if stated and stated.get(k) is not None:
                out[k], out["source"][k] = float(stated[k]), "client record"
        return out

    def net_return(self, proxy_total_return: float, blend: dict, fees: dict, rider_fees_on_av: float = 0.0,
                   period_years: float = 1.0) -> float:
        """Net contract return over a period from the proxy blend's total return over the same period."""
        drag = fees["mortality_and_expense"] + fees["administrative"] + fees["subaccount"] + rider_fees_on_av - self.blend_expense_ratio(blend)
        return (1.0 + proxy_total_return) * (1.0 - drag) ** period_years - 1.0

    def proxies_available(self) -> dict:
        have = self.mk.priced_products()
        return {c: [t for t in b if t not in have] for c, b in self.cats.items()}
