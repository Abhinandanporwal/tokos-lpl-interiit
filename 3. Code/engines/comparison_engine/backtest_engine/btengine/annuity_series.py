""" (30 Nov 2026), back-test items B1 (full), B2, B3, B4 of the engine update plan: a held ANNUITY gets a monthly return series built from the synthetic annuity package.

Before  only a fixed annuity could be replayed (stated rate, or 's single renewal rate); a variable, indexed or income annuity made the whole run refuse ("a holding has no return series"),
so every client that held one had no back-test at all. Now (only with the package; without it every function here returns None and the back-test is):

  B1  fixed       past its guarantee (or no rate stated): the package's renewal rate of EACH contract anniversary's own date (the curve of that date), held for the next 12 months
  B2  variable    monthly return = the weighted monthly total returns of the package's proxy blend (tickers of the data panel), then the package's `net_return` (contract charges
                  and the share of the blend's own expense ratio already inside the funds), the rider fee taken from the stated charges. The position's own `annuity_charge` is then 0
                  (never charged twice)
  B3  indexed     FIA / RILA: the value is level inside a contract year and credited on the anniversary month with `credited_return(term start, strategy, terms)`: the client's stated terms
                  if the record has them, else the terms the package solves at EACH term's start date. A RILA's interim value is not modelled (level inside the term, flagged)
  B4  income      an income annuity (started or deferred, single or joint) is a cash-flow stream, not a market price: the position's total return each month is
                  (PV of the remaining stream on THAT MONTH'S rates and the annuitant's age + the month's payment) / (PV the month before) - 1: marked to the rates of each month like every bond in the panel
                  (a lifetime income stream is a long-duration fixed-income asset), so a purchased contract shows its rate risk. A CPI-linked income uses the package's real curve and the panel's CPI.
                  PV from the package's `value_of_income` (no premium load, base spread)

All of it replays TODAY's contract over past windows (the back-test's convention for every holding). Each series is labelled synthetic. A contract the package cannot read returns None and keeps the
old rule (a refusal with the old reason)."""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from . import synth_link

LABEL = synth_link.LABEL
MAX_FIXED_RATE = 0.15


def _month_end(ym):
    y, m = int(str(ym)[:4]), int(str(ym)[5:7])
    return dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)


def _date(x):
    try:
        return dt.date.fromisoformat(str(x)[:10])
    except (TypeError, ValueError):
        return None


def _monthly(rate_year):
    return (1.0 + rate_year) ** (1.0 / 12.0) - 1.0


def _an(acct):
    return (acct.get("account_facts") or {}).get("annuity") or {}


def _anniversary_month(an, val):
    """calendar month (1-12) in which the contract anniversary falls, and whether it was assumed"""
    d = _date(an.get("issue_date"))
    if d is not None:
        return d.month, d.day, False
    v = _date(val)
    return v.month, v.day, True


def _year_back(d, years=1):
    return dt.date(d.year - years, d.month, min(d.day, 28))


def fixed_renewal_series(acct, h, panel, val, flags):
    """B1 (full): a fixed annuity whose guarantee is over (or whose rate is unknown): the renewal rate of each anniversary date, held 12 months. -> (series, note) or None"""
    s = synth_link.synth()
    an = _an(acct)
    gp, iss = an.get("guarantee_period_years"), _date(an.get("issue_date"))
    stated = an.get("crediting_rate")
    gmir = an.get("guaranteed_minimum_crediting_rate")
    if stated is not None and not (0.0 <= float(stated) <= MAX_FIXED_RATE):
        stated = None
    am, _ad, assumed = _anniversary_month(an, val)
    n = len(panel.months)
    out = np.zeros(n)
    rate = None
    for t, ym in enumerate(panel.months):
        end = _month_end(ym)
        if rate is None or end.month == am:                      # a new contract year begins after the anniversary month: re-evaluate on that date
            in_guarantee = stated is not None and iss is not None and gp and (end.year - iss.year) * 1.0 + (end.month - iss.month) / 12.0 < gp
            if stated is not None and (iss is None or not gp or in_guarantee):
                rate = float(stated)
            else:
                try:
                    rate = float(s.fixed.renewal_rate(end.isoformat(), "base", gmir))
                except Exception:                                 # a date outside the package's curve: keep the rate of the year before, else the minimum
                    rate = rate if rate is not None else float(gmir or 0.0)
        out[t] = _monthly(rate)
    note = ("fixed annuity %s: the package's renewal rate of each contract anniversary (the curve of that date) held 12 months%s [%s]"
            % (h["holding_id"], "; anniversary month assumed = the valuation month" if assumed else "", LABEL))
    return out, note, 0.0


