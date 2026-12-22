"""Step 4: universe screening (spec section 5): hygiene, history, expense ratio, liquidity, tax drag at the client's rates,
exclusions, risk tolerance, experience gates, liquidity objective, correlation clusters, shortlist, and the step-12
within-sleeve pick. Ported from v4.3 M1 (optengine/lib/m1_screening.py, step12.py). The household's stated expense ratios
are laid over step 2's master here (v4.3 build_master took them directly; same precedence, same table).
"""
from __future__ import annotations

import pandas as pd

from .. import sleeves as SLV
from ..config import get, to_v43_view
from ..contracts import Universe
from ..lib.m0_intake import IntakeError
from ..lib.m1_screening import run_m1
from ..lib.universe import apply_ci_expense_ratios
from .deposits import deposit_returns


def run(intake, md, models, cfg: dict) -> Universe:
    tax = models.tax
    ci_er = {r.instrument: r.expense_ratio for _, r in pd.concat([intake.lots, intake.pi_holdings]).iterrows()}
    master = apply_ci_expense_ratios(md.master, ci_er)
    screen = run_m1(intake, master, md.monthly, md.prices, tax.marginal_rates(), md.synthetic["main"], to_v43_view(cfg),
                    md.reference, price_fn=lambda sells: tax.price(sells, wash_sale=False), fed_rate=tax.federal_bracket_rate(), drag_fn=tax.drag,
                    deposits=deposit_returns(intake))
    # owner OQ6 / G2 (16 Nov): a fund whose sleeve has no CI exposure_class even after the domain rule cannot be written in a
    # PI, so it is not bought (kept / sold if held); the sleeve table is checked against the master here, every gap logged
    inst, rows = screen.instruments, [{"instrument": "", "step": "sleeve table (G2)", "passed": False, "detail": d}
                                      for d in SLV.check(master)] if get(cfg, "screening.exposure_screen") else []
    for i, r in (inst.iterrows() if get(cfg, "screening.exposure_screen") else ()):
        if r.buy_allowed and r.kind not in ("stock", "annuity", "deposit", "proxy_blend") and                 SLV.exposure(r.sleeve, r.domain, r.kind)[0] is None:
            inst.at[i, "buy_allowed"], inst.at[i, "eligible_accounts"] = False, []
            rows.append({"instrument": r.instrument, "step": "exposure class (OQ6)", "passed": False,
                         "detail": f"sleeve {r.sleeve!r} has no CI exposure_class: not bought (a PI could not hold it)"})
    if rows:
        screen.log = pd.concat([screen.log, pd.DataFrame(rows)], ignore_index=True)
    if not bool(inst.buy_allowed.any()):     #  audit: say why instead of failing later (or optimising with nothing to buy)
        f = screen.funnel[screen.funnel.active]
        last = f.iloc[(f.surviving.diff().fillna(0)).argmin()]["step"] if len(f) > 1 else "step 1"
        raise IntakeError("no instrument is buyable for this client: the screening funnel leaves nothing (largest drop at "
                          f"'{last}'; exclusions {list(intake.household.get('exclusions') or [])}, risk level "
                          f"{screen.persona_ctx.get('risk_level')}); relax a persona gate or the exclusions")
    return Universe(shortlist=screen.instruments, universe=screen.universe, log=screen.log, funnel=screen.funnel,
                    criteria=screen.criteria, persona_ctx=screen.persona_ctx, step12=screen.step12, corr=screen.corr,
                    clusters=screen.clusters, screen=screen)
