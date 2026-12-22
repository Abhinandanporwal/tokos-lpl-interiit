"""T layer: tax caused by one year's portfolio events, ON TOP of the household's own income (ARCHITECTURE section 4).

Provider (B52): the team's tax engine v2 (`tax_v2.py`), the engine the retirement projection uses too. Where v2 cannot
answer (no state schedule, a refused year, v2 absent) the transition engine's tax model answers, flagged on the result
(field tax_source). settings.tax_provider = "fast" runs the transition engine's model only.
"""
from __future__ import annotations

import dataclasses

from . import te, tax_v2
from .te import taxmodel

EVENT_KEYS = ("q", "o", "st", "lt")     # qualified dividends, ordinary income (interest, non-qualified dividends), short- and long-term gains


def empty_events():
    return {k: 0.0 for k in EVENT_KEYS}


def _with_dividends(b, q):
    return dataclasses.replace(b, pref=b.pref + q, nii=b.nii + q) if q else b


def loss_limit(base):
    return te.tax_params().const.get(("capital_loss_ordinary_offset_limit", base.fs), 3000.0)


def split_carryover(st, lt, limit, ti_before_loss=None):
    """character of next year's capital-loss carryover (IRS Schedule D, Capital Loss Carryover Worksheet): the yearly
    deduction is used against the short-term net loss first, and only the part of it the household could use counts
    (worksheet lines 1-4: min(deduction, taxable income before the loss deduction), never below 0).
    st, lt = this year's net short- and long-term results (carry-ins already included).
    -> (short-term carryover >= 0, long-term carryover >= 0)"""
    net = st + lt
    if net >= 0:
        return 0.0, 0.0
    ded = min(-net, limit)
    if ti_before_loss is not None:            # a function of the deduction: worksheet line 1 is the return's taxable income
        ded = min(ded, max(0.0, ti_before_loss(ded)))
    if st < 0 and lt < 0:
        st_c = max(0.0, -st - ded)
        lt_c = -lt - max(0.0, ded - (-st))
        return st_c, max(0.0, lt_c)
    if st < 0:                       # long-term gain absorbed part of the short-term loss
        return -net - ded, 0.0
    return 0.0, -net - ded           # short-term gain absorbed part of the long-term loss


PROVIDER = {"name": "v2"}           # set per run by api.Backtester.run (settings.tax_provider)


def use(name):
    PROVIDER["name"] = name


def incremental_tax(base, ev, early=0.0, extra_ordinary=0.0, extra_ordinary_nii=0.0, carry_in=(0.0, 0.0)):
    """tax(income + events) - tax(income), from the run's provider (v2 by default). Same fields as fast_incremental_tax,
    plus `source` when v2 answered."""
    if PROVIDER["name"] == "v2":
        return tax_v2.provider_tax(base, ev, early, extra_ordinary, extra_ordinary_nii, carry_in, fast_incremental_tax)
    return fast_incremental_tax(base, ev, early, extra_ordinary, extra_ordinary_nii, carry_in)


def fast_incremental_tax(base, ev, early=0.0, extra_ordinary=0.0, extra_ordinary_nii=0.0, carry_in=(0.0, 0.0)):
    """the transition engine's model: tax(income + events) - tax(income). ev: dict q, o, st, lt (dollars, gains may be negative); carry_in = (short, long)
    capital-loss carryovers from earlier years (>= 0), netted against this year's results by character.
    -> dict total, federal, state, niit, penalty, carry_st, carry_lt (to next year), carryover (their sum), flag"""
    tp = te.tax_params()
    q = max(ev.get("q", 0.0), 0.0)
    b2 = _with_dividends(base, q)
    o = ev.get("o", 0.0) + extra_ordinary
    st = ev.get("st", 0.0) - carry_in[0]
    lt = ev.get("lt", 0.0) - carry_in[1]
    e = taxmodel.Events(st=st, lt=lt, ordinary=o, nii_extra=ev.get("o", 0.0) + extra_ordinary_nii, early_dist=early)
    t1 = taxmodel.tax(tp, b2, e)
    t0 = taxmodel.tax(tp, base, taxmodel.Events())
    d = {k: t1[k] - t0[k] for k in ("fed_ordinary", "fed_preferential", "niit", "state", "early_penalty", "total")}
    c_st, c_lt = split_carryover(st, lt, loss_limit(base), _ti_before_loss(tp, b2, o, st, lt))
    return {"total": d["total"], "federal": d["fed_ordinary"] + d["fed_preferential"], "state": d["state"], "niit": d["niit"],
            "penalty": d["early_penalty"], "carry_st": c_st, "carry_lt": c_lt, "carryover": t1["capital_loss_carryover"], "flag": t1["flag"]}


