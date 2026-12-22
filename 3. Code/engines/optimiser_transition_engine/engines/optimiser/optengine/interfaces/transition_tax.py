"""TransitionTaxModel: the optimiser's TaxModel with the SWITCH-YEAR tax taken from the transition engine's `taxmodel` (19 Nov 2026, D-032).

WHY. The optimiser's own M4 tax was a tentative second implementation. The transition engine's `taxmodel` is the one that prices the Day-0 cost of the move, matches the annual tax engine to the cent on the federal side (400 of 400 random cases
with collectibles), carries the 28% collectibles cap, the pre-tax deferral reading, the seven senior state rules, the local tax and the state calculator's port. The optimiser should steer with the SAME tax it will be priced with.

WHAT IS REPLACED (the switch year only), through the TaxModel interface and no rewrite:
  price(sells)          the exact tax increase of a trade list = transition `marginal(baseline, events)`: short-term and long-term gains, the part of the long-term gain on collectibles (28% cap), annuity gain as ordinary income and net
                        investment income, the 72(q) additional tax added as M4 does; federal ordinary, preferential, NIIT, state (+ local) and total are returned in M4's shape
  linearise(lots)       the per-lot LP coefficients: M4's gain fractions SCALED by (the transition engine's marginal rate of that kind of gain) / (the rate M4's `marginal_rates` carries for it), so the solver's `rate x coefficient`
                        is the transition engine's rate; a collectible lot is scaled by the collectible marginal rate (28% cap regime)
  bracket_room(...)     the extra long-term gain before the marginal rate rises, measured on the transition engine's tax (default base only)
WHAT STAYS M4 (it is not a switch-year quantity, the transition engine does not model it): `marginal_rates` and `drag` (the YEARLY tax drag of a fund's distributions, which includes the holdings' own income), `retirement_rate` and
`retirement_need_tax` (the retirement-year tax), `agi` / `base_income` (the base the yearly model and the contribution phase-outs use), `federal_bracket_rate`, and every `price(..., base=...)` call that passes its own base (the staged strategies'
later-year bases): those fall back to M4. The transition baseline (`baseline_from_persona`) is the persona's own income, WITHOUT the holdings' dividends and interest: that is the baseline the exact Day-0 price uses, which is the point.
Switch: `config['tax']['model'] = 'transition'` (default 'old' = M4 unchanged). Rollback: set it back."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .tax import DefaultTaxModel

_TR = Path(__file__).resolve().parents[3] / "transition" / "src"
if str(_TR) not in sys.path and _TR.exists():
    sys.path.insert(0, str(_TR))


def _imports():
    from transition import collectibles
    from transition.taxmodel import Baseline, Events, TaxParams, baseline_from_persona, marginal, tax
    return collectibles, Baseline, Events, TaxParams, baseline_from_persona, marginal, tax


class TransitionTaxModel(DefaultTaxModel):
    STEP = 1000.0

    def __init__(self, *args, persona: dict, **kwargs):
        super().__init__(*args, **kwargs)
        self._coll, self._Baseline, self._Events, TaxParams, baseline_from_persona, self._marginal, self._tax = _imports()
        self.tp = TaxParams()
        self.base_t = baseline_from_persona(self.tp, persona)
        self._is_coll_cache: dict = {}
        self._tr_rates = None

    # ------------------------------------------------------------------ helpers
    def _collectible(self, instrument, stated=None) -> bool:
        """the transition engine's rule: the CI's own statement (tax_flags.collectible True / False) wins; not stated (None / missing) -> the ticker list (a team assumption)"""
        if stated is True or stated is False:
            return stated
        k = str(instrument)
        if k not in self._is_coll_cache:
            self._is_coll_cache[k] = self._coll.tag_for(k.replace("DEP_", "")) is not None
        return self._is_coll_cache[k]

    @staticmethod
    def _stated(row):
        v = row.get("collectible_stated") if hasattr(row, "get") else None
        return v if isinstance(v, (bool, np.bool_)) else None

    def _total(self, st=0.0, lt=0.0, coll=0.0) -> float:
        return float(self._tax(self.tp, self.base_t, self._Events(st=st, lt=lt, coll=coll))["total"])

    def transition_rates(self) -> dict:
        """first-dollar marginal tax per $ of short-term gain, plain long-term gain and collectible long-term gain on the transition baseline (forward differences, so the kink at zero is not averaged)"""
        if self._tr_rates is None:
            h, t0 = self.STEP, self._total()
            self._tr_rates = {"st": max(0.0, (self._total(st=h) - t0) / h), "lt": max(0.0, (self._total(lt=h) - t0) / h), "coll": max(0.0, (self._total(lt=h, coll=h) - t0) / h)}
        return dict(self._tr_rates)

    # ------------------------------------------------------------------ the interface (switch year)
    def price(self, sells: dict, base: dict | None = None, wash_sale: bool | None = None, terms: dict | None = None) -> dict:
        if base is not None:                                     # a later-year base of a staged strategy: not the switch year, M4 keeps it
            return super().price(sells, base=base, wash_sale=wash_sale, terms=terms)
        lots = self.lots
        if terms:
            lots = lots.copy()
            hit = lots.lot_id.isin(list(terms))
            lots.loc[hit, "term"] = lots.loc[hit, "lot_id"].map(terms)
        wash = self.wash_sale if wash_sale is None else wash_sale
        idx = lots.set_index("lot_id")
        st = lt = coll = ann_ord = ann_pen = 0.0
        detail = []
        for lid, s in sells.items():
            if s <= 1e-6:
                continue
            l = idx.loc[lid]
            g = l.gain_fraction * s if l.taxable_on_sale else 0.0
            af = float(l.get("annuity_gain_fraction") or 0.0)
            if af > 0:
                ann_ord += af * s
                ann_pen += af * s * float(l.get("annuity_early_rate") or 0.0)
            w = l.get("bought_within_30d")
            if wash and g < 0 and pd.notna(w) and bool(w):
                g = 0.0
            if l.taxable_on_sale:
                if l.term == "long":
                    lt += g
                    if self._collectible(l.get("instrument", ""), self._stated(l)):
                        coll += g
                else:
                    st += g
            detail.append({"lot_id": lid, "sold": s, "realised_gain": g, "term": l.term, "taxable": bool(l.taxable_on_sale)})
        ev = self._Events(st=st, lt=lt, coll=coll, ordinary=ann_ord, nii_extra=ann_ord)
        m = self._marginal(self.tp, self.base_t, ev)
        inc = {"federal_ordinary_tax": m["fed_ordinary"], "federal_preferential_tax": m["fed_preferential"], "niit": m["niit"], "state_tax": m["state"] + m["local"], "total_tax": m["total"]}
        if ann_pen:
            inc["federal_ordinary_tax"] += ann_pen
            inc["total_tax"] += ann_pen
        t0 = self._tax(self.tp, self.base_t, self._Events())
        t1 = self._tax(self.tp, self.base_t, ev)
        return {"realised_st": st, "realised_lt": lt, "realised_collectible": coll, "lots": detail, "annuity_ordinary": ann_ord, "annuity_72q": ann_pen, "tax_increase": inc,
                "base_tax": {"total_tax": t0["total"], "agi": t0["agi"]}, "after_tax": {"total_tax": t1["total"], "agi": t1["agi"]}, "model": "transition_engine_taxmodel"}

    def linearise(self, lots: pd.DataFrame, sells: dict | None = None) -> pd.DataFrame:
        df = super().linearise(lots, sells)
        r_tr, r_m4 = self.transition_rates(), self._rates
        scale = np.ones(len(lots))
        term_short = (lots.term == "short").values
        stated = lots["collectible_stated"].tolist() if "collectible_stated" in lots else [None] * len(lots)
        coll = np.array([self._collectible(i, v if isinstance(v, (bool, np.bool_)) else None) for i, v in zip(lots.get("instrument", pd.Series([""] * len(lots), index=lots.index)), stated)])
        for mask, a, b in ((term_short, r_tr["st"], r_m4.get("st_gain")), (~term_short & ~coll, r_tr["lt"], r_m4.get("lt_gain")), (~term_short & coll, r_tr["coll"], r_m4.get("lt_gain"))):
            if b and b > 1e-9 and a > 0:
                scale[mask] = a / b
        out = df.copy()
        out["gain"] = out["gain"].values * scale
        return out

    def bracket_room(self, extra_gain_base: float, tol: float, *, base: dict | None = None, cap: float | None = None, step: float = 2000.0) -> float:
        if base is not None:
            return super().bracket_room(extra_gain_base, tol, base=base, cap=cap, step=step)
        cap = np.inf if cap is None else float(cap)
        ex = float(extra_gain_base or 0.0)
        at = lambda g: self._total(lt=ex + g)
        m0 = (at(1000.0) - at(0.0)) / 1000.0
        g, n = 0.0, 0
        while g < cap and n < 600:
            if (at(g + step) - at(g)) / step > m0 + tol:
                break
            g += step
            n += 1
        return float(min(g, cap))

    def provenance(self) -> list:
        return super().provenance() + [{"label": "switch-year tax", "source": "transition engine taxmodel (D-032)", "status": "ok"}]