def _blend_return(panel, blend, flags, hid):
    """monthly total return of a ticker blend of the data panel; a ticker without data in a month drops out and the others are re-weighted that month"""
    have = {t: w for t, w in blend.items() if panel.has(t)}
    if not have:
        return None
    n = len(panel.months)
    num, den = np.zeros(n), np.zeros(n)
    for t, w in have.items():
        r = panel.ret[panel.idx[t]]
        ok = ~np.isnan(r)
        num[ok] += w * r[ok]
        den[ok] += w
    out = np.where(den > 0, num / np.where(den > 0, den, 1.0), np.nan)
    if np.isnan(out).any():
        out = np.where(np.isnan(out), np.asarray(panel.rf), out)
        flags.append("%s: months where no blend ticker has data earn the T-bill rate" % hid)
    dropped = sorted(set(blend) - set(have))
    if dropped:
        flags.append("%s: blend tickers not in the data panel, left out and re-weighted: %s" % (hid, ", ".join(dropped)))
    return out


def variable_series(acct, h, panel, val, persona, flags):
    """B2: variable annuity -> (series, note, annuity_charge override 0.0) or None"""
    s = synth_link.synth()
    cc = synth_link.complete(acct, h, val, persona, "base")
    blend, fees = cc.get("va_blend"), cc.get("va_fees")
    if not blend or not fees:
        return None
    tr = _blend_return(panel, blend, flags, h["holding_id"])
    if tr is None:
        return None
    an = _an(acct)
    rider = (an.get("annual_charges") or {}).get("rider")
    rider = float(rider) if isinstance(rider, (int, float)) else 0.0
    out = np.array([s.va.net_return(float(r), blend, fees, rider, 1.0 / 12.0) for r in tr])
    src = (cc.get("sources") or {}).get("va_blend", "")
    note = ("variable annuity %s: monthly return of the proxy blend %s (%s) net of contract charges (M&E %.2f%%, administration %.2f%%, sub-account %.2f%%, rider %.2f%%; the funds' own expense ratio is not charged twice) [%s]"
            % (h["holding_id"], ", ".join("%s %.0f%%" % (t, 100 * w) for t, w in blend.items()), src, 100 * fees["mortality_and_expense"], 100 * fees["administrative"],
               100 * fees["subaccount"], 100 * rider, LABEL))
    return out, note, 0.0


def indexed_series(acct, h, panel, val, persona, flags):
    """B3: FIA / RILA -> (series, note, None) or None. The existing annual_charge (stated layers) stays."""
    s = synth_link.synth()
    cc = synth_link.complete(acct, h, val, persona, "base")
    terms = cc.get("index_terms")
    if not isinstance(terms, dict) or not isinstance(terms.get("strategy"), dict):
        return None
    stated = (cc.get("sources") or {}).get("index_terms") == "client record"
    strat = terms["strategy"]
    T = int(strat.get("term_years") or 1)
    an = _an(acct)
    am, ad, assumed = _anniversary_month(an, val)
    n = len(panel.months)
    out = np.zeros(n)
    credited = 0
    for t, ym in enumerate(panel.months):
        end = _month_end(ym)
        if end.month != am:
            continue
        start = _year_back(end.replace(day=min(ad, 28)), T)
        try:
            r = s.indexed.credited_return(start.isoformat(), strat, terms if stated else None)
        except Exception:
            r = None
        if r and r.get("credited") is not None:
            out[t] = float(r["credited"]) if r["credited"] == r["credited"] else 0.0
            credited += 1
    if credited == 0:
        return None
    kind = "RILA" if (strat.get("family") == "index_linked" or strat.get("method") in ("buffer", "floor")) else "FIA"
    note = ("indexed annuity %s (%s): level inside each contract year, credited in the anniversary month with the %s terms (%s); %d credits in the data; %s%s [%s]"
            % (h["holding_id"], kind, "client's stated" if stated else "package-solved at each term start", strat.get("method"), credited,
               "interim value of a RILA is not modelled (level inside the term)" if kind == "RILA" else "no value change inside a term",
               "; anniversary month assumed = the valuation month" if assumed else "", LABEL))
    return out, note, None


def _household(persona, val):
    s = synth_link.synth()
    try:
        return s.household(persona, val)
    except TypeError:
        return s.household(persona)


