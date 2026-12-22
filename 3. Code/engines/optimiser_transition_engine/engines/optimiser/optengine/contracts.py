"""Data contracts of optengine (spec: ARCHITECTURE_OPTENGINE_V1.0 section 3, PROMPT rule 2 "no hidden state").

Every object that flows between steps is a frozen dataclass. pandas / numpy members are not deep-frozen; by contract no step
mutates an object it received (each builds a new one). The one deliberate cache is `Context._memo`, which holds the
memoised A1 grid (decision D4) and nothing else.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

import pandas as pd

Kind = Literal["retain", "optimizer", "benchmark", "allocator", "plan", "goals_dp"]
Status = Literal["ok", "skipped", "infeasible", "failed"]


# ---------------------------------------------------------------- step 1
@dataclass(frozen=True)
class ClientProfile:
    """Household profile (step 1): ages, horizon, need, Social Security, other income, loss limit, risk direction,
    cash for taxes, max tax this year, liquidity needs, contributions. `raw` is the validated persona JSON."""
    persona_id: str
    valuation_date: str
    household: dict                       # the full v4.3 household dict (same keys, so the ported maths reads them)
    cashflows: pd.DataFrame
    flags: dict
    checks: list                          # (check, passed, detail) rows of the validation report
    raw: dict
    intake: Any = field(default=None, repr=False)   # the ported M0 IntakeResult (optengine/lib) the ported steps read


@dataclass(frozen=True)
class LotBook:
    """One row per tax lot (step 1), plus accounts and annuity facts. Deposits are their own instruments (D9)."""
    lots: pd.DataFrame
    accounts: pd.DataFrame
    annuities: dict
    raw_ci: dict


# ---------------------------------------------------------------- step 2
@dataclass(frozen=True)
class MarketData:
    """Household-independent market data (step 2), loaded once per Engine."""
    master: pd.DataFrame                  # product master: sleeve, ER, yields, kind
    prices: pd.DataFrame
    distributions: pd.DataFrame
    monthly: pd.DataFrame                 # monthly total returns, window 2016-11.. 2026-10, repaired
    weekly: pd.DataFrame                  # weekly total returns (risk rule)
    series: dict                          # treasury / tips / cpi / fdic rate series
    repairs: pd.DataFrame
    reference: dict                       # reference tables (market weights, state rules, web yields)
    synthetic: dict                       # SYNTHETIC gap-fillers (synthetic_data.json + synthetic_extra.json)


# ---------------------------------------------------------------- step 3
@dataclass(frozen=True)
class TaxCostModels:
    tax: Any                              # a TaxModel (interfaces/tax.py)
    costs: Any                            # a CostModel (interfaces/costs.py)


# ---------------------------------------------------------------- step 4
@dataclass(frozen=True)
class Universe:
    shortlist: pd.DataFrame               # instruments M3 may hold or buy, with sleeve and buyable flags
    universe: pd.DataFrame                # every product with its measures and final status
    log: pd.DataFrame                     # one row per (product, screening step) with the reason
    funnel: pd.DataFrame
    criteria: pd.DataFrame
    persona_ctx: dict
    step12: pd.DataFrame
    corr: pd.DataFrame
    clusters: list
    screen: Any = field(default=None, repr=False)   # the ported M1 ScreeningResult


# ---------------------------------------------------------------- step 5
@dataclass(frozen=True)
class MarketModel:
    """Ledoit-Wolf Sigma, Black-Litterman mu, bootstrap scenarios, after-tax terms (step 5)."""
    mi: Any                               # the ported M2 MarketInputs (mu, sigma, scen, scen_eval, kappa, drag, mu_after,...)
    weekly: pd.DataFrame | None           # weekly total returns of the screened instruments + proxies (D1 risk rule)
    proxies: dict                         # instruments without their own series -> proxy weights
    tips_real_yield: float | None         # 5-year TIPS real yield (A4 floor present value)


# ---------------------------------------------------------------- the frozen household context
@dataclass(frozen=True)
class Context:
    profile: ClientProfile
    book: LotBook
    data: MarketData
    models: TaxCostModels
    universe: Universe
    market: MarketModel
    config: dict
    inputs: dict = field(default_factory=dict)     # provenance of the persona / CI (relative name + sha256)
    timings: dict = field(default_factory=dict)    # seconds per step
    data_bundle: dict = field(default_factory=dict)  # this client's data files + sha256 (step 2's shared files included)
    _memo: dict = field(default_factory=dict, compare=False, repr=False)   # D4 only: the memoised A1 grid

    def a1_grid(self, solve: Callable[["Context"], Any] | None = None):
        """The gamma x m grid, solved once per client and shared by A1, staged and A6 (decision D4)."""
        if "a1_grid" not in self._memo:
            if solve is None:
                from .core.a1_grid import solve_grid   # noqa: PLC0415  (core imports contracts; avoid a cycle)
                solve = solve_grid
            self._memo["a1_grid"] = solve(self)
        return self._memo["a1_grid"]


# ---------------------------------------------------------------- candidates and results
@dataclass(frozen=True)
class Recipe:
    """How a candidate's book was solved, so a finisher can re-solve it (PROMPT section 3)."""
    mode: str                             # "direct" | "track" | "plan" | "goals_dp" | "retain"
    gamma: float | None = None
    m: float | None = None
    target: dict | None = None            # tracking target {"by": "sleeve"|"instrument", "w": {...}}
    lam: float | None = None
    floor: dict | None = None             # A4 floor constraint
    tau_eff_final: tuple | None = None    # (st, lt) effective rates of the exact-tax loop
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Candidate:
    label: str
    strategy: str
    kind: Kind
    positions: pd.Series                  # final book by (instrument, account_bucket)
    sells: dict                           # lot_id -> dollars sold
    buys: dict                            # (instrument, bucket) -> dollars bought
    tax: float
    cost: float
    cash_for_taxes_used: float
    metrics: dict                         # expected after-tax return, CVaR95, VaR95, P(loss > L), meets L, turnover,...
    recipe: Recipe
    solver: dict                          # true solver status, solver name, iterations, converged flag, gap
    flags: tuple = ()
    extras: dict = field(default_factory=dict)        # A6 policy map, staged year-2 plan
    synthetic_used: tuple = ()
    parent: str | None = None             # staged plans: the option they stage (never de-duplicated against it)