def _ti_before_loss(tp, b, o, st, lt):
    """-> f(ded): worksheet line 3 = taxable income on the return (net capital loss deducted, Social Security taxed on
    the income after it) + the deduction. Only called for a net capital loss."""
    other = b.ordinary + o + b.pref

    def f(ded):
        ssx = taxmodel.ss_taxable(tp, b.fs, b.ss, other - ded)
        return other - ded + ssx - b.deduction + ded
    return f


def marginal_ordinary_rate(base):
    """federal + state + NIIT marginal rate on more ordinary income at the household's own income: v2, the tax on
    1,000 more (forward difference); the fast model, a central difference."""
    if PROVIDER["name"] == "v2":
        return incremental_tax(base, empty_events(), extra_ordinary=1000.0)["total"] / 1000.0
    tp = te.tax_params()
    _, _, ro = taxmodel.marginal_rates3(tp, base, 0.0, 0.0)
    return ro


@dataclasses.dataclass(frozen=True)
class DeferredRule:
    """How tax-deferred money is valued after tax (decision B27, the user's choice of 16 Nov: 'take average').
    The money comes out evenly over `years` years, on top of the household's own income; its value after tax is
    the balance less the tax those withdrawals add, i.e. balance x the AVERAGE rate on one year's withdrawal.
    years = plan-until age - the age withdrawals start (at least 1). The early-withdrawal penalty applies to the
    part withdrawn before 59.5 when withdrawals start before then."""
    years: float
    start_age: float
    plan_until_age: float
    early_share: float               # share of the withdrawals taken before age 59.5
    source: str                      # where the ages came from

    def describe(self):
        return (f"tax-deferred money withdrawn evenly over {self.years:g} years (age {self.start_age:g} to {self.plan_until_age:g}), "
                f"each year on top of the household's income; ages from {self.source}")


def deferred_rule(age, plan_until_age=None, start_age=None, source="default"):
    """-> DeferredRule. age = the client's age today. Missing ages take the engine defaults (flagged by the caller)."""
    pu = float(plan_until_age) if plan_until_age is not None else DEFAULT_PLAN_UNTIL_AGE
    sa = float(start_age) if start_age is not None else max(age, DEFAULT_WITHDRAWAL_START_AGE)
    sa = max(sa, age)
    years = max(1.0, round(pu - sa))
    early_years = max(0.0, min(years, 59.5 - sa))
    return DeferredRule(years, sa, max(pu, sa + 1), early_years / years, source)


DEFAULT_PLAN_UNTIL_AGE = 100.0         # shared-horizon floor when no synthetic mortality horizon is available
DEFAULT_WITHDRAWAL_START_AGE = 59.5    # earliest age without the 10% additional tax


def deferred_tax(base, deferred, nq_gain, rule: DeferredRule):
    """tax on turning `deferred` (pre-tax balance) and `nq_gain` (a non-qualified annuity's gain) into spendable money,
    withdrawn evenly over rule.years. -> (tax dollars, average rate). The non-qualified gain is investment income (NIIT)."""
    tot = deferred + nq_gain
    if tot <= 0:
        return 0.0, 0.0
    w, w_nq = tot / rule.years, nq_gain / rule.years
    t = incremental_tax(base, empty_events(), early=w * rule.early_share, extra_ordinary=w, extra_ordinary_nii=w_nq)["total"]
    rate = max(0.0, t / w)
    return tot * rate, rate