def income_series(acct, h, panel, val, persona, flags):
    """B4: income annuity as a stream -> (series, note, annuity_charge override 0.0) or None"""
    s = synth_link.synth()
    if persona is None:
        return None
    an = _an(acct)
    cc = synth_link.complete(acct, h, val, persona, "base")
    inc = an.get("annual_income_amount")
    est = cc.get("income_estimate")
    src = "client record"
    if not inc and est:
        inc, src = est.get("annual_income"), est.get("source")
    if not inc or inc <= 0:
        return None
    hh = _household(persona, val)
    who = an.get("annuitant")
    age_v = hh.spouse_age if who == "spouse" and getattr(hh, "spouse_age", None) else hh.primary_age
    joint = hh.spouse_age if (an.get("payout_option") == "joint_and_survivor" and getattr(hh, "spouse_age", None)) else None
    start_age = an.get("income_start_age") or age_v
    option = "period_certain" if an.get("payout_option") == "period_certain" else "life_only"
    cola = (an.get("income_cola") or {})
    g = float(cola["fixed_rate"]) if cola.get("kind") == "fixed" and cola.get("fixed_rate") is not None else None
    vd = _date(val)
    n = len(panel.months)
    started = bool(an.get("annuitised")) or bool(_date(an.get("income_start_date")) and _date(an.get("income_start_date")) <= vd) or (an.get("income_start_age") is not None and an["income_start_age"] <= age_v + 1e-9)
    cpi_linked = cola.get("kind") == "cpi"
    cpi = np.asarray(getattr(panel, "cpi", []), dtype=float)
    if len(cpi) == n + 1 and np.isnan(cpi).any() and (~np.isnan(cpi)).sum() >= 2:      # a month without a print (the data has one): interpolate it
        ok = ~np.isnan(cpi)
        cpi = np.interp(np.arange(len(cpi)), np.flatnonzero(ok), cpi[ok])
    if cpi_linked and (len(cpi) != n + 1 or not np.isfinite(cpi).all() or (cpi <= 0).any()):
        cpi_linked = False                                              # no CPI in the data panel: flat dollars, said in the note
        cpi_missing = True
    else:
        cpi_missing = False
    cache = {}

    def pv_int(a, dstr):
        """PV of the stream for an annuitant of whole age `a` on the curve of date `dstr`; a started contract is in force whatever the age (it is replayed as held), a deferred one waits for start_age.
        Marked to the rates of each month, like every bond in the panel: a lifetime income stream is a long-duration fixed-income asset (decision D-065)."""
        key = (a, dstr)
        if key not in cache:
            defer = 0 if started else max(0, int(round(start_age - a)))
            kw = dict(option=option, certain_years=an.get("period_certain_years") or 0, joint_age=(joint - (age_v - a)) if joint is not None else None,
                      survivor_pct=an.get("survivor_percent") or 1.0, defer_years=defer, cola=("cpi" if cpi_linked else g))
            v = float(s.income.value_of_income(dstr, inc, a, **kw))
            if not math.isfinite(v) or v <= 0:
                raise ValueError("income value not positive at age %s" % a)
            cache[key] = v
        return cache[key]

    def pv_at(age, dstr):
        a0 = int(math.floor(age))
        w = age - a0
        return (1.0 - w) * pv_int(a0, dstr) + w * pv_int(a0 + 1, dstr)             # linear in age between whole ages: no yearly steps

    pv = np.zeros(n + 1)                                            # pv[t + 1] = PV at the end of return month t; pv[0] = the month before the first
    pay = np.zeros(n)
    first = _month_end(panel.months[0])
    before_first = _month_end("%04d-%02d" % (first.year - (first.month == 1), (first.month - 2) % 12 + 1))
    try:
        for t in range(-1, n):
            d = _month_end(panel.months[t]) if t >= 0 else before_first
            age_t = age_v - (vd - d).days / 365.25
            level = (cpi[t + 1] / cpi[-1]) if cpi_linked else 1.0          # a CPI-linked income was inc x (price level then / price level now) in nominal dollars; the real PV is in dollars of that date
            pv[t + 1] = pv_at(age_t, d.isoformat()) * level
            if t >= 0 and (started or age_t >= start_age):
                grow = (1.0 + g) ** max(0.0, age_t - start_age) if g else 1.0
                pay[t] = inc * grow * level / 12.0
    except Exception:
        return None
    out = (pv[1:] + pay) / pv[:-1] - 1.0
    note = ("income annuity %s: a cash-flow stream: monthly return = (PV of the remaining stream on that month's rates and the annuitant's age + the month's payment of $%.0f a year) / (PV the month before) - 1, "
            "marked to each month's rates like every bond in the panel (rate risk shows in the worst-fall rows); income from %s%s; %s; payments are not taxed as paid, the end value is taxed as the contract's bucket [%s]"
            % (h["holding_id"], inc, src, ", joint life" if joint is not None else "",
               ("the income is linked to CPI (the panel's CPI, real curve)" if cpi_linked else ("CPI link requested but the panel has no CPI: flat dollars" if cpi_missing else "level dollars" if not g else "income grows %.1f%% a year" % (100 * g))), LABEL))
    return out, note, 0.0


def build(acct, h, panel, val, persona, flags):
    """-> (series array over panel.months, note, annuity_charge override or None) or None (the old rule decides). Never raises."""
    if not synth_link.available():
        return None
    try:
        pt = h.get("product_type")
        an = _an(acct)
        if pt == "variable_annuity":
            r = variable_series(acct, h, panel, val, persona, flags)
        elif pt == "indexed_annuity":
            r = indexed_series(acct, h, panel, val, persona, flags)
        elif pt == "income_annuity" or an.get("annuitised"):
            r = income_series(acct, h, panel, val, persona, flags)
        elif pt == "fixed_annuity":
            r = fixed_renewal_series(acct, h, panel, val, flags)
        else:
            return None
    except Exception as e:                                         # the package cannot read this contract: the old rule (and its refusal) stands
        flags.append("%s: the synthetic annuity package could not build a series (%s: %s); the old rule applies" % (h.get("holding_id"), type(e).__name__, str(e)[:120]))
        return None
    if r is None:
        return None
    ser, note, ch = r
    ser = np.asarray(ser, dtype=float)
    if len(ser) != len(panel.months) or not np.isfinite(ser).all():
        flags.append("%s: the synthetic series has holes; the old rule applies" % h.get("holding_id"))
        return None
    return ser, note, ch
