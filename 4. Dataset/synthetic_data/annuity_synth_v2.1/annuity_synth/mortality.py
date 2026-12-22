"""Mortality model: Gompertz-Makeham tables fitted to the targets in assumptions.json, with improvement, unisex
blend and health multipliers. Works for any age, sex, calendar year and multiplier."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from . import maths
from .config import Config

SEXES = ("male", "female", "unisex")


class Mortality:
    def __init__(self, cfg: Config | None = None, base_year: int | None = None):
        self.cfg = cfg or Config()
        m = self.cfg.a["mortality"]
        self.qcap = m["qx_cap_below_omega"]["value"]
        self.omega = int(m["omega"]["value"])
        self.base_year = base_year            # set by the caller from the data (assumption: year of latest market data)
        imp = m["improvement"]
        self.ai = maths.improvement_rates(imp["annual_rate_to_age_85"], imp["linear_to_zero_at_age"])
        self.fit = {}
        self.q = {}
        for basis in ("population", "annuitant"):
            for sex in ("male", "female"):
                A = m["makeham_A"]["value"][sex]
                t = m["targets"][basis][sex]
                B, th = maths.fit_gm(A, t["e65"], t["e85"], self.qcap)
                self.fit[(basis, sex)] = (A, B, th)
                self.q[(basis, sex)] = maths.gm_qx(A, B, th, self.qcap)
            self.q[(basis, "unisex")] = maths.unisex_q(self.q[(basis, "male")], self.q[(basis, "female")],
                                                       m["unisex"]["blend_age"])

    def sex(self, s):
        return s if s in SEXES else self.cfg.a["mortality"]["default_sex_when_unknown"]

    def period_q(self, basis, sex):
        return self.q[(basis, self.sex(sex))]

    def health_multiplier(self, flags: dict | None, band: str = "base") -> float:
        """Highest multiplier among the true persona flags named in assumptions.json; 1.0 if none."""
        rules = self.cfg.a["mortality"]["health_multipliers"]["rules"]
        out = 1.0
        for r in rules:
            if flags and flags.get(r["persona_flag"]):
                mv = r["multiplier"]
                out = max(out, mv[band] if isinstance(mv, dict) else mv)
        return out

    @lru_cache(maxsize=20000)
    def q_path(self, basis: str, sex: str, age: int, year: int, mult: float = 1.0) -> np.ndarray:
        """q for a person aged `age` in calendar `year`, for ages age..omega (cohort: improvement keeps running)."""
        if self.base_year is None:
            raise ValueError("Mortality.base_year is not set")
        return maths.cohort_q_path(self.period_q(basis, sex), self.ai, self.base_year, int(age), int(year), mult)

    def survival(self, basis, sex, age, year, mult=1.0) -> np.ndarray:
        return maths.survival_curve(self.q_path(basis, sex, int(age), int(year), float(mult)))

    def cohort_life_expectancy(self, basis, sex, age, year, mult=1.0) -> float:
        S = self.survival(basis, sex, age, year, mult)
        return float(S[1:].sum() + 0.5)

    def period_life_expectancy(self, basis, sex, age) -> float:
        return maths.life_expectancy(self.period_q(basis, sex), int(age))
