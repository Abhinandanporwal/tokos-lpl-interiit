"""A5 glide path, day-0 target (v4.3 allocators.build_targets; spec section 7 "A5"): equity share e = e_R if retired,
e0 (the CI's own equity share) if more than S years from retirement, else e_R + (e0 - e_R) x years_left / S; growth and
defensive sleeves weighted by world market size (reference/market_weights.json); tracked with lambda = 25. The glide
settings live in this strategy's config (moved from v4.3 cfg["m5"]["glide"])."""
from __future__ import annotations

from ..config import get
from ._common import CLASS_FALLBACK, available_sleeves, defensive_sleeves, equity_share_notes, growth_share, sleeves, track

NAME = "a5_glide_path"
KIND = "allocator"
NEEDS = "a buyable growth (equity) sleeve and a buyable defensive (bond) sleeve"


def applies(ctx):
    return True, ""


def market_split(avail: set, defensive: set, market_weights: dict, dropped: list | None = None) -> tuple[dict, dict]:
    """Growth and defensive sleeve weights from the market sizes (proxy sleeves only, kept if a buyable fund exists in that
    sleeve; renormalised within growth and within defensive)."""
    g, d = {}, {}
    for name, cls in market_weights["classes"].items():
        sl = next((x for x in [cls.get("proxy_sleeve")] + CLASS_FALLBACK.get(name, []) if x in avail), None)
        if not sl and dropped is not None:
            dropped.append(name)                          # no buyable sleeve: its weight goes to the other classes
        if sl:
            (d if sl in defensive else g)[sl] = (d if sl in defensive else g).get(sl, 0.0) + float(cls["value_tn"])
    norm = lambda x: {k: v / sum(x.values()) for k, v in x.items()} if x else {}
    return norm(g), norm(d)


def ci_equity_share(core, used: dict | None = None) -> float:
    sl, dfn = sleeves(core.screen), defensive_sleeves(core.cfg)
    lots = core.intake.lots[~core.intake.lots.is_annuity.astype(bool)]
    tot = lots.value.sum()
    eq = sum(v * growth_share(sl.get(t, "cash"), dfn, core, used) for t, v in zip(lots.instrument, lots.value))
    return float(eq / tot) if tot > 0 else 0.0


def build(ctx, deps) -> list:
    core = deps.core
    st = get(ctx.config, f"strategies.{NAME}")
    no_sleeve: list = []
    g_w, d_w = market_split(available_sleeves(core), defensive_sleeves(core.cfg), ctx.data.reference["market_weights"], no_sleeve)
    if not (g_w and d_w):
        return deps.skip("A5 skipped: " + ("the persona's screens leave no buyable growth (equity) sleeve" if not g_w
                                           else "no buyable defensive (bond) sleeve"))
    hh = core.intake.household
    used: dict = {}
    e0 = ci_equity_share(core, used)
    syn = tuple(equity_share_notes(used))
    deps.notes += ["CI equity share, " + x for x in syn]
    age, ret = float(hh["age_primary"]), float(hh["retirement_age_primary"])
    out = []
    for gl in st["glide"]:
        yrs = ret - age
        e = gl["e_R"] if yrs <= 0 else (e0 if yrs >= gl["S"] else gl["e_R"] + (e0 - gl["e_R"]) * yrs / gl["S"])
        w = {k: e * v for k, v in g_w.items()}
        for k, v in d_w.items():
            w[k] = w.get(k, 0.0) + (1 - e) * v
        c, notes = track(core, deps.ci_eval, NAME, KIND, f"A5 glide {gl['name']}", {"by": "sleeve", "w": w}, [float(st["lam"])],
                         flags=[f"equity {e:.0%} today (CI equity share {e0:.0%}, glide {gl['name']})"] + (
                             [f"market classes with no buyable sleeve, weight spread over the others: {', '.join(no_sleeve)}"]
                             if no_sleeve else []),
                         finisher=deps.finisher, allocator="A5", synthetic=syn)
        out += c
        deps.notes += notes
    return out
