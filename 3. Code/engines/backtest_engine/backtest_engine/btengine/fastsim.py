"""S layer, BATCHED: the gross and net_fees levels for many windows of one length at once (numpy).

At these two levels a position's value never depends on its lots (no tax is paid), so the whole book is a matrix of
position values and every month is a few array operations over (windows x positions). The rules are the reference
loop's (sim.py), step for step: market move with distributions reinvested, annuity charges, advisory fee pro rata,
rebalance inside each account back to the starting weights (sells above 1 cent first, proceeds net of trade costs
spread over the underweight holdings, or back by target weight if none is underweight), trade cost
= min(charge + half spread x amount, amount).

The net_tax level needs lots and the household's tax and stays in the reference loop.
tests/test_properties.py checks this module against sim.simulate on generated books under every rebalance rule.
"""
from __future__ import annotations

import numpy as np

from .sim import THRESHOLD_BAND, _series, rebalance_due


class Batch:
    """per-window results, arrays of shape (windows, months) / (windows,)"""

    def __init__(self, starts, months, values, fees, costs, trades, traded, v0):
        self.starts, self.months = starts, months
        self.values, self.fees, self.costs = values, fees, costs
        self.trades, self.traded, self.start_value = trades, traded, v0
        prev = np.concatenate([np.full((values.shape[0], 1), v0), values[:, :-1]], axis=1)
        self.returns = np.where(prev > 0, values / np.where(prev > 0, prev, 1.0) - 1, 0.0)
        avg = values.mean(axis=1)
        self.turnover = np.where(avg > 0, traded / np.where(avg > 0, avg, 1.0) * 12 / months, 0.0)


def _trade_terms(cb, p):
    """(fixed charge, half spread) of one position: the reference _trade_cost as two numbers"""
    if cb is None or p.source[0] not in ("panel", "splice"):
        return 0.0, 0.0
    t = p.ticker or p.source[1]
    if not cb.known(t):
        return 0.0, 0.0
    try:
        hs = cb.half_spread(t)
    except KeyError:
        return 0.0, 0.0
    try:
        return cb.trade_charge(t), hs
    except KeyError:
        return 0.0, hs


def _cost(charge, hs, amt):
    """reference rule: 0 when nothing trades, else min(charge + hs * amount, amount)"""
    return np.where(amt > 0, np.minimum(charge + hs * amt, amt), 0.0)


