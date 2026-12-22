"""Planning horizon, checkpoint ages and survival-weighted success for ANY household (persona schema read through
catalogue.json persona_fields). Nothing here is precomputed for particular records."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np

from .config import Config, get_path
from .mortality import Mortality


@dataclass
class Household:
    valuation_date: str
    primary_age: float
    spouse_age: float | None = None
    primary_sex: str | None = None
    spouse_sex: str | None = None
    flags: dict = field(default_factory=dict)
    stated_checkpoints: list = field(default_factory=list)
    persona_id: str | None = None

    @property
    def year(self) -> int:
        return int(self.valuation_date[:4])


def _age(dob: str, on: str) -> float:
    return (dt.date.fromisoformat(on[:10]) - dt.date.fromisoformat(dob[:10])).days / 365.25


def household_from_persona(persona: dict, cfg: Config | None = None, valuation_date: str | None = None) -> Household:
    cfg = cfg or Config()
    f = cfg.c["persona_fields"]
    vd = valuation_date or get_path(persona, f["valuation_date"])
    if not vd:
        raise ValueError("no valuation date: pass valuation_date or put it in the persona")
    sp = get_path(persona, f["spouse"])
    dead = get_path(persona, f["spouse_death_year"])
    sdob = get_path(persona, f["spouse_dob"]) if sp else None
    return Household(
        valuation_date=vd, primary_age=_age(get_path(persona, f["primary_dob"]), vd),
        spouse_age=_age(sdob, vd) if (sdob and not dead) else None,
        primary_sex=get_path(persona, f["primary_sex_optional"]), spouse_sex=get_path(persona, f["spouse_sex_optional"]),
        flags=get_path(persona, f["flags"]) or {}, stated_checkpoints=list(get_path(persona, f["checkpoint_ages"]) or []),
        persona_id=get_path(persona, f["persona_id"]))


class Longevity:
    def __init__(self, mortality: Mortality, cfg: Config | None = None):
        self.m = mortality
        self.cfg = cfg or mortality.cfg
        self.p = self.cfg.a["planning"]

    def household_survival(self, h: Household, band: str = "base", basis: str | None = None) -> np.ndarray:
        """S[k] = P(at least one member alive k years from the valuation date). Health flags apply to the primary
        (the persona flags describe the household's primary person)."""
        basis = basis or self.p["mortality_basis"]["value"]
        mult = self.m.health_multiplier(h.flags, band="base")
        S1 = self.m.survival(basis, h.primary_sex, round(h.primary_age), h.year, mult)
        if h.spouse_age is None:
            return S1
        S2 = self.m.survival(basis, h.spouse_sex, round(h.spouse_age), h.year, 1.0)
        n = max(len(S1), len(S2))
        S1, S2 = np.pad(S1, (0, n - len(S1))), np.pad(S2, (0, n - len(S2)))
        return S1 + S2 - S1 * S2

    def horizon(self, h: Household, band: str = "base") -> int:
        """First primary age at which P(someone alive) <= the threshold of the band (short / base / long)."""
        thr = self.p["survival_threshold"]["value"][band]
        S = self.household_survival(h)
        k = int(np.argmax(S <= thr)) if np.any(S <= thr) else len(S) - 1
        return int(min(round(h.primary_age) + k, self.p["max_age"]["value"]))

    def checkpoints(self, h: Household, band: str = "base") -> list[int]:
        """The record's own checkpoint_ages when stated; else every step_years from first_age_at_least (or the next
        multiple above the current age) up to, and including, the horizon."""
        if h.stated_checkpoints:
            return sorted({int(a) for a in h.stated_checkpoints})
        r = self.p["checkpoint_rule"]
        hz = self.horizon(h, band)
        step = r["step_years"]
        start = max(r["first_age_at_least"], (int(h.primary_age) // step + 1) * step)
        return [a for a in range(start, hz, step)] + [hz]

    def lifetime_success(self, h: Household, depletion_ages: list) -> float:
        """Survival-weighted probability that the money lasts for life. depletion_ages: one entry per simulated path,
        the primary's age when the money runs out (None = never). Sum over years t of P(last death in year t) x share of
        paths still funded at t."""
        S = self.household_survival(h)
        a0 = round(h.primary_age)
        death = S[:-1] - S[1:]                                   # P(last death between k and k+1)
        ages = a0 + np.arange(len(death)) + 1
        dep = np.array([np.inf if d is None else float(d) for d in depletion_ages])
        funded = np.array([(dep > a).mean() for a in ages])
        return float(np.sum(death * funded) / max(death.sum(), 1e-12))

    def report(self, h: Household) -> dict:
        S = self.household_survival(h)
        return {"persona_id": h.persona_id, "valuation_date": h.valuation_date, "primary_age": round(h.primary_age, 2),
                "spouse_age": None if h.spouse_age is None else round(h.spouse_age, 2),
                "health_multiplier": self.m.health_multiplier(h.flags),
                "last_survivor_expectancy_years": float(S[1:].sum() + 0.5),
                "horizon": {b: self.horizon(h, b) for b in self.p["survival_threshold"]["value"]},
                "checkpoints": self.checkpoints(h), "checkpoints_source": "record" if h.stated_checkpoints else "rule"}
