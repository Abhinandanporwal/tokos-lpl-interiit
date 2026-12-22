"""Step 5: market model (spec section 5): Ledoit-Wolf Sigma, Black-Litterman mu (4 views), one-year stationary-bootstrap
scenarios (2,000 to optimise, 10,000 to evaluate), after-tax returns and kappa per bucket, tax drag; plus the weekly
returns the D1 risk rule uses and the TIPS real yield (A4). Ported from v4.3 M2 (optengine/lib/m2_inputs.py) and
pipeline._weekly_for_rule / _risk_proxies. The household's Context is frozen after this step.
"""
from __future__ import annotations

from ..config import get, to_v43_view
from ..contracts import MarketModel
from ..lib.io_utils import latest
from ..lib.m2_inputs import run_m2
from ..lib.risk_rule import weekly_total_returns
from ..lib.synthetic import val
from .deposits import deposit_returns


def risk_proxies(syn) -> dict:
    """Instruments without their own series, mapped as M2 does (SYNTHETIC entries in synthetic_data.json)."""
    return {"CASH_SWEEP": {val(syn, "cash_sweep_proxy")["return_series"]: 1.0}, "VFIFX": dict(val(syn, "vfifx_proxy_weights"))}


def run(intake, md, models, universe, cfg: dict) -> MarketModel:
    syn, tax, screen = md.synthetic["main"], models.tax, universe.screen
    series = {k: md.series[k] for k in ("treasury", "tips")}
    mi = run_m2(screen, md.monthly, series, tax.marginal_rates(), tax.retirement_rate(), md.reference["market_weights"], syn,
                to_v43_view(cfg), annuities=intake.annuities, drag_fn=tax.drag, deposits=deposit_returns(intake))
    try:                                   # v4 A4: TIPS real yield for the floor's present value
        tips = float(latest(series["tips"], "treasury_real_yield_curve:real_5yr_pct")[0]) / 100
    except Exception:  # noqa: BLE001  (v4.3 behaviour: A4 is skipped with a note when the yield is missing)
        tips = None
    prox = risk_proxies(syn)
    prox.update({t: dict(b["weights"]) for t, b in (getattr(intake, "blends", {}) or {}).items()})   #  X5a
    prox.update({t: dict(b) for t, b in zip(screen.instruments.instrument, screen.instruments.beta) if t in intake.annuities and b})        #  O4: a held variable annuity's funds
    wk = None
    if get(cfg, "screening.risk_rule_d1"):
        t = set(screen.instruments.instrument) | {k for w in prox.values() for k in w}
        wk = weekly_total_returns(md.prices, md.distributions, t)
    return MarketModel(mi=mi, weekly=wk, proxies=prox, tips_real_yield=tips)