def simulate_batch(book, panel, starts, months, level="net_fees", rebalance="annual", cost_book=None):
    """book replayed from every start in `starts`, each for `months` months, at level gross or net_fees -> Batch"""
    if level not in ("gross", "net_fees"):
        raise ValueError("the batched simulator covers gross and net_fees; net_tax runs in sim.simulate")
    if rebalance == "shared":
        raise ValueError("the shared rule SR-1 plans across accounts and runs in sim.simulate (api._batch does that window by window)")
    fees_on = level == "net_fees"
    starts = np.asarray(starts, dtype=int)
    W, L = len(starts), int(months)
    pos = book.positions()
    P = len(pos)
    lo, hi = int(starts.min()), int(starts.max()) + L - 1
    R = np.zeros((P, hi - lo + 1))
    for j, p in enumerate(pos):
        R[j] = _series(p, panel, lo, hi)[0]
    if np.isnan(R).any():
        raise ValueError("NaN return inside a window")
    idx = (starts - lo)[:, None] + np.arange(L)[None, :]            # (W, L) column into R
    v = np.tile(np.array([sum(l.value for l in p.lots) for p in pos], dtype=float), (W, 1))
    v0 = float(v[0].sum())
    acct_ids = []
    for p in pos:
        if p.account_id not in acct_ids:
            acct_ids.append(p.account_id)
    acct_of = {a.account_id: a for a in book.accounts}
    groups = [np.array([j for j, p in enumerate(pos) if p.account_id == a]) for a in acct_ids]
    tradable = np.array([p.source[0] in ("panel", "rf", "deposit", "splice") and p.exit_terms is None and p.managed for p in pos])
    fee_rate = np.array([acct_of[p.account_id].fee_rate for p in pos])
    ann = np.array([p.annuity_charge for p in pos])
    terms = np.array([_trade_terms(cost_book, p) for p in pos]) if P else np.zeros((0, 2))
    charge, hs = (terms[:, 0], terms[:, 1]) if P else (np.zeros(0), np.zeros(0))
    w0 = np.zeros(P)
    for g in groups:
        tg = g[tradable[g]]
        tv = v[0, tg].sum()
        if tv > 0:
            w0[tg] = v[0, tg] / tv
    values, fees, costs = np.zeros((W, L)), np.zeros((W, L)), np.zeros((W, L))
    trades, traded = np.zeros(W), np.zeros(W)
    for k in range(L):
        r = R[:, idx[:, k]].T                                         # (W, P)
        live = v > 0
        v = np.where(live, v * (1 + r), v)
        m_fee = np.zeros(W)
        m_cost = np.zeros(W)
        if fees_on:
            d = v * (ann / 12)
            v = v - d
            m_fee += d.sum(axis=1)
            for g in groups:
                rate = fee_rate[g[0]]
                if rate <= 0:
                    continue
                av = v[:, g].sum(axis=1)
                fee = av * rate / 12
                ok = fee > 0
                share = np.where(av[:, None] > 0, v[:, g] / np.where(av[:, None] > 0, av[:, None], 1.0), 0.0)
                v[:, g] = np.where(ok[:, None], v[:, g] - fee[:, None] * share, v[:, g])
                m_fee += np.where(ok, fee, 0.0)
        # rebalance
        if rebalance == "threshold":
            due = np.zeros(W, dtype=bool)
            for g in groups:
                tg = g[tradable[g]]
                if len(tg) == 0:
                    continue
                tv = v[:, tg].sum(axis=1)
                wt = v[:, tg] / np.where(tv[:, None] > 0, tv[:, None], 1.0)
                due |= (tv > 0) & (np.abs(wt - w0[tg]) > THRESHOLD_BAND).any(axis=1)
        else:
            due = np.full(W, rebalance_due(rebalance, k, L))
        if due.any():
            for g in groups:
                tg = g[tradable[g]]
                if len(tg) < 2:
                    continue
                tv = v[:, tg].sum(axis=1)
                act = due & (tv > 0)
                if not act.any():
                    continue
                diff = v[:, tg] - w0[tg] * tv[:, None]
                sell = act[:, None] & (diff > 0.01)
                buy = act[:, None] & (diff < -0.01)
                sold = np.where(sell, np.minimum(diff, v[:, tg]), 0.0)
                c_s = _cost(charge[tg], hs[tg], sold) if fees_on else np.zeros_like(sold)
                proceeds = (sold - c_s).sum(axis=1)
                m_cost += c_s.sum(axis=1)
                trades += sell.sum(axis=1)
                traded += sold.sum(axis=1)
                vt = v[:, tg] - sold
                need = np.where(buy, -diff, 0.0).sum(axis=1)
                free = act & (need <= 0) & (proceeds > 0)
                wts = np.where(free[:, None], np.where(w0[tg] > 0, w0[tg], 0.0)[None, :], np.where(buy, -diff, 0.0))
                need2 = wts.sum(axis=1)
                amt = np.where(need2[:, None] > 0, proceeds[:, None] * wts / np.where(need2[:, None] > 0, need2[:, None], 1.0), 0.0)
                amt = np.where(act[:, None], amt, 0.0)
                c_b = np.where(free[:, None] | (not fees_on), 0.0, _cost(charge[tg], hs[tg], amt))
                amt = amt - c_b
                m_cost += c_b.sum(axis=1)
                got = amt > 0
                vt = vt + np.where(got, amt, 0.0)
                paid = got & ~free[:, None]
                trades += paid.sum(axis=1)
                traded += np.where(paid, amt, 0.0).sum(axis=1)
                v[:, tg] = np.where(act[:, None], vt, v[:, tg])
        values[:, k] = v.sum(axis=1)
        fees[:, k], costs[:, k] = m_fee, m_cost
    return Batch(starts, L, values, fees, costs, trades, traded, v0)