@dataclass(frozen=True)
class PI:
    """A validated, exported candidate (step 7)."""
    candidate: Candidate
    feasible: bool
    risk_rule_note: str
    placement: dict                       # buys per real account (D6)
    doc: dict                             # PI JSON in CI schema 0.1.0
    roundtrip: dict                       # schema / rules.py / position-gap result
    check_flags: tuple = ()               # check_book violations

    @property
    def label(self) -> str:
        return self.candidate.label


@dataclass(frozen=True)
class StrategyResult:
    strategy: str
    status: Status
    reason: str = ""                      # skipped / infeasible reason, or the traceback for failed
    candidates: tuple = ()                # Candidate objects (before step 7)
    pis: tuple = ()                       # PI objects (after step 7)
    notes: tuple = ()
    seconds: float = 0.0


@dataclass(frozen=True)
class RunResult:
    """What run_all returns: every strategy's result, the validated PIs (CI baseline first) and the manifest."""
    results: tuple
    pis: tuple
    manifest: "RunManifest | None" = None
    baseline: "Candidate | None" = None    # the CI (retain), always present (PROMPT rule 6)
    notes: tuple = ()


@dataclass(frozen=True)
class RunManifest:
    """run.json (PROMPT rule 9)."""
    engine_version: str
    inputs: dict                          # relative paths only
    data_bundle: dict                     # {"sha256":..., "files": [[relpath, sha256],...]}
    config: dict
    seeds: dict
    solvers: dict
    timings: dict
    strategies: list                      # [{name, status, reason, n_pis, seconds}]
    finisher: str | None
    created: str
