"""Guaranteed lifetime withdrawal benefits: withdrawal rate, benefit base, value of the guaranteed income and the value
forfeited on surrender, for any age, family and contract."""
from __future__ import annotations

from .config import Config
from .income import IncomePricer


class GLWB:
    def __init__(self, pricer: IncomePricer, cfg: Config | None = None):
        self.pr = pricer
        self.cfg = cfg or pricer.cfg
        self.fam = {k: v for k, v in self.cfg.c["glwb_families"].items() if not k.startswith("_") and k != "rules"}
        self.a = self.cfg.a["glwb"]

    def family_of(self, annuity_type: str | None) -> str:
        return "indexed" if annuity_type in ("fixed_indexed", "index_linked") else "variable"

    def withdrawal_rate(self, age: float, joint: bool = False, family: str = "variable", contract_table: list | None = None) -> float | None:
        """The contract's own payout_rate_by_age wins; else the family table. None below the earliest age."""
        table = contract_table or self.fam[family]["single_rate_by_age"]
        rows = sorted((float(r["from_age"]), float(r["rate"])) if isinstance(r, dict) else (float(r[0]), float(r[1])) for r in table)
        hit = [r for a, r in rows if age >= a]
        if not hit:
            return None
        rate = hit[-1]
        return rate - (self.fam[family]["joint_reduction"] if joint and not contract_table else 0.0)

    def benefit_base(self, premium: float, years_since_issue: float, years_before_first_withdrawal: float | None = None,
                     family: str = "variable", rollup_rate: float | None = None, account_value_now: float | None = None) -> float:
        f = self.fam[family]
        r = f["rollup_simple"] if rollup_rate is None else rollup_rate
        yrs = min(years_since_issue, f["rollup_years"], years_before_first_withdrawal if years_before_first_withdrawal is not None else 1e9)
        base = premium * (1.0 + r * max(int(yrs), 0))
        return max(base, account_value_now or 0.0)          # annual ratchet: never below the account value

    def guaranteed_income_value(self, date, benefit_base: float, current_age: float, first_withdrawal_age: float, *,
                                joint_age=None, family="variable", contract_table=None, sex=None, joint_sex=None) -> dict:
        age_at = max(first_withdrawal_age, current_age)
        rate = self.withdrawal_rate(age_at, joint_age is not None, family, contract_table)
        if rate is None:
            return {"rate": None, "annual_income": None, "pv": 0.0}
        income = benefit_base * rate
        defer = max(0, round(first_withdrawal_age - current_age))
        pv = self.pr.value_of_income(date, income, current_age, sex, joint_age=joint_age, joint_sex=joint_sex, defer_years=defer)
        band = self.a["rate_band"]["value"]
        pv_lo = self.pr.value_of_income(date, benefit_base * max(rate - band, 0), current_age, sex, joint_age=joint_age, joint_sex=joint_sex, defer_years=defer)
        pv_hi = self.pr.value_of_income(date, benefit_base * (rate + band), current_age, sex, joint_age=joint_age, joint_sex=joint_sex, defer_years=defer)
        return {"rate": rate, "annual_income": income, "pv": pv, "pv_low": pv_lo, "pv_high": pv_hi, "deferral_years": defer}

    def forfeit_value(self, date, account_value: float, **kw) -> dict:
        """Value given up by surrendering: max(0, PV of the guaranteed income - account value), with its band."""
        g = self.guaranteed_income_value(date, **kw)
        return {"forfeit": max(0.0, g["pv"] - account_value), "forfeit_low": max(0.0, g.get("pv_low", 0) - account_value),
                "forfeit_high": max(0.0, g.get("pv_high", 0) - account_value), **g}
