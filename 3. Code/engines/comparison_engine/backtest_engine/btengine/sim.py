"""S layer, REFERENCE loop: replay one Book over one window, month by month (ARCHITECTURE section 3).

This plain loop is the reference. The batched version (fastsim.py) must reproduce it before it is trusted
(tests/test_properties.py checks it on generated books under every rebalance rule).

Levels:  gross     market only (no fees, no trade costs, no tax)
         net_fees  advisory / plan / annuity charges and trade costs, no tax
         net_tax   net_fees + yearly tax on the household + after-tax ending value
Order inside a month: market move and distributions -> annuity charges -> advisory fee -> rebalance -> tax settlement -> record.
Rebalancing: `shared` (default, B55) is the team's shared rule, SR-2 by default (SR-1 by settings; shared_rebalance.py, the same file as the retirement
engine's); `annual`, `quarterly`, `threshold` are the older per-account rules (B7), `none` leaves the portfolio to drift.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

import numpy as np

from . import shared_rebalance as SR
from . import taxes
from .intake import BUCKET_DEFERRED, BUCKET_NQ, BUCKET_TAXABLE

LT_MONTHS = 12
THRESHOLD_BAND = 0.05
EPS = 1e-9
REBALANCE_RULES = ("shared", "annual", "none", "quarterly", "threshold")
INC_KEYS = ("q", "o", "lt", "roc", "ex", "unk")


@dataclass
class SimResult:
    level: str
    rebalance: str
    start: int
    end: int
    values: np.ndarray            # value at the end of each month (pre-tax), len = months
    start_value: float
    returns: np.ndarray           # monthly time-weighted return
    fees: np.ndarray
    costs: np.ndarray
    taxes: np.ndarray
    income: dict                  # q, o, lt, roc, ex, unk dollars over the window (all accounts)
    trades: int
    turnover: float               # dollars traded / average value, a year
    end_after_tax: float | None
    end_after_tax_lump: float | None
    end_tax_detail: dict | None
    tax_detail: dict = field(default_factory=dict)
    weights_start: dict = field(default_factory=dict)
    weights_end: dict = field(default_factory=dict)
    by_position_gain: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    income_m: np.ndarray | None = None
    after_tax_path: np.ndarray | None = None
    after_tax_start: float | None = None
    allocation: dict | None = None     # month-by-month weights by asset class and by account (track=True)


def _series(pos, panel, start, end):
    """-> (total return, income dict of fractions, unknown-character qualified share) over the window for one position"""
    n = end - start + 1
    src = pos.source
    zero = np.zeros(n)
    inc = {k: zero.copy() for k in INC_KEYS}
    if src[0] == "panel":
        i = panel.idx[src[1]]
        r = panel.ret[i, start:end + 1]
        for k in inc:
            inc[k] = np.nan_to_num(panel.inc[k][i, start:end + 1])
        uq = float(panel.unk_q_base[i])
    elif src[0] == "splice":                      # labelled proxy run only: the proxy's months before the product's first month
        i, j = panel.idx[src[1]], panel.idx[src[2]]
        r = panel.ret[i, start:end + 1].copy()
        own = ~np.isnan(r)
        r[~own] = panel.ret[j, start:end + 1][~own]
        for k in inc:
            inc[k] = np.where(own, np.nan_to_num(panel.inc[k][i, start:end + 1]), np.nan_to_num(panel.inc[k][j, start:end + 1]))
        uq = float(panel.unk_q_base[i])
    elif src[0] == "rf":
        r = panel.rf[start:end + 1]
        inc["o"] = r.copy()
        uq = 0.0
    elif src[0] == "deposit":
        r = panel.deposit[src[1]][start:end + 1]
        inc["o"] = r.copy()
        uq = 0.0
    elif src[0] == "rate":
        r = np.full(n, (1 + src[1]) ** (1 / 12) - 1)
        uq = 0.0
    elif src[0] == "series":                      #: an annuity's monthly series built from the synthetic package (annuity_series): variable, indexed, income, renewing fixed
        r = np.asarray(pos.series[start:end + 1], dtype=float)
        uq = 0.0
    else:
        raise ValueError("missing series")
    return r, inc, uq


class _Lot:
    __slots__ = ("v", "b", "age")

    def __init__(self, v, b, age):
        self.v, self.b, self.age = v, b, age


def _sell_from_lots(lots, amount, taxable, ev, how="least_tax"):
    """sell `amount` dollars from lots; record gains in ev (taxable). Lots with unknown basis (b None) sell with gain unknown -> ev['unknown_basis'] flag."""
    if amount <= EPS:
        return 0.0
    tot = sum([l.v for l in lots])
    amount = min(amount, tot)
    if how == "oldest_first" and taxable:                       # SR-1 option lot_order = oldest_first: oldest lot first
        left = amount
        for l in sorted(lots, key=lambda l: -l.age):
            if left <= EPS:
                break
            s = min(l.v, left)
            f = s / l.v if l.v > 0 else 0.0
            if l.b is None:
                ev["unknown_basis"] = True
            else:
                bs = l.b * f
                ev["lt" if l.age >= LT_MONTHS else "st"] += s - bs
                l.b -= bs
            l.v -= s
            left -= s
        lots[:] = [l for l in lots if l.v > 1e-7]
        return amount
    if how == "pro_rata" or not taxable:
        f = amount / tot if tot > 0 else 0.0
        for l in lots:
            s = l.v * f
            if taxable:
                if l.b is None:
                    ev["unknown_basis"] = True
                    l.v -= s
                    continue
                bs = l.b * f
                g = s - bs
                ev["lt" if l.age >= LT_MONTHS else "st"] += g
                l.b -= bs
            l.v -= s
    else:
        def key(l):
            if l.b is None:
                return (2, 0.0)
            ratio = l.b / l.v if l.v > 0 else 0.0
            return (0, -ratio) if l.b >= l.v else (1, -ratio)     # losses first, then highest basis per dollar
        left = amount
        for l in sorted(lots, key=key):
            if left <= EPS:
                break
            s = min(l.v, left)
            f = s / l.v if l.v > 0 else 0.0
            if l.b is None:
                ev["unknown_basis"] = True
            else:
                bs = l.b * f
                ev["lt" if l.age >= LT_MONTHS else "st"] += s - bs
                l.b -= bs
            l.v -= s
            left -= s
    lots[:] = [l for l in lots if l.v > 1e-7]
    return amount


def rebalance_due(rule, k, n):
    """calendar rules (annual / quarterly / none); threshold is decided from the weights by the caller"""
    step = k + 1
    if rule == "annual":
        return step % 12 == 0 and k != n - 1
    if rule == "quarterly":
        return step % 3 == 0 and k != n - 1
    return False


def _add_months(d: str, m: int) -> str:
    x = dt.date.fromisoformat(d)
    y, mo = divmod(x.month - 1 + m, 12)
    return dt.date(x.year + y, mo + 1, min(x.day, 28)).isoformat()


def simulate(book, panel, start, end, level="net_tax", rebalance="shared", band="base", cost_book=None, track_after_tax=False, rb_cfg=None,
             decision_cost_book=None, decision_rb_cfg=None, record=None, follow=None):
    """rb_cfg: the shared-rule settings, SR-2 by default (shared_rebalance.config) when rebalance == "shared"; None = the defaults.
    record / follow (, 30 Nov 2026): a band run (unknown dividend type, trade-cost case) must differ from the base run ONLY by what
    it varies. SR-1 is a threshold rule: a few dollars more or less of tax cash can tip one extra trade, and the band then measured
    path noise in the WRONG direction (all-unknown-ordinary ending ABOVE the base). The base run fills `record` with its decisions
    (the months it rebalanced and the legs it kept); a band run given `follow` rebalances in exactly those months, exactly those legs
    (sized on its own values), with no minimum-trade or cost filter of its own."""
    if rebalance not in REBALANCE_RULES:
        raise ValueError(f"rebalance must be one of {REBALANCE_RULES}")
    if rebalance == "shared":
        rb_cfg = rb_cfg or SR.config("shared")
        if not SR.active(rb_cfg):
            rebalance = "none"
    tax_on = level == "net_tax"
    fees_on = level in ("net_fees", "net_tax")
    n = end - start + 1
    notes = []
    positions = book.positions()
    acct_of = {a.account_id: a for a in book.accounts}
    S = []
    for p in positions:
        r, inc, uq = _series(p, panel, start, end)
        if band == "low":
            uq = 1.0
        elif band == "high":
            uq = 0.0
        taxable = p.bucket == BUCKET_TAXABLE
        if taxable:
            lots = [_Lot(l.value, l.basis, l.age_months) for l in p.lots]
        else:
            lots = [_Lot(sum(l.value for l in p.lots), sum((l.basis or 0.0) for l in p.lots) if p.bucket == BUCKET_NQ else None, 0)]
        tradable = p.source[0] in ("panel", "rf", "deposit", "splice") and p.exit_terms is None and p.managed
        S.append({"p": p, "r": r, "inc": inc, "uq": uq, "taxable": taxable, "lots": lots, "tradable": tradable, "gain": 0.0})
    by_acct = {}
    for s in S:
        by_acct.setdefault(s["p"].account_id, []).append(s)
    v0 = sum(sum(l.v for l in s["lots"]) for s in S)
    for aid, ss in by_acct.items():
        tv = sum(sum(l.v for l in s["lots"]) for s in ss if s["tradable"])
        for s in ss:
            s["w0"] = (sum([l.v for l in s["lots"]]) / tv) if (s["tradable"] and tv > 0) else 0.0
    wstart = {s["p"].pid: sum([l.v for l in s["lots"]]) / v0 for s in S} if v0 > 0 else {}
    sr_accounts = sr_targets = None
    sr_flags = set()
    sr_risk = None
    if rebalance == "shared":
        sr_accounts = _sr_view(book, S)
        _sr_refresh(sr_accounts)                  # day-0 values: the targets are the day-0 class mix
        sr_targets = SR.targets(sr_accounts, rb_cfg)
        if rb_cfg["loss_stop"]:                   #: the loss stop of SR-2 needs a risk model {classes, mu, cov, limit} handed in as the setting (the comparison engine does); a plain true has none here
            sr_risk = SR.risk_from_model(rb_cfg["loss_stop"], sr_targets) if isinstance(rb_cfg["loss_stop"], dict) and sr_targets else None
            if sr_risk is None and sr_targets and SR.active(rb_cfg):
                sr_flags.add(SR.STOP_NOT_APPLIED_FLAG)

    values, rets, fees, costs, taxes_paid = (np.zeros(n) for _ in range(5))
    income = {k: 0.0 for k in INC_KEYS}
    ev = taxes.empty_events()
    carry = (0.0, 0.0)                           # capital-loss carryover (short-term, long-term)
    trades, traded = 0, 0.0
    tax_detail = {"federal": 0.0, "state": 0.0, "niit": 0.0, "years": []}
    prev_total = v0
    unknown_basis = False
    base = book.baseline
    rule = book.deferred_rule or taxes.deferred_rule(base.age)
    classes = sorted({(s["p"].exposure_class or s["p"].product_type or "unknown") for s in S})
    sers = sorted({_series_name(s["p"]) for s in S})
    alloc = ({"by_holding_series": {x: np.zeros(n) for x in sers}, "by_asset_class": {c: np.zeros(n) for c in classes},
              "by_account": {a: np.zeros(n) for a in by_acct}} if track_after_tax else None)

    def pv(s):
        return sum([l.v for l in s["lots"]])

    def settle():
        nonlocal ev, carry, unknown_basis
        e = dict(ev)
        if e.pop("unknown_basis", False):
            unknown_basis = True
        t = taxes.incremental_tax(base, e, carry_in=carry)
        e["carry_in"] = list(carry)
        carry = (t["carry_st"], t["carry_lt"])
        ev = taxes.empty_events()
        return t, e

    at_path = np.full(n, np.nan)
    income_m = np.zeros(n)
    at_start = None
    if tax_on:                                  # the same rule at day 0, so after-tax growth compares like with like
        at_start = _liquidation(S, ev, carry, base, False, rule)[0]
    for k in range(n):
        m_total_fee = m_cost = m_tax = 0.0
        inc_before = sum(income.values())
        # 1. market move and distributions
        for s in S:
            v_prev = pv(s)
            if v_prev <= 0:
                continue
            r = float(s["r"][k])
            if math.isnan(r):
                raise ValueError("NaN return inside a window")
            inc = {key: float(a[k]) for key, a in s["inc"].items()}
            d_frac = sum(inc.values())
            if s["taxable"]:
                price_ret = r - d_frac
                for l in s["lots"]:
                    l.v *= (1 + price_ret)
                cash = v_prev * d_frac
                for key in income:
                    income[key] += v_prev * inc[key]
                uq = s["uq"]
                ev["q"] += v_prev * (inc["q"] + inc["unk"] * uq)
                ev["o"] += v_prev * (inc["o"] + inc["unk"] * (1 - uq))
                ev["lt"] += v_prev * inc["lt"]
                roc = v_prev * inc["roc"]
                if roc > 0:                                   # return of capital lowers basis; beyond basis it is a gain
                    known = [l for l in s["lots"] if l.b is not None]
                    tb = sum(l.b for l in known)
                    if tb > 0:
                        f = min(1.0, roc / tb)
                        for l in known:
                            l.b *= (1 - f)
                        if roc > tb:
                            ev["lt"] += roc - tb
                if cash > 0:
                    s["lots"].append(_Lot(cash, cash, 0))
            else:
                for key in income:
                    income[key] += v_prev * inc[key]
                for l in s["lots"]:
                    l.v *= (1 + r)
            s["gain"] += pv(s) - v_prev
        # 2. annuity contract charges, 3. advisory and plan fees
        if fees_on:
            for s in S:
                ch = s["p"].annuity_charge
                if ch > 0:
                    f = ch / 12
                    for l in s["lots"]:
                        d = l.v * f
                        l.v -= d
                        m_total_fee += d
                        s["gain"] -= d
            for aid, ss in by_acct.items():
                rate = acct_of[aid].fee_rate
                if rate <= 0:
                    continue
                av = sum(pv(s) for s in ss)
                fee = av * rate / 12
                if fee <= 0:
                    continue
                for s in ss:
                    share = pv(s) / av if av > 0 else 0.0
                    _sell_from_lots(s["lots"], fee * share, s["taxable"], ev, "pro_rata")
                    s["gain"] -= fee * share
                m_total_fee += fee
        # 4. rebalance: the shared rule SR-1 (household asset classes, inside each account, the same code as the retirement engine)
        if rebalance == "shared" and SR.check_due(rb_cfg, k + 1):
            _sr_refresh(sr_accounts)
            if sr_targets and ((k in follow["months"]) if follow is not None else SR.outside_band(rb_cfg, sr_accounts, sr_targets, risk=sr_risk)):
                _, tot_tr = SR.class_values(sr_accounts, sr_targets)
                lines = SR.plan_lines(sr_accounts, sr_targets, rb_cfg)
                if follow is not None:                                    # the base run's legs only, none filtered again
                    keep = follow["legs"].get(k, set())
                    lines = {key: v for key, v in lines.items() if key in keep}
                    plan = SR.filter_and_cost(lines, dict(rb_cfg, min_trade={}), tot_tr, sr_leg_cost(cost_book, rb_cfg), sr_flags,
                                              decision_cost=lambda *_a: 0.0)
                else:
                    plan = SR.filter_and_cost(lines, rb_cfg, tot_tr, sr_leg_cost(cost_book, rb_cfg), sr_flags,
                                              decision_cost=(sr_leg_cost(decision_cost_book, decision_rb_cfg or rb_cfg) if decision_cost_book is not None else None))   # a cost band prices the base trades
                if record is not None:
                    key_of = {id(h): key for key, (_acc, h, _amt) in lines.items()}
                    record.setdefault("months", set()).add(k)
                    record.setdefault("legs", {})[k] = {key_of[id(h)] for d in plan.values() for h, _ in d["sells"] + d["buys"] if id(h) in key_of}
                how = "least_tax" if rb_cfg["lot_order"] == "highest_basis_first" else "oldest_first"
                for d in plan.values():
                    moved = sum(a for _, a in d["sells"])
                    for h, a in d["sells"]:
                        s = h["_s"]
                        _sell_from_lots(s["lots"], a, s["taxable"], ev, how)
                        trades += 1
                        traded += a
                    scale = 1.0 if fees_on else (moved / (moved - d["costs"]) if moved - d["costs"] > EPS else 1.0)   # gross level: no costs
                    for h, a in d["buys"]:
                        amt = a * scale
                        if amt > 0:
                            h["_s"]["lots"].append(_Lot(amt, amt, 0))
                            trades += 1
                            traded += amt
                    if fees_on:
                        m_cost += d["costs"]
        # 4. rebalance (older per-account rules)
        step = k + 1
        due = rebalance_due(rebalance, k, n)
        if rebalance == "threshold":
            for aid, ss in by_acct.items():
                tv = sum(pv(s) for s in ss if s["tradable"])
                if tv > 0 and any(abs(pv(s) / tv - s["w0"]) > THRESHOLD_BAND for s in ss if s["tradable"]):
                    due = True
        if due:
            for aid, ss in by_acct.items():
                tr = [s for s in ss if s["tradable"]]
                if len(tr) < 2:
                    continue
                tv = sum(pv(s) for s in tr)
                if tv <= 0:
                    continue
                proceeds = 0.0
                buys = []
                for s in tr:
                    diff = pv(s) - s["w0"] * tv
                    if diff > 0.01:
                        sold = _sell_from_lots(s["lots"], diff, s["taxable"], ev, "least_tax")
                        c = min(_trade_cost(cost_book, s["p"], sold), sold) if fees_on else 0.0
                        proceeds += sold - c
                        m_cost += c
                        trades += 1
                        traded += sold
                    elif diff < -0.01:
                        buys.append((s, -diff))
                need = sum(b for _, b in buys)
                if need <= 0 and proceeds > 0:          # nothing underweight enough: the money goes back by target weight, no charge
                    buys = [(s, s["w0"]) for s in tr if s["w0"] > 0]
                    need = sum(b for _, b in buys)
                    free_buy = True
                else:
                    free_buy = False
                for s, b in buys:
                    amt = proceeds * b / need if need > 0 else 0.0
                    c = 0.0 if free_buy or not fees_on else min(_trade_cost(cost_book, s["p"], amt), amt)
                    amt -= c
                    m_cost += c
                    if amt > 0:
                        s["lots"].append(_Lot(amt, amt, 0))
                        if not free_buy:
                            trades += 1
                            traded += amt
        # 5. yearly tax settlement (every 12 months from the window start), paid from the taxable accounts
        if tax_on and step % 12 == 0 and k != n - 1:
            t, e = settle()
            tax_detail["years"].append({"month": k, "events": e, "tax": t["total"], "federal": t["federal"], "state": t["state"],
                                        "niit": t["niit"], "carry_out": [t["carry_st"], t["carry_lt"]]})
            for key in ("federal", "state", "niit"):
                tax_detail[key] += t[key]
            due_tax = t["total"]
            tx = [s for s in S if s["taxable"] and pv(s) > 0]
            tv = sum(pv(s) for s in tx)
            if due_tax >= 0:
                pay = min(due_tax, tv)
                if pay < due_tax - 0.01:
                    notes.append(f"month {k}: tax {due_tax:.0f} exceeds the taxable accounts {tv:.0f}; paid {pay:.0f}")
                for s in tx:
                    _sell_from_lots(s["lots"], pay * pv(s) / tv, True, ev, "pro_rata")
            else:                                   # a loss deduction lowers the household's tax: the saving is credited to the taxable accounts
                tgt = tx or [s for s in S if s["taxable"]]
                pay = due_tax if tgt else 0.0
                tv2 = sum(pv(s) for s in tgt)
                for s in tgt:
                    amt = -pay * (pv(s) / tv2 if tv2 > 0 else 1.0 / len(tgt))
                    s["lots"].append(_Lot(amt, amt, 0))
            m_tax += pay
        # ages
        for s in S:
            for l in s["lots"]:
                l.age += 1
        total = sum(pv(s) for s in S)
        if track_after_tax and tax_on:
            a = _liquidation(S, ev, carry, base, unknown_basis, rule)[0]
            at_path[k] = np.nan if a is None else a
        if alloc is not None and total > 0:
            for s in S:
                alloc["by_asset_class"][s["p"].exposure_class or s["p"].product_type or "unknown"][k] += pv(s) / total
                alloc["by_account"][s["p"].account_id][k] += pv(s) / total
                alloc["by_holding_series"][_series_name(s["p"])][k] += pv(s) / total
        values[k] = total
        income_m[k] = sum(income.values()) - inc_before
        rets[k] = total / prev_total - 1 if prev_total > 0 else 0.0
        prev_total = total
        fees[k], costs[k], taxes_paid[k] = m_total_fee, m_cost, m_tax

    # after-tax ending value (ONE rule for every portfolio)
    after = lump = None
    detail = None
    if tax_on:
        end_date = _add_months(book.valuation_date, n)
        after, lump, detail = _liquidation(S, ev, carry, base, unknown_basis, rule, lump=True,
                                           exit_rate=(lambda et: _exit_rate(cost_book, et, end_date)))
        if after is None:
            notes.append("after-tax value refused: a taxable lot (or an annuity's investment in the contract) has an unknown basis")
    vend = values[-1] if n else v0
    wend = {s["p"].pid: pv(s) / vend for s in S} if vend > 0 else {}
    avg = float(np.mean(values)) if n else v0
    res = SimResult(level, rebalance, start, end, values, v0, rets, fees, costs, taxes_paid, income, trades,
                    traded / avg * 12 / n if avg > 0 and n else 0.0, after, lump, detail, tax_detail, wstart, wend,
                    {s["p"].pid: s["gain"] for s in S}, notes)
    res.income_m = income_m
    res.after_tax_path = at_path if track_after_tax else None
    res.after_tax_start = at_start
    res.allocation = alloc
    if sr_flags:
        notes.extend(sorted(sr_flags))
    return res


def _series_name(p):
    src = p.source
    return src[1] if src[0] in ("panel", "splice") else ("T-bill" if src[0] == "rf" else (f"deposit {src[1]}" if src[0] == "deposit" else (p.label or src[0])))


def _exit_rate(cb, exit_terms, date):
    if cb is None or not exit_terms:
        return 0.0, None
    try:
        return cb.exit_rate(exit_terms, date)
    except Exception as e:  # unreadable terms: flagged, not charged
        return 0.0, f"exit terms unreadable: {e}"


def _liquidation(S, ev, carry, base, unknown_basis, rule, lump=False, exit_rate=None):
    """after-tax value if everything were turned into spendable money (ARCHITECTURE section 4, decision B27):
    taxable lots sold now (tax with the year's events so far, on top of income);
    tax-deferred money and a non-qualified annuity's gain withdrawn evenly over rule.years years, on top of income
    (the average rate on one year's withdrawal); Roth / HSA in full.
    lump=True adds the cash-out-today band: everything withdrawn in one year, less surrender charges due at the end date."""
    last_ev = {k: ev.get(k, 0.0) for k in ("q", "o", "st", "lt")}
    sale = {"st": 0.0, "lt": 0.0}
    deferred = nq_gain = taxable_v = total = 0.0
    unknown = unknown_basis or ev.get("unknown_basis", False)
    for s in S:
        v = sum([l.v for l in s["lots"]])
        total += v
        b = s["p"].bucket
        if s["taxable"]:
            taxable_v += v
            for l in s["lots"]:
                if l.b is None:
                    unknown = True
                    continue
                sale["lt" if l.age >= LT_MONTHS else "st"] += l.v - l.b
        elif b == BUCKET_DEFERRED:
            deferred += v
        elif b == BUCKET_NQ:
            nq_gain += max(0.0, v - sum(l.b or 0.0 for l in s["lots"]))
    if unknown:
        return None, None, None
    comb = dict(last_ev)
    comb["st"] += sale["st"]
    comb["lt"] += sale["lt"]
    t_last = taxes.incremental_tax(base, comb, carry_in=carry)
    t_def, avg_rate = taxes.deferred_tax(base, deferred, nq_gain, rule)
    after = total - t_last["total"] - t_def
    if not lump:
        return after, None, None
    early = (deferred + nq_gain) if base.age < 59.5 else 0.0
    t_lump = taxes.incremental_tax(base, comb, early=early, extra_ordinary=deferred + nq_gain, extra_ordinary_nii=nq_gain, carry_in=carry)
    surrender, sflags = 0.0, []
    if exit_rate is not None:
        for s in S:
            et = s["p"].exit_terms
            if et:
                rate, fl = exit_rate(et)
                surrender += (rate or 0.0) * sum([l.v for l in s["lots"]])
                if fl:
                    sflags.append(f"{s['p'].pid}: {fl}")
    detail = {"year_and_sale_tax": t_last["total"], "deferred_tax": t_def, "deferred_average_rate": avg_rate,
              "deferred_rule": rule.describe(), "marginal_ordinary_rate": taxes.marginal_ordinary_rate(base),
              "deferred_value": deferred, "nq_annuity_gain": nq_gain, "taxable_value": taxable_v, "lump_sum_tax": t_lump["total"],
              "surrender_charges_at_end": surrender, "surrender_flags": sflags, "state_flag": t_last.get("flag"),
              "sale_events": dict(comb), "carry_in": list(carry)}
    return after, total - t_lump["total"] - surrender, detail


def _trade_cost(cb, p, amount):
    if cb is None or amount <= 0 or p.source[0] not in ("panel", "splice"):
        return 0.0
    t = p.ticker or p.source[1]
    if not cb.known(t):
        return 0.0
    try:
        return cb.trade_charge(t) + cb.half_spread(t) * amount
    except KeyError:
        return cb.half_spread(t) * amount


# ---------------------------------------------------------------------------------------------- SR-1 (shared rule) adapters
_ANNUITY_TYPES = ("fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity")


def _sr_kind(acc):
    """the retirement engine's account kind (_account_kind there), from the back-test's account"""
    if acc.bucket == BUCKET_TAXABLE:
        return "taxable"
    if acc.account_type == "annuity_nonqualified" or acc.bucket == BUCKET_NQ:
        return "annuity_nonqualified"
    if acc.bucket == BUCKET_DEFERRED:
        return "tax_deferred"
    if acc.account_type in ("roth_ira", "plan_401k_roth", "tax_free"):       # "tax_free" = a simple-format Roth account
        return "roth"
    return "other_tax_free"


def _sr_view(book, S):
    """the accounts as the shared rule sees them: holding views whose `value` is refreshed before every check.
    A holding the back-test cannot trade (no price series, exit charges, a fixed credited rate) stays out of the targets."""
    by_pid = {s["p"].pid: s for s in S}
    out = []
    for a in book.accounts:
        ann = any((p.product_type in _ANNUITY_TYPES) for p in a.positions) or None
        hs = []
        for p in a.positions:
            s = by_pid.get(p.pid)
            if s is None or not s["tradable"]:
                continue
            hs.append({"id": p.pid, "cls": p.exposure_class or p.product_type or "unknown", "value": 0.0, "ticker": p.ticker or (p.source[1] if p.source[0] in ("panel", "splice") else None),
                       "product_type": p.product_type,
                       "cost_to_sell_per_trade": getattr(p, "cost_to_sell_per_trade", None), "cost_to_sell_pct": getattr(p, "cost_to_sell_pct", None), "_s": s})
        out.append({"id": a.account_id, "kind": _sr_kind(a), "type": a.account_type, "scope": a.scope, "annuity": ann, "annuity_scheduled": False, "holdings": hs})
    return out


def _sr_refresh(accounts):
    for acc in accounts:
        for h in acc["holdings"]:
            h["value"] = sum([l.v for l in h["_s"]["lots"]])


def sr_leg_cost(cost_book, cfg):
    """leg_cost(holding view, amount, flags) for the shared rule, from the cost table rows the transition engine's cost book holds"""
    tc = cfg["trade_costs"]
    prod = getattr(getattr(cost_book, "book", cost_book), "prod", None) or {}

    def leg(h, amount, flags=None):
        return SR.leg_cost_from_row(h, prod.get(h.get("ticker") or ""), amount, tc, flags)
    return leg
