"""TaxModel: the tax interface (spec D3). The default wraps the M4 tax calculator and the compiled state rules copied from
v4.3 (optengine/lib/m4_tax.py, state_tax.py) and reproduces v4.3's numbers; the tax team's engine replaces it later by
implementing the same methods. The core (not the model) owns the exact-tax re-pricing loop.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

import numpy as np
import pandas as pd

from ..lib import m4_tax as m4
from ..lib.state_tax import load_rule
from ..lib.synthetic import val


@runtime_checkable
class TaxModel(Protocol):
    def marginal_rates(self) -> dict: ...                         # ordinary, treasury, qualified, lt_gain, st_gain, muni
    def retirement_rate(self) -> float: ...                       # tau_ret
    def price(self, sells: dict, base: dict | None = None, wash_sale: bool | None = None,
              terms: dict | None = None) -> dict: ...                # exact tax increase; terms: {lot_id: "long"} overrides
    # owner decision P2 (15 Nov 2026): what steps 3-4 read beyond the spec's six methods, as explicit methods
    def agi(self) -> float: ...                                   # today's AGI (MAGI for the contribution phase-outs)
    def base_income(self) -> dict: ...                            # this year's income without any trade (year-2 base = a copy)
    def retirement_need_tax(self) -> float: ...                   # tax a retiree pays on the spending need (retirement year)
    def federal_bracket_rate(self) -> float: ...                  # federal ordinary bracket rate today (step-12 P1 muni rule)
    def linearise(self, lots: pd.DataFrame, sells: dict | None = None) -> pd.DataFrame: ...   # per-lot LP coefficients
    def bracket_room(self, extra_gain_base: float, tol: float, *, base: dict | None = None,
                     cap: float | None = None) -> float: ...       # extra long-term gain before the marginal rate rises > tol
    def drag(self, yield_split: dict) -> float: ...               # yearly tax drag of a fund's distributions


def drag_of(s: dict, rates: dict) -> float:
    """Tax drag of a fund: sum of yield_k x tau_k over the character types (moved here from v4.3 m1_screening.tax_drag_of)."""
    return (s["qualified"] * rates["qualified"] + s["nonqual_div"] * rates["ordinary"] + s["interest"] * rates["ordinary"]
            + s["treasury_interest"] * rates["treasury"] + s["tax_exempt"] * rates["muni"]
            + s["lt_dist"] * rates["lt_gain"] + s["st_dist"] * rates["st_gain"])


ZERO_SPLIT = {k: 0.0 for k in ["qualified", "nonqual_div", "interest", "treasury_interest", "tax_exempt", "lt_dist", "st_dist"]}


class DefaultTaxModel:
    """Today's M4 for one household. Built by step 3 (steps/s3_tax_cost_models.py) from the household profile, the lot
    table and the CI holdings' yield splits; every table is read through the DataBundle `rd`."""

    def __init__(self, rd, tables_dir, household: dict, lots: pd.DataFrame, ci_yields: dict, syn: dict, *,
                 tax_year: int, tiebreak: str, bump: float, wash_sale: bool, birth_year: int):
        hh = household
        self.lots, self.wash_sale = lots, wash_sale
        self.td = m4.TaxData(tables_dir, tax_year, tiebreak, rd=rd)
        self.params = m4.load_tax_params(self.td, hh["filing_status"], hh["state"], syn)
        rule = load_rule(hh["state"], rd)
        # income proxy for a per-bracket local rate (audit Q8): earnings less pre-tax deferrals, or the spending need if larger
        proxy = max(hh["wages_total"] - hh.get("pretax_contributions", 0.0) - hh.get("above_the_line", 0.0), hh["income_need"])
        local_rate, local_note = m4.local_rate_for(self.td, hh["state"], hh.get("local_jurisdiction"), rule,
                                                   hh.get("school_district"), hh["filing_status"], proxy)
        self.params.local_rate, self.params.local_note = local_rate, local_note
        self.calc = m4.TaxCalculator(self.params, hh, year=tax_year, state_rule=rule, local_rate=local_rate)
        self._base_income = m4.base_income(hh, lots, ci_yields)
        self.base_tax = self.calc.annual_tax(self._base_income)
        self._rates = m4.marginal_rates(self.calc, self._base_income, bump)
        # retirement year: the household carries retirement-year ages (state exclusions depend on age)
        yrs = max(hh["retirement_age_primary"] - hh["age_primary"], 0.0)
        hh_ret = dict(hh, wages_total=0.0, pretax_contributions=0.0, above_the_line=0.0, n_age65plus=1 if m4.is_mfs_return(hh) else hh["n_people"], ages_at_valuation=True,
                      age_primary=max(hh["age_primary"] + yrs, 65.0),
                      age_spouse=(max(hh["age_spouse"] + yrs, 65.0) if hh.get("age_spouse") else None))
        ret_state = hh.get("retirement_state") or hh["state"]
        ret_rule = load_rule(ret_state, rd)
        same_state = ret_state == hh["state"]
        ret_local, _ = m4.local_rate_for(self.td, ret_state, hh.get("local_jurisdiction") if same_state else None, ret_rule,
                                         hh.get("school_district") if same_state else None, hh["filing_status"], hh["income_need"])
        self.retirement_year = int(birth_year + hh["retirement_age_primary"])
        calc_ret = m4.TaxCalculator(self.params, hh_ret, year=self.retirement_year, state_rule=ret_rule, local_rate=ret_local)
        self.retirement = m4.retirement_tax_rate(calc_ret, hh_ret, bump)
        # owner Q2 (16 Nov 2026): a need stated AFTER tax is grossed up to the pre-tax need the retirement tax is computed on:
        # n = need + tax(n), by iteration (the tax is increasing and slower than n, so it converges); pre-tax needs are unchanged
        self.income_need_pretax = float(hh["income_need"])
        if hh.get("income_need_basis") == "after_tax":
            n = float(hh["income_need"])
            for _ in range(50):
                self.retirement = m4.retirement_tax_rate(calc_ret, dict(hh_ret, income_need=n), bump)
                n_new = float(hh["income_need"]) + float(self.retirement["retirement_year_tax"]["total_tax"])
                done, n = abs(n_new - n) < 0.5, n_new
                if done:
                    break
            self.income_need_pretax = n
        self._fed_rate = m4.federal_bracket_rate(self.calc, self._base_income)

    # ---- the interface
    def marginal_rates(self) -> dict:
        return dict(self._rates)

    def retirement_rate(self) -> float:
        return float(self.retirement["tau_ret"])

    def price(self, sells: dict, base: dict | None = None, wash_sale: bool | None = None, terms: dict | None = None) -> dict:
        """wash_sale None = the configured rule (tax.wash_sale_exact); step-12 pricing passes False, as v4.3 did.
        terms (owner Q2, phase 4): holding-period overrides {lot_id: "long" | "short"}, e.g. a staged year-2 sale a year later."""
        lots = self.lots
        if terms:
            lots = lots.copy()
            hit = lots.lot_id.isin(list(terms))
            lots.loc[hit, "term"] = lots.loc[hit, "lot_id"].map(terms)
        return m4.price_trades(self.calc, self._base_income if base is None else base, lots, sells,
                               wash_sale=self.wash_sale if wash_sale is None else wash_sale)

    def agi(self) -> float:
        return float(self.base_tax["agi"])

    def base_income(self) -> dict:
        return dict(self._base_income)

    def retirement_need_tax(self) -> float:
        return float(self.retirement["retirement_year_tax"]["total_tax"])

    def federal_bracket_rate(self) -> float:
        return self._fed_rate

    def linearise(self, lots: pd.DataFrame, sells: dict | None = None) -> pd.DataFrame:
        """Per-lot coefficients of the LP's tax bound (spec section 7, step 3), in the lots' order:
        gain = taxable gain per dollar sold (gain fraction x taxable; IRC 1091: a loss lot bought within 30 days gives no
        loss), short = short-term lot, ordinary = annuity gain per dollar x (ordinary rate + 72(q) early rate).
        The default is linear, so `sells` is not used (a team model may linearise around a trade list)."""
        gf = lots.gain_fraction.values * lots.taxable_on_sale.values
        if "bought_within_30d" in lots:
            wash = lots.bought_within_30d.fillna(False).astype(bool).values
            gf = np.where(wash, np.maximum(gf, 0.0), gf)
        af = lots.annuity_gain_fraction.values if "annuity_gain_fraction" in lots else np.zeros(len(lots))
        early = lots.annuity_early_rate.values if "annuity_early_rate" in lots else 0.0
        k_ann = af * (self._rates.get("ordinary", self._rates["st_gain"]) + early)
        return pd.DataFrame({"gain": gf, "short": (lots.term == "short").values, "ordinary": k_ann}, index=lots.index)

    def bracket_room(self, extra_gain_base: float, tol: float, *, base: dict | None = None, cap: float | None = None,
                     step: float = 2000.0) -> float:
        """Largest extra long-term gain G (<= cap) whose marginal tax rate stays within tol of today's, measured on `base`
        (default: this year's income) plus `extra_gain_base` of long-term gain already realised (v4.3 staged.bracket_room:
        $2,000 steps, at most 600; today's rate from a $1,000 bump)."""
        b0 = dict(self._base_income if base is None else base)
        b0["lt_gain"] = b0.get("lt_gain", 0.0) + float(extra_gain_base or 0.0)
        cap = np.inf if cap is None else float(cap)

        def tax_at(g):
            b = dict(b0)
            b["lt_gain"] = b.get("lt_gain", 0.0) + g
            return self.calc.annual_tax(b)["total_tax"]

        m0 = (tax_at(1000.0) - tax_at(0.0)) / 1000.0
        g, n = 0.0, 0
        while g < cap and n < 600:
            if (tax_at(g + step) - tax_at(g)) / step > m0 + tol:
                break
            g += step
            n += 1
        return float(min(g, cap))

    def drag(self, yield_split: dict) -> float:
        return drag_of(yield_split, self._rates)

    # ---- provenance
    def provenance(self) -> list:
        return self.td.used_table()


def ci_yield_splits(lots: pd.DataFrame, master: pd.DataFrame, syn: dict, split_yield, deposits: dict | None = None) -> dict:
    """Yield split of every CI holding (v4.3 pipeline, before M4's base income): CASH_SWEEP uses its proxy's split.
    D9: a DEP_<holding_id> deposit pays bank interest (ordinary) at its own 12-month return."""
    mm = master.set_index("instrument")
    out = {}
    for t in lots.instrument:
        if deposits and t in deposits:
            out[t] = {**ZERO_SPLIT, "total": deposits[t]["r12"], "interest": deposits[t]["r12"]}
            continue
        src = val(syn, "cash_sweep_proxy")["return_series"] if t == "CASH_SWEEP" else t
        if src in mm.index:
            r = mm.loc[src].copy()
            r["instrument"] = t
            out[t] = split_yield(r, syn)
        else:
            out[t] = dict(ZERO_SPLIT)
    return out
