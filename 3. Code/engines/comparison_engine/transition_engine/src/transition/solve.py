"""Plan search: for one (CI, PI weights, persona) find the minimum one-off cost way to reach the PI on the valuation date.

Stage 1  MILP (scipy/HiGHS): variables = sold amount per lot, bought amount per (account, product), binaries for the fixed per-trade charges, the tax
         (epigraph of tangent cuts of the EXACT tax function, re-linearised until it agrees), the tax funding.
         TAX IS PAID FROM THE INVESTABLE PORTFOLIO (user, 14 Nov: no outside cash; Config.use_outside_cash_for_tax can switch the old path on): from any account
         that can give cash: taxable accounts (the sales are already in the gains), pre-tax accounts (a distribution = ordinary income + 10% under 59.5, so it carries its
         own slope in the tax cut), Roth accounts (tax-free from 59.5; a last resort by a policy penalty; not allowed under 59.5).
         Wash-sale: a loss lot may be sold only if the product is NOT bought anywhere (one binary per product with loss lots): the user's premise "we never sell and rebuy"
         turned into a constraint, because with free placement the solver would otherwise harvest a loss and rebuy the same product in an IRA.
Stage 2  exact re-pricing: gains of the chosen sales -> exact marginal tax; buys are re-solved with sales FIXED and the tax at a FIXED POINT with the distributions
         (they change the tax, the tax changes the distributions), so the PI weights are met exactly with the exact tax (the solver is a proposer, the evaluator decides).
Weights-only PI => placement is FREE: the solver chooses which account holds which product (the main cost lever).
"""
import os
import time

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix, csr_matrix, diags

from .costs import CASH
from .model import Infeasible, SolverTimeout
from .progress import emit
from .taxmodel import Events, marginal, marginal_rates3, marginal_rates4

COM_KINDS = {"us_stock", "reit_stock", "etf", "duplicate_listing_of_IVV"}


class Plan:
    """sells[lot_index] dollars, buys[(acct_index, sym)] dollars, ann_exit[ann_index] bool"""
    def __init__(self, sells, buys, ann_exit, meta=None):
        self.sells, self.buys, self.ann_exit, self.meta = sells, buys, ann_exit, meta or {}


SELL_EPS = 1e-4          # a sale below this many dollars is numerical noise and is not part of a plan (it would be charged a trade fee the solver never paid)
PRESOLVE_ABOVE_USD = 1.0e8   # D141: portfolio value above which HiGHS presolve stays ON ($100 million is the top of the range the stress test validated; above it the models are numerically hard and presolve helps); below it presolve is OFF, because it can segfault
RESID_CAP = 4.0         # a candidate whose fixed-point tax residual (tax withheld minus tax due) exceeds this many dollars loses to any candidate within it: the evaluator tolerates 5 (generated seed 9233: a full-band plan $0.73 cheaper withheld $5.21 too much)
BAND_SAFETY = 0.02      # dollars: stage 2 and the full-band pass keep this far inside the PI band, so a plan on the band edge still passes after the post-transition record is rounded to cents (generated seed 7002: a record 0.0075 outside the band cost $53.50 to re-price)
ROTH_LAST_RESORT = 10.0     # the DEFAULT of Config.roth_last_price (solver-only policy price per dollar of Roth cash used to pay tax, never in the ledger): a strict D63 order


def policy_score(P, plan, total_cost):
    """what the solver MINIMISES: the ledger cost plus the policy price of Roth cash used to pay tax (D63: Roth last). The ledger never contains the policy price; any comparison of two plans
    by 'who is cheaper' must add it to both, or a plan that raids the Roth looks cheaper than the engine's on purpose."""
    roth = sum(v for aid, v in (plan.meta.get("funding") or {}).get("accounts", {}).items() if any(a.aid == aid and a.bucket == "tax_free" for a in P.accounts))
    return total_cost + P.cfg.roth_last_price * roth


def loss_lot(l):
    return l.taxable and l.basis_ratio > 1.0 + 1e-9


def funding_accounts(P):
    """accounts that may give cash to pay tax: taxable, pre-tax (a distribution), Roth only from 59.5 (before that the basis/earnings split is unknown: not allowed)"""
    early = P.base.age < 59.5
    return [a for a, x in enumerate(P.accounts) if x.bucket == "taxable" or x.bucket == "tax_deferred" or (x.bucket == "tax_free" and not early)]


def gains(P, sells):
    """(short-term, long-term) net realised gain of the sells. Losses are recognised in full: the wash-sale rule lives in the tax engine, and here a loss lot is never
    sold together with a purchase of the same product (constraint in the MILP, checked by the evaluator)."""
    gs = gl = 0.0
    for i, s in sells.items():
        l = P.lots[i]
        if not l.taxable or s <= 0:
            continue
        g = s * (1.0 - l.basis_ratio)
        if l.long_term:
            gl += g
        else:
            gs += g
    return gs, gl


def coll_gain(P, sells):
    """D155: the part of the long-term gain `gains` returns that sits on COLLECTIBLE lots (a subset of it; losses count, signed). Taxed at the ordinary rate capped at 28% (taxmodel.tax)."""
    gc = 0.0
    for i, s in sells.items():
        l = P.lots[i]
        if l.taxable and s > 0 and l.long_term and l.collectible:
            gc += s * (1.0 - l.basis_ratio)
    return gc


def has_collectibles(P):
    return any(l.taxable and l.long_term and l.collectible for l in P.lots)


def rates4(P, gs, gl, ordinary, nii_extra, early, gc, typed_ira=None):
    """(rs, rl, ro, rc): local tax per $ of short-term gain, NON-collectible long-term gain, ordinary income and COLLECTIBLE long-term gain. With no collectible lot this is exactly the old three
    rates (rc = rl) and costs nothing extra."""
    if has_collectibles(P):
        return marginal_rates4(P.tp, P.base, gs, gl, ordinary, nii_extra, early, coll=gc, typed_ira=typed_ira)
    rs, rl, ro = marginal_rates3(P.tp, P.base, gs, gl, ordinary, nii_extra, early, typed_ira=typed_ira)
    return rs, rl, ro, rl


def fixed_events(P, ann_exit):
    """events that do not depend on the weights: legacy annuity-exit events. The MOVES' events are already in the baseline stack (build_state), so
    the marginal tax computed here is the tax of the weights stage ON TOP of the moves (no double counting, advisor review 5)."""
    o = n = pen = 0.0
    for an, ex in zip(P.annuities, ann_exit):
        if ex:
            o += an.gain_after_charge
            n += an.gain_after_charge
            pen += an.penalty_base
    return o, n, pen


def exact_tax(P, sells, ann_exit, dist=0.0):
    """marginal tax of the weights stage: the gains of the sells + legacy annuity events + `dist`, the cash taken out of PRE-TAX accounts to pay tax (ordinary income;
    plus the 10% additional tax under 59.5)"""
    gs, gl = gains(P, sells)
    gc = coll_gain(P, sells)
    o, n, pen = fixed_events(P, ann_exit)
    early = dist if P.base.age < 59.5 else 0.0
    return marginal(P.tp, P.base, Events(st=gs, lt=gl, coll=gc, ordinary=o + dist, nii_extra=n, early_dist=pen + early, ret_kinds={"ira": dist}))


def _sell_cell_kind(P, sym):
    return P.cost.kind(sym)


def _resid_ok(out):
    return abs(out[1].meta.get("tax_residual", 0.0) or 0.0) <= RESID_CAP


def _hold_plan(P, ann_exit, allow_loss_lots=False):
    """THE HOLD SHORTCUT: when nothing has to move - no tax is due (no moves tax, no exit), no fixed account fee, every holding is a PI product - and the holdings already meet the PI within the
    tolerance the evaluator checks, doing nothing IS the minimum-cost plan (cost 0). Without it a re-solve of a plan that sits on the tolerance edge (where a cost minimiser parks) can be
    infeasible by a cent of rounding. Returns the empty Plan, or None."""
    cfg = P.cfg
    if any(ann_exit) or P.acct_fixed or P.acct_outflow or (P.moves_tax and P.moves_tax.get("total", 0.0) > 1e-9) or not P.lots:
        return None
    if not allow_loss_lots and any(loss_lot(l) for l in P.lots):
        return None                                  # a loss lot can be harvested for a profit: the SOLVER decides; hold is then only the fallback when the solver finds nothing
    have = {}
    for l in P.lots:
        if l.sym not in P.pi:
            return None
        have[l.sym] = have.get(l.sym, 0.0) + l.v
    tot = sum(have.values())
    dev = max(cfg.pi_tolerance_weight * tot, cfg.pi_tolerance_usd)
    if P.pi_accounts is None:
        if any(abs(have.get(j, 0.0) - P.pi[j] * tot) > dev + 0.05 for j in P.pi):
            return None
    else:                                                                       #: "do nothing" only if every account already has its own mix
        for ai in {l.acct for l in P.lots} | set(P.pi_accounts):
            mine = {}
            for l in P.lots:
                if l.acct == ai:
                    mine[l.sym] = mine.get(l.sym, 0.0) + l.v
            if ai not in P.pi_accounts:
                if sum(mine.values()) > dev + 0.05:
                    return None
                continue
            held = sum(mine.values())
            if any(abs(mine.get(j, 0.0) - P.pi_accounts[ai].get(j, 0.0) * held) > dev + 0.05 for j in P.pi):
                return None
    return Plan({}, {}, list(ann_exit), {"funding": {"outside_cash": 0.0, "accounts": {}}, "pretax_dist": 0.0, "pretax_taxable": 0.0, "tax_residual": 0.0, "polished": True, "candidate": "hold",
                                         "candidates_tried": 0, "candidate_scores": [("hold", 0.0)], "stage2_objective": 0.0, "charged_cells": {"buy": [], "sell": []}, "fixed_point_trace": [],
                                         "solver_stats": {"milp_calls": 0, "milp_seconds": 0.0}, "n_binaries": 0, "n_columns": 0})


def _lot_search(P, ann_exit, best, stats, t_stop):
    """D114: local search on the winning plan. The tax function bends (loss netting, the preferential stack, the NIIT threshold), so the solver's straight-line pieces can choose the wrong LOT inside a product
    it sells part of (generated seed 3000006: the same dollars of the same product from other lots saved $10.30). For every (account, product) cell whose lots are PARTLY sold, re-spread the same dollars over
    its lots in other orders (highest basis first, lowest first, long-term first, short-term first), price each variant exactly with the sells fixed (stage 2 only: milliseconds) and keep it if it is cheaper
    by more than $0.25. One pass, cells in order of the dollars sold, never past `t_stop`. `best` = (objective, plan, label); returns the same shape."""
    import time as _t
    cells = {}
    for i, v in best[1].sells.items():
        l = P.lots[i]
        cells.setdefault((l.acct, l.sym), []).append(i)
    cur_sells = dict(best[1].sells)
    cur = best
    tried = improved = 0
    order_keys = (lambda l: (-l.basis_ratio, 0), lambda l: (l.basis_ratio, 0), lambda l: (0 if l.long_term else 1, -l.basis_ratio), lambda l: (1 if l.long_term else 0, -l.basis_ratio))
    for (a, sym), sold_idx in sorted(cells.items(), key=lambda kv: -sum(cur_sells.get(i, 0.0) for i in kv[1])):
        lots = [i for i, l in enumerate(P.lots) if l.acct == a and l.sym == sym]
        total = sum(cur_sells.get(i, 0.0) for i in lots)
        if len(lots) < 2 or total <= 1e-6 or total >= sum(P.lots[i].v for i in lots) - 1e-6:             # one lot, nothing sold, or the cell is sold in full: no choice to make
            continue
        for key in order_keys:
            if _t.perf_counter() > t_stop:
                return cur, tried, improved
            trial = {i: v for i, v in cur_sells.items() if i not in lots}
            left = total
            for i in sorted(lots, key=lambda i: key(P.lots[i])):
                take = min(P.lots[i].v, left)
                if take > SELL_EPS:
                    trial[i] = take
                left -= take
                if left <= 1e-9:
                    break
            if all(abs(trial.get(i, 0.0) - cur_sells.get(i, 0.0)) < 1e-6 for i in lots):
                continue
            tried += 1
            try:
                alt = solve(P, ann_exit, fixed_sells=trial)
            except (Infeasible, SolverTimeout):
                continue
            sc = (alt.meta.get("candidate_scores") or [("fixed", None)])[0][1]
            if sc is None or not _resid_ok((sc, alt)):
                continue
            if sc < cur[0] - 0.25:
                alt.meta["candidate"] = cur[2].split("+lots")[0] + "+lots"
                cur, cur_sells, improved = (sc, alt, cur[2].split("+lots")[0] + "+lots"), dict(alt.sells), improved + 1
    return cur, tried, improved


def _descent_search(P, ann_exit, best, stats, t_stop, rounds=4):
    """D133: a DESCENT on the winning plan's sales, every step priced exactly (stage 2 with the sales fixed, milliseconds). The solver plans with a straight-line tax; the true tax bends (the
    capital-loss offset limit, Social Security taxation, bracket and NIIT edges), so its plan can sell a little more than needed, or sell the wrong mix of a product's gain and loss lots
    (from-nothing fuzz seed 1436: selling 0.5% less elsewhere and $1,000 more of a loss lot saved $345). Moves per round: (1) all sales scaled down by 0.05% to 2%; (2) one sold cell scaled down
    or up by 1% to 5%; (3) dollars moved between a cell's most-gain and most-loss taxable lots (to put the net gain on 0 or on minus the loss-offset limit, or along an even grid), each with
    the other sales scaled by 0 to 0.5%. The best move that is cheaper by more than $0.25 is kept; at most `rounds` rounds, never past `t_stop`. Returns (best, tried, improved)."""
    import time as _t
    cur, tried, improved = best, 0, 0
    limit = P.tp.const.get(("capital_loss_ordinary_offset_limit", P.base.fs), 3000.0)

    def price(trial):
        trial = {i: min(v, P.lots[i].v) for i, v in trial.items() if v > SELL_EPS}
        try:
            alt = solve(P, ann_exit, fixed_sells=trial)
        except (Infeasible, SolverTimeout):
            return None
        sc = (alt.meta.get("candidate_scores") or [("fixed", None)])[0][1]
        if sc is None or not _resid_ok((sc, alt)):
            return None
        from .evaluate import evaluate as _ev                  # a step is kept only if it passes every check a final answer must pass (band, conservation, no loss sale with a rebuy, tax funded)
        try:
            ck = _ev(P, alt)["checks"]
        except Exception:
            return None
        if not all(ck.get(k, True) for k in ("conservation_ok", "pi_reached", "outside_cash_within_tax_paid", "no_loss_sale_with_rebuy", "tax_funded_by_the_portfolio")):
            return None
        return sc, alt

    for _ in range(rounds):
        sells = dict(cur[1].sells)
        if not sells:
            break
        moves = [{i: v * (1 - e) for i, v in sells.items()} for e in (0.0005, 0.002, 0.005, 0.02)]
        cells = {}
        for i in sells:
            cells.setdefault((P.lots[i].acct, P.lots[i].sym), []).append(i)
        for c, idx in cells.items():
            for f in (0.95, 0.99, 1.01, 1.05):
                moves.append({i: (v * f if i in idx else v) for i, v in sells.items()})
            lots = [i for i, l in enumerate(P.lots) if (l.acct, l.sym) == c and l.taxable]
            gain_l = [i for i in lots if P.lots[i].basis_ratio < 1.0 - 1e-9]
            loss_l = [i for i in lots if P.lots[i].basis_ratio > 1.0 + 1e-9]
            if gain_l and loss_l:
                g = min(gain_l, key=lambda i: P.lots[i].basis_ratio)
                lo = max(loss_l, key=lambda i: P.lots[i].basis_ratio)
                sg, sl = sells.get(g, 0.0), sells.get(lo, 0.0)
                d_min, d_max = max(-sl, sg - P.lots[g].v), min(sg, P.lots[lo].v - sl)
                if d_max - d_min >= 1.0:
                    slope = P.lots[g].basis_ratio - P.lots[lo].basis_ratio
                    gs, gl = gains(P, sells)
                    ds = {round(min(max(d, d_min), d_max), 2) for d in [(t - (gs + gl)) / slope for t in (0.0, -limit)] + [d_min + k * (d_max - d_min) / 6.0 for k in range(7)]}
                    for d in ds:
                        if abs(d) < 1.0:
                            continue
                        for e in (0.0, 0.002, 0.005):
                            m = {i: (v * (1 - e) if i not in (g, lo) else v) for i, v in sells.items()}
                            m[g], m[lo] = sg - d, sl + d
                            moves.append(m)
        best_move = None
        for m in moves:
            if _t.perf_counter() > t_stop:
                break
            tried += 1
            out = price(m)
            if out is not None and out[0] < cur[0] - 0.25 and (best_move is None or out[0] < best_move[0]):
                best_move = out
        if best_move is None:
            break
        lab = cur[2].split("+descent")[0] + "+descent"
        best_move[1].meta["candidate"] = lab
        cur, improved = (best_move[0], best_move[1], lab), improved + 1
        if _t.perf_counter() > t_stop:
            break
    return cur, tried, improved


def _merge_search(P, ann_exit, best, stats, t_stop):
    """D115/D118: local search on the winning plan, the CELL version of the lot search. A fixed trade charge is paid for every (account, product) cell that is sold, and the same dollars of a product can often be
    taken from fewer accounts (generated seed 20143, PI 0: VTIAX was sold from the taxable account AND from a Roth for $6,022, one extra $26.50 charge; selling it all from the taxable account was $26.44
    cheaper). For every product sold in two or more accounts, drop one sold cell at a time and move its dollars to the same product's lots in the other accounts (highest basis first, so the least gain; loss lots
    LAST: a loss-lot sale that breaks the wash-sale rule is refused by the exact price), price the variant exactly with the sells fixed (stage 2 only) and keep the best that is cheaper by more than $0.25.
    Cells are tried SMALLEST DOLLARS FIRST across all products (a fixed charge weighs most on a small trade). Round 1 moves the dollars in full; if nothing improved, round 2 moves 97% and then 90% (the other
    lots' amounts were tuned to the old pattern, so the full amount can overshoot the product's band by a few dollars, and stage 2 can only ADD to a pinned sale: catalogue case STU-007). At most two
    passes, never past `t_stop`. `best` = (objective, plan, label); returns (best, tried, improved)."""
    import time as _t
    cur, cur_sells = best, dict(best[1].sells)
    tried = improved = 0
    for _ in range(2):
        by_cell = {}
        for i, v in cur_sells.items():
            if v > SELL_EPS:
                l = P.lots[i]
                by_cell.setdefault(l.sym, {}).setdefault(l.acct, []).append(i)
        cells = sorted(((sum(cur_sells.get(i, 0.0) for i in lots), sym, a) for sym, accts in by_cell.items() if len(accts) >= 2 and sym in P.pi for a, lots in accts.items()))
        pick = None
        for shrinks in ((1.0,), (0.97, 0.9)):
            for need0, sym, a_drop in cells:
                for shrink in shrinks:
                    if _t.perf_counter() > t_stop:
                        return (pick and (pick[0], pick[1], cur[2].split("+merge")[0] + "+merge")) or cur, tried, improved + (1 if pick else 0)
                    need = need0 * shrink
                    trial = {i: v for i, v in cur_sells.items() if not (P.lots[i].acct == a_drop and P.lots[i].sym == sym)}
                    for i in sorted((i for i, l in enumerate(P.lots) if l.sym == sym and l.acct != a_drop), key=lambda i: (loss_lot(P.lots[i]), -P.lots[i].basis_ratio)):
                        take = min(P.lots[i].v - trial.get(i, 0.0), need)
                        if take > SELL_EPS:
                            trial[i] = trial.get(i, 0.0) + take
                            need -= take
                        if need <= 1e-9:
                            break
                    if need > 1e-6:
                        continue                                         # the other accounts cannot take it
                    tried += 1
                    try:
                        alt = solve(P, ann_exit, fixed_sells=trial)
                    except (Infeasible, SolverTimeout):
                        continue
                    sc = (alt.meta.get("candidate_scores") or [("fixed", None)])[0][1]
                    if sc is None or not _resid_ok((sc, alt)):
                        continue
                    if sc < cur[0] - 0.25 and (pick is None or sc < pick[0]):
                        pick = (sc, alt)
            if pick is not None:
                break
        if pick is None:
            break
        lab = cur[2].split("+merge")[0] + "+merge"
        pick[1].meta["candidate"] = lab
        cur, cur_sells, improved = (pick[0], pick[1], lab), dict(pick[1].sells), improved + 1
    return cur, tried, improved


def _ban_search(P, ann_exit, best, stats, t_stop, k, min_ratio=0.0):
    """D119, the DEEP layer (Config.deep_search, off by default: each try is a full solve, seconds). A fixed trade charge is paid per traded (account, product) cell, and the tax tangents that steer stage 1 can hide
    a cheaper pattern (generated seed 20143: a Roth sale of $6,022 for a $26.50 charge). For the `k` sold cells whose charge is largest against their proceeds, and the same for bought cells, re-solve the WHOLE problem with
    that cell forbidden (`solve(..., ban_sell / ban_buy)`) and keep the cheaper plan, exactly priced. `best` = (objective, plan, label); returns (best, tried, improved)."""
    import time as _t
    cost, scn = P.cost, P.cfg.scenario
    sold = {}
    for i, v in best[1].sells.items():
        if v > SELL_EPS:
            l = P.lots[i]
            sold[(l.acct, l.sym)] = sold.get((l.acct, l.sym), 0.0) + v
    bought = {c: v for c, v in best[1].buys.items() if v > SELL_EPS}
    tries = []
    for c, v in sold.items():
        ch = cost.trade_charge(c[1], scn) if c[1] != CASH else 0.0
        if ch > 0 and c[1] in P.pi and ch / max(v, 1.0) >= min_ratio:
            tries.append((ch / max(v, 1.0), "sell", c))
    for c, v in bought.items():
        ch = cost.trade_charge(c[1], scn) if c[1] != CASH else 0.0
        if ch > 0 and ch / max(v, 1.0) >= min_ratio:
            tries.append((ch / max(v, 1.0), "buy", c))
    tries.sort(reverse=True)
    cur, tried, improved = best, 0, 0
    for _, kind, c in tries[:k]:
        if _t.perf_counter() > t_stop:
            break
        tried += 1
        try:
            alt = solve(P, ann_exit, ban_sell={c} if kind == "sell" else None, ban_buy={c} if kind == "buy" else None)
        except (Infeasible, SolverTimeout):
            continue
        sc = alt.meta.get("stage2_objective")
        if sc is not None and sc < cur[0] - 0.25 and _resid_ok((sc, alt)):
            lab = "deep:" + kind + ":" + P.accounts[c[0]].aid + "/" + c[1]
            alt.meta["candidate"] = lab
            cur, improved = (sc, alt, lab), improved + 1
    return cur, tried, improved


def _milp_scaled(S, c, constraints=None, integrality=None, bounds=None, options=None):
    """D149 (17 Nov 2026, the user: 'rescale the model so $1B clients price'): the same MILP in other UNITS. HiGHS's feasibility and optimality tolerances are absolute, so with dollars in the
    billions they are far too tight and the solver declared feasible models infeasible (stress test: at $1 billion 3.9% refused and 1.4% failed, at $10 billion 81% refused). With x = S x' for every
    CONTINUOUS column (the dollars; integer columns are the 0/1 switches and stay) and every row divided by S, the model has the same solutions but the numbers of a $100 million client:
        columns:  continuous bounds / S;  rows: coefficients of continuous columns unchanged, of integer columns / S, bounds / S;  objective: continuous costs unchanged, integer costs / S.
    The answer is converted back (x = S x', objective x S). S = 1 returns the plain call, so the validated range is untouched."""
    if S is None or S <= 1.0:
        return milp(c, constraints=constraints, integrality=integrality, bounds=bounds, options=options)
    c = np.asarray(c, dtype=float)
    integ = np.asarray(integrality if integrality is not None else np.zeros(len(c)))
    sc = np.where(integ == 0, S, 1.0)
    A = csr_matrix(constraints.A)
    A2 = (A @ diags(sc)) / S
    inf = np.inf
    lo, hi = np.asarray(constraints.lb, dtype=float), np.asarray(constraints.ub, dtype=float)
    lo2, hi2 = np.where(np.isfinite(lo), lo / S, lo), np.where(np.isfinite(hi), hi / S, hi)
    lbv, ubv = np.broadcast_to(np.asarray(bounds.lb, dtype=float), c.shape), np.broadcast_to(np.asarray(bounds.ub, dtype=float), c.shape)
    lb2, ub2 = np.where(np.isfinite(lbv), lbv / sc, lbv), np.where(np.isfinite(ubv), ubv / sc, ubv)
    res = milp(c * sc / S, constraints=LinearConstraint(A2, lo2, hi2), integrality=integ, bounds=Bounds(lb2, ub2), options=options)
    if res.x is not None:
        res.x = np.asarray(res.x) * sc
        if getattr(res, "fun", None) is not None:
            res.fun = float(res.fun) * S
    return res


def solve(P, ann_exit=None, max_cuts=8, fixed_sells=None, force_sell_all=False, ban_sell=None, ban_buy=None):
    """`ban_sell` / `ban_buy`: sets of (account index, product) cells that may NOT be sold / bought. A RESEARCH hook (the restriction test, `deep_search`): every polish step and the hold shortcut are off while a ban is in force,
    because they could undo it. A plan under a ban is never cheaper than the unrestricted optimum; when it is, the unrestricted solve MISSED a plan."""
    cfg, cost, scn = P.cfg, P.cost, P.cfg.scenario
    use_presolve = cfg.presolve if isinstance(cfg.presolve, bool) else (P.v_base >= PRESOLVE_ABOVE_USD)          # D141: see model.Config.presolve (automatic by portfolio size)
    scale_S = (P.v_base / cfg.rescale_above_usd) if (cfg.rescale_above_usd and P.v_base > cfg.rescale_above_usd) else 1.0          # D149: the MILP's units for portfolios above $100 million
    restricted = bool(ban_sell or ban_buy)
    timed_out = []

    stats = {"milp_calls": 0, "milp_seconds": 0.0, "stage1_calls": 0, "stage1_seconds": 0.0, "stage2_calls": 0, "stage2_seconds": 0.0, "time_limit_hits": 0, "presolve_retries": 0, "budget_limited_solves": 0, "pattern_hits": 0, "pattern_misses": 0}
    phase = ["stage1"]

    def _mp(*a, **k):                           # records a time-limit stop (scipy status 1) so a timeout is never reported as infeasible; and the seconds per stage (latency audit)
        t_ = time.perf_counter()
        left = max(0.5, cfg.time_budget - stats["milp_seconds"])                # per-call latency budget: later solves get what is left (at least 0.5 s)
        if left < (k.get("options") or {}).get("time_limit", 1e9):
            k = dict(k, options=dict(k["options"], time_limit=left))
            stats["budget_limited_solves"] += 1
        r_ = _milp_scaled(scale_S, *a, **k)
        if r_.status == 2 and (k.get("options") or {}).get("presolve", True):
            # HiGHS's presolve can declare a FEASIBLE mixed-integer model infeasible (seen with a free big-M switch, generated seed 5091: the same model solves with presolve off, and with the
            # switch fixed either way). A wrong "infeasible" would make the optimiser discard a feasible PI, so every infeasible claim is re-checked once without presolve.
            r_ = _milp_scaled(scale_S, *a, **dict(k, options=dict(k["options"], presolve=False)))
            stats["presolve_retries"] += 1
        dt_ = time.perf_counter() - t_
        stats["milp_calls"] += 1
        stats["milp_seconds"] += dt_
        stats[phase[0] + "_calls"] += 1
        stats[phase[0] + "_seconds"] += dt_
        if r_.status == 1:
            timed_out.append(1)
            stats["time_limit_hits"] += 1
        return r_
    ann_exit = list(ann_exit) if ann_exit is not None else [True] * len(P.annuities)
    if fixed_sells is None and not force_sell_all and not restricted:
        hold = _hold_plan(P, ann_exit)
        emit(cfg, "hold_shortcut", used=hold is not None)
        if hold is not None:
            return hold
    A, Ls = len(P.accounts), len(P.lots)
    J = list(P.pi)
    wj = np.array([P.pi[j] for j in J])
    # ------------------------------------------------------------ cells and variable index
    sell_cells = sorted({(l.acct, l.sym) for l in P.lots})
    buy_cells = [(a, j) for a in range(A) for j in J]
    col = {}
    n = 0

    def new(name):
        nonlocal n
        col[name] = n
        n += 1
        return n - 1

    for i in range(Ls):
        new(("s", i))
    ulots = [i for i, l in enumerate(P.lots) if l.exit_rate > 0 and l.free_pct > 0]
    for i in ulots:
        new(("u", i))
    for c in sell_cells:
        new(("y",) + c)
    com_cells = [c for c in sell_cells if scn == "against" and cost.kind(c[1]) in COM_KINDS]
    for c in com_cells:
        new(("com",) + c)
    for c in buy_cells:
        new(("b",) + c)
    zcells = [c for c in buy_cells if cost.trade_charge(c[1], scn) > 0]
    for c in zcells:
        new(("z",) + c)
    new(("tau",))
    tax_accts = funding_accounts(P)
    pre = [a for a in tax_accts if P.accounts[a].bucket == "tax_deferred"]
    roth = [a for a in tax_accts if P.accounts[a].bucket == "tax_free"]
    shares = {a: P.accounts[a].taxable_share for a in pre}                    # Form 8606: only this share of a distribution from a traditional IRA is taxable (D = TAXABLE distribution below)
    early = P.base.age < 59.5
    for a in tax_accts:
        new(("ta", a))
    fee_total = sum(f for (_rid, f) in P.acct_fixed.values())
    fee_payers = sorted(set(P.acct_fixed) | {a for a, x in enumerate(P.accounts) if x.bucket == "taxable"}) if fee_total > 0 else []
    for a in fee_payers:                          # D131: a fixed account fee (an outside-firm transfer fee) is paid by the account itself OR by any taxable account of the client
        new(("fp", a))
    new(("cout",))
    new(("u_ref",))             # 1 = a REFUND case (net losses: the tax due is negative, nothing is paid); 0 = tax is due and is paid in full. Without this switch a free refund column is free disposal of cash.
    new(("rf",))                # a tax REFUND that arrives outside the portfolio (net losses): the objective must see it (found by the generated shuffle test: two plans tied on the solver score, 6.07 apart in the ledger)
    lossJ = sorted({l.sym for l in P.lots if loss_lot(l) and l.sym in P.pi})       # products with a loss lot: sell it XOR buy the product
    for j in lossJ:
        new(("q", j))
    # ------------------------------------------------------------ bounds, integrality
    lb, ub, integ, obj = np.zeros(n), np.full(n, np.inf), np.zeros(n), np.zeros(n)
    v_cell = {c: sum(l.v for l in P.lots if (l.acct, l.sym) == c) for c in sell_cells}
    vtot = P.v_base + sum(an.v for an in P.annuities) + 1.0
    dev0_ = max(cfg.pi_tolerance_weight * vtot, cfg.pi_tolerance_usd)
    for i, l in enumerate(P.lots):
        k = col[("s", i)]
        ub[k] = l.v
        if l.sym not in P.pi or force_sell_all:
            lb[k] = l.v                      # a product the PI does not hold must be sold completely (force_sell_all: test hook, the naive route)
        h = cost.half_spread(l.sym, scn)
        obj[k] += h + (l.exit_rate if (l.exit_rate > 0 and l.free_pct == 0) else 0.0)
    for i in ulots:
        obj[col[("u", i)]] = P.lots[i].exit_rate
    for c in sell_cells:
        k = col[("y",) + c]
        ub[k], integ[k] = 1.0, 1.0 if cfg.milp else 0.0
        if not (scn == "against" and c in com_cells):
            obj[k] += cost.trade_charge(c[1], scn) if c[1] != CASH else 0.0
    for c in com_cells:
        obj[col[("com",) + c]] = 1.0
    inflow0 = [0.0] * A
    for an, ex in zip(P.annuities, ann_exit):
        if ex:
            inflow0[an.dest] += an.v - an.charge
    cap_acct = [max(0.0, sum(l.v for l in P.lots if l.acct == a) + inflow0[a] - (P.acct_outflow or {}).get(a, 0.0)) for a in range(A)]          # money that can ever be spent on purchases in an account: what its lots can sell plus the exit proceeds it receives
    for c in buy_cells:
        obj[col[("b",) + c]] += cost.half_spread(c[1], scn)
        ub[col[("b",) + c]] = min(P.pi[c[1]] * vtot * (1.0 + 1e-6) + dev0_ + 1.0, cap_acct[c[0]])       # a purchase never exceeds the product's target nor the account's cash: tight big-M bounds (the solver tightens the charge links from them)
    if P.pi_accounts is not None:
        for c in buy_cells:
            if c[0] not in P.pi_accounts:
                ub[col[("b",) + c]] = 0.0                                          #: nothing is bought in an account the record gives no mix for
    for c in ban_buy or ():
        if ("b",) + tuple(c) in col:
            ub[col[("b",) + tuple(c)]] = 0.0
    for i, l in enumerate(P.lots):
        if ban_sell and (l.acct, l.sym) in ban_sell and lb[col[("s", i)]] <= 0.0:
            ub[col[("s", i)]] = 0.0
    for c in zcells:
        k = col[("z",) + c]
        ub[k], integ[k] = 1.0, 1.0 if cfg.milp else 0.0
        obj[k] += cost.trade_charge(c[1], scn)
    kt = col[("tau",)]
    lb[kt], ub[kt], obj[kt] = -1e9, 1e9, 1.0
    for a in tax_accts:
        k = col[("ta", a)]
        lb[k], ub[k] = 0.0, 1e9      # tax is only PAID from an account (never a negative payment: that would inject outside cash into the portfolio); a refund stays outside the portfolio
        if a in roth:
            obj[k] = cfg.roth_last_price
    for a in fee_payers:
        k = col[("fp", a)]
        ub[k] = fee_total
        obj[k] = 0.0 if a in P.acct_fixed else 1e-4          # a tie goes to the account that owes the fee (the ledger cost is the same either way)
    for j in lossJ:
        k = col[("q", j)]
        ub[k], integ[k] = 1.0, 1.0          # always integer, also in FAST mode: relaxing it let the stage-1 plan sell a loss lot AND buy the product (stage 2 then rejects it)
    k_u = col[("u_ref",)]
    ub[k_u], integ[k_u] = 1.0, 1.0                  # always integer, also in FAST mode (one binary)
    kc = col[("cout",)]
    ub[kc] = max(0.0, P.cash_avail) if cfg.use_outside_cash_for_tax else 0.0
    obj[kc] = -1e-4        # policy: outside cash pays tax first. The coefficient must sit well above the solver's 1e-7 tolerance or it is a numerical tie (found 14 Nov)
    # ------------------------------------------------------------ constraints
    rows, cols, vals, rlo, rhi = [], [], [], [], []
    r = 0

    def add(entries, lo, hi):
        nonlocal r
        for k, v in entries:
            rows.append(r), cols.append(k), vals.append(v)
        rlo.append(lo), rhi.append(hi)
        r += 1

    K = {}
    for l in P.lots:
        K[(l.acct, l.sym)] = K.get((l.acct, l.sym), 0.0) + l.v
    inflow = [0.0] * A
    for an, ex in zip(P.annuities, ann_exit):
        if ex:
            inflow[an.dest] += an.v - an.charge
    fees = {}                                                              # the fixed account fees are paid through the fp columns (D131); only a premium outflow stays tied to its account
    for a_, o_ in (P.acct_outflow or {}).items():                         # D113: a fixed, NON-cost outflow of cash (the premium of a purchased annuity): the account must raise it by selling
        fees[a_] = fees.get(a_, 0.0) + o_
    # fixed-charge links
    for c in sell_cells:
        ent = [(col[("s", i)], 1.0) for i, l in enumerate(P.lots) if (l.acct, l.sym) == c] + [(col[("y",) + c], -v_cell[c])]
        add(ent, -np.inf, 0.0)
    dev0 = max(cfg.pi_tolerance_weight * vtot, cfg.pi_tolerance_usd)
    bigM = {j: P.pi[j] * vtot * (1.0 + 1e-6) + dev0 + 1.0 for j in J}      # a product can never be bought for more than its target: a tight big-M (the loose one made 25+ products very slow)
    for c in zcells:
        add([(col[("b",) + c], 1.0), (col[("z",) + c], -bigM[c[1]])], -np.inf, 0.0)
        add([(col[("b",) + c], 1.0), (col[("z",) + c], -cfg.min_trade)], 0.0, np.inf)          # z = 1 only for a real purchase (>= the dust size): no phantom $0 trade that burns spare cash
    for c in sell_cells:
        if cost.trade_charge(c[1], scn) > 0 or c in com_cells:
            add([(col[("s", i)], 1.0) for i, l in enumerate(P.lots) if (l.acct, l.sym) == c] + [(col[("y",) + c], -min(cfg.min_trade, v_cell[c]))], 0.0, np.inf)       # same for a sale
    for c in com_cells:
        add([(col[("com",) + c], 1.0), (col[("y",) + c], -cost.rule("X01", "base"))], 0.0, np.inf)
        mx = (cost.rule("X02", "against") or 1.5) / 100.0
        add([(col[("com",) + c], 1.0)] + [(col[("s", i)], -mx) for i, l in enumerate(P.lots) if (l.acct, l.sym) == c], 0.0, np.inf)
    # wash-sale premise: a loss lot of j is sold only if j is bought nowhere (q_j = 1 means "loss lots of j may be sold, j is not bought")
    for j in lossJ:
        ll = [i for i, l in enumerate(P.lots) if l.sym == j and loss_lot(l)]
        add([(col[("s", i)], 1.0) for i in ll] + [(col[("q", j)], -sum(P.lots[i].v for i in ll))], -np.inf, 0.0)
        add([(col[("b", a, j)], 1.0) for a in range(A)] + [(col[("q", j)], bigM[j])], -np.inf, bigM[j])
    # free-withdrawal excess:  u >= s - phi*v
    for i in ulots:
        l = P.lots[i]
        add([(col[("u", i)], 1.0), (col[("s", i)], -1.0)], -l.free_pct * l.v, np.inf)
    # account cash balance (equality): buys + buy costs + sell costs + tax share + fees = sale proceeds + inflows
    for a in range(A):
        ent = {}
        for j in J:
            ent[col[("b", a, j)]] = ent.get(col[("b", a, j)], 0.0) + 1.0 + cost.half_spread(j, scn)
            if ("z", a, j) in col:
                ent[col[("z", a, j)]] = cost.trade_charge(j, scn)
        for i, l in enumerate(P.lots):
            if l.acct != a:
                continue
            h = cost.half_spread(l.sym, scn)
            ex = l.exit_rate if (l.exit_rate > 0 and l.free_pct == 0) else 0.0
            ent[col[("s", i)]] = ent.get(col[("s", i)], 0.0) - (1.0 - h - ex)
            if ("u", i) in col:
                ent[col[("u", i)]] = ent.get(col[("u", i)], 0.0) + l.exit_rate
        for c in sell_cells:
            if c[0] != a:
                continue
            if c in com_cells:
                ent[col[("com",) + c]] = 1.0
            elif c[1] != CASH:
                ent[col[("y",) + c]] = ent.get(col[("y",) + c], 0.0) + cost.trade_charge(c[1], scn)
        if ("ta", a) in col:
            ent[col[("ta", a)]] = 1.0
        if ("fp", a) in col:
            ent[col[("fp", a)]] = 1.0
        rhs = inflow[a] - fees.get(a, 0.0)
        add(list(ent.items()), rhs, rhs)
    if fee_payers:
        add([(col[("fp", a)], 1.0) for a in fee_payers], fee_total, fee_total)
    # product weights: sum_a x_{a,j} = w_j * T
    def x_expr(j):
        e = {}
        const = 0.0
        for a in range(A):
            const += K.get((a, j), 0.0)
            for i, l in enumerate(P.lots):
                if l.acct == a and l.sym == j:
                    e[col[("s", i)]] = e.get(col[("s", i)], 0.0) - 1.0
            e[col[("b", a, j)]] = e.get(col[("b", a, j)], 0.0) + 1.0
        return e, const
    xs = {j: x_expr(j) for j in J}
    v_in = P.v_base + sum(an.v for an, ex in zip(P.annuities, ann_exit) if ex) - P.outflow_total
    dev = max(cfg.pi_tolerance_weight * v_in, cfg.pi_tolerance_usd)      # PI-reached tolerance per product, dollars (Q4 default, configurable)
    wrows = []                               # (row, nominal lo, nominal hi) of the PI-weight rows: stage 1 plans inside a NARROWER band (a margin), stage 2 uses the full tolerance
    margin = min(5.0, 0.05 * dev)            # room for the few dollars by which the exact tax moves the cash against stage 1's tangent: without it stage 1 parks products on the band edge and stage 2 cannot adjust
    def x_cell(a, j):                       #: what account a holds of product j after the plan
        e = {}
        for i, l in enumerate(P.lots):
            if l.acct == a and l.sym == j:
                e[col[("s", i)]] = e.get(col[("s", i)], 0.0) - 1.0
        e[col[("b", a, j)]] = e.get(col[("b", a, j)], 0.0) + 1.0
        return e, K.get((a, j), 0.0)

    if P.pi_accounts is None:
        target_groups = [(xs, P.pi)]                                # household: one set of rows over the products
    else:
        target_groups = [({j: x_cell(a, j) for j in J}, P.pi_accounts[a]) for a in sorted(P.pi_accounts)]          # one set of rows PER ACCOUNT, against that account's own value
    for grp_x, grp_mix, j in ((g, m, j) for g, m in target_groups for j in J):          # (these names must not be used elsewhere in solve: `shares` is the Form 8606 share of the pre-tax accounts)
        ent = dict(grp_x[j][0])
        const = grp_x[j][1]
        wcur = grp_mix.get(j, 0.0)           # x_j - w_j * (sum over ALL PI products of x_j') = 0
        for j2 in J:
            e2, c2 = grp_x[j2]
            for k, v in e2.items():
                ent[k] = ent.get(k, 0.0) - wcur * v
            const -= wcur * c2
        # (x_j const + vars) - w_j (sum const + vars) within +-dev   ->  vars in [-const-dev, -const+dev]
        bs = min(BAND_SAFETY, 0.01 * dev)                  # never more than 1% of the tolerance: a tiny tolerance must not empty the band
        wrows.append((r, -const - dev + bs, -const + dev - bs))
        add(list(ent.items()), -const - dev + margin, -const + dev - margin)
    # tax payment: sum tau_a + cout = tau
    M = max(P.moves_tax.get("total", 0.0), 0.0) if P.moves_tax else 0.0      # tax of the MOVES: a fixed cash due the weights stage must fund (D56)
    ent = [(col[("ta", a)], 1.0) for a in tax_accts] + [(kc, 1.0), (kt, -1.0), (col[("rf",)], -1.0)]       # cash paid = max(M + tau, 0); anything below zero is a refund received outside
    add(ent, M, M)
    BIGP = max(1.0, 0.8 * vtot + M)                                         # cash paid can never exceed the tax on the whole portfolio at a ~50% rate plus the moves' tax
    loss_cap = sum(l.v * (l.basis_ratio - 1.0) for l in P.lots if loss_lot(l))
    BIGR = 0.6 * (loss_cap + 3000.0 + P.base.__dict__.get("capital_loss_carryover", 0.0)) + 1.0      # a refund exists only through harvested losses (deduction of at most $3,000 a year plus offsets against gains): bounded by the losses on hand, which keeps the big-M small (a loose one made HiGHS declare feasible problems infeasible: generated seed 5091)
    add([(col[("ta", a)], 1.0) for a in tax_accts] + [(kc, 1.0), (k_u, BIGP)], -np.inf, BIGP)     # refund case => nothing is paid
    add([(col[("rf",)], 1.0), (k_u, -BIGR)], -np.inf, 0.0)                                         # a refund only in a refund case
    # tax cuts (tangents of the exact tax function), added iteratively
    gST = np.zeros(Ls)
    gLT = np.zeros(Ls)
    isC = np.zeros(Ls)                      # D155: 1 for a long-term lot of a COLLECTIBLE: its gain is priced at the collectible slope rc, not the plain long-term slope rl
    for i, l in enumerate(P.lots):
        if l.taxable:
            (gLT if l.long_term else gST)[i] = 1.0 - l.basis_ratio
            if l.long_term and l.collectible:
                isC[i] = 1.0
    base_rows = r
    A_base = (list(rows), list(cols), list(vals), list(rlo), list(rhi))

    def cut(point):
        """tangent of the exact tax at (short-term gain, long-term gain, pre-tax distribution); the distribution slope is the ordinary-income slope (+10% under 59.5)"""
        o, nn, pen = fixed_events(P, ann_exit)
        gs, gl, D = point[:3]
        gc = point[3] if len(point) > 3 else 0.0           # D155: the collectible part of gl
        ea = (D if early else 0.0)
        f0 = marginal(P.tp, P.base, Events(st=gs, lt=gl, coll=gc, ordinary=o + D, nii_extra=nn, early_dist=pen + ea, ret_kinds={"ira": D}))["total"]
        rs, rl, ro, rc = rates4(P, gs, gl, o + D, nn, pen + ea, gc, typed_ira=D)
        dsl = ro + (P.tp.early_rate if early else 0.0)
        ent = [(kt, 1.0)] + [(col[("s", i)], -(rs * gST[i] + (rc if isC[i] else rl) * gLT[i])) for i in range(Ls) if gST[i] or gLT[i]] + [(col[("ta", a)], -dsl * shares[a]) for a in pre]
        return ent, f0 - rs * gs - rl * (gl - gc) - rc * gc - dsl * D

    def slope_at(gs, gl, D):
        o, nn, pen = fixed_events(P, ann_exit)
        ea = (D if early else 0.0)
        _, _, ro = marginal_rates3(P.tp, P.base, gs, gl, o + D, nn, pen + ea, typed_ira=D)
        return ro + (P.tp.early_rate if early else 0.0)

    # ------------------------------------------------------------ stage 2: sells ~fixed, tax at a fixed point (also JUDGES every candidate)
    def finish(sells_in, d_hint=0.0, flex=False, zpat=None, free_ok=True, close=None):
        """stage 2 for one candidate. With `zpat` (stage 1's trade-charge pattern) the pattern is FIXED first: a pure LP; if that is infeasible the pattern is freed (the old MILP)."""
        if zpat is not None and cfg.stage2_reuse_pattern and not flex:
            out_ = finish_impl(sells_in, d_hint, flex, zpat, close=close)
            if out_ is not None:
                stats["pattern_hits"] += 1
                return out_
            stats["pattern_misses"] += 1
            if not free_ok:                                                         # a full-band proposer plan is an EXTRA candidate: its free-pattern MILP is capped at 2 s per solve
                return finish_impl(sells_in, d_hint, flex, None, tl=2.0, close=close)
        return finish_impl(sells_in, d_hint, flex, None, close=close)

    def finish_impl(sells_in, d_hint=0.0, flex=False, zpat=None, tl=None, close=None):
        """returns (score = objective with the EXACT tax, Plan) or None when the sales cannot reach the PI.
        The sells of stage 1 are the starting point; each used cell may sell a little MORE on its lots (stage 1's tax is a tangent, so the exact tax can be a few cents
        above it and the extra cash has to come from somewhere): the extra sells are priced at the local tax slope and the tax is iterated to a fixed point."""
        sells = dict(sells_in)
        lb2, ub2, integ2 = lb.copy(), ub.copy(), integ.copy()
        for i in range(Ls):
            v = sells.get(i, 0.0)
            if 0 < v < cfg.min_trade and P.lots[i].sym in P.pi:
                v = 0.0                                              # dust sale removed
            sells[i] = v
        roth_off = []
        closed_names = []
        if close:                                                  # FUNDING VARIANT: "roth" = the Roth may not pay the tax, "pre" = no IRA distribution may pay it
            for a in (roth if close == "roth" else pre):
                ub2[col[("ta", a)]] = 0.0
            roth_off.append(1)
            closed_names.append("roth" if close == "roth" else "ira")
        fund_free = bool(pre or roth) or flex                      # a distribution needs cash raised INSIDE the pre-tax (or Roth) account: its sells carry no tax, so stage 2 may re-choose them. FLEX (fallback): every cell may change, taxable ones too (priced at the local tax slope)
        for c in sell_cells:
            k = col[("y",) + c]
            used = any(sells[i] > 0 for i, l in enumerate(P.lots) if (l.acct, l.sym) == c)
            if fund_free and (flex or not P.accounts[c[0]].taxable):
                lb2[k], ub2[k], integ2[k] = (1.0 if used else 0.0), 1.0, 1.0
            else:
                lb2[k] = ub2[k] = 1.0 if used else 0.0
                integ2[k] = 0.0
        for i, l in enumerate(P.lots):
            k = col[("s", i)]
            used = ub2[col[("y", l.acct, l.sym)]] > 0.5
            lb2[k] = sells[i]
            if fund_free and (flex or not P.accounts[l.acct].taxable) and l.sym in P.pi:
                ub2[k] = l.v
                if flex:
                    lb2[k] = 0.0                                            # in the fallback a lot may also sell LESS than stage 1 chose
            else:
                ub2[k] = min(l.v, sells[i] + max(cfg.min_trade, 0.01 * l.v)) if (used and l.sym in P.pi) else sells[i]
        for c in zcells:                                          # stage 2 is small: the buy trade charges are ALWAYS exact (binaries), even in fast mode
            integ2[col[("z",) + c]] = 1.0
            if zpat is not None:                                  #...unless stage 1's pattern is reused: then they are fixed and stage 2 is an LP
                lb2[col[("z",) + c]] = ub2[col[("z",) + c]] = 1.0 if zpat[c] else 0.0
                integ2[col[("z",) + c]] = 0.0
        cap2 = [inflow0[a] + sum(ub2[col[("s", i)]] for i, l in enumerate(P.lots) if l.acct == a) for a in range(A)]       # with the sales (almost) fixed, an account's cash is (almost) known
        for c in buy_cells:
            ub2[col[("b",) + c]] = min(ub2[col[("b",) + c]], cap2[c[0]])
        sold_loss = {P.lots[i].sym for i in range(Ls) if sells[i] > 0 and loss_lot(P.lots[i]) and P.lots[i].sym in P.pi}
        for j in lossJ:                                           # a loss lot sold => the product is not bought anywhere
            k = col[("q", j)]
            lb2[k] = ub2[k] = 1.0 if j in sold_loss else 0.0
            integ2[k] = 0.0
            if j in sold_loss:
                for a in range(A):
                    ub2[col[("b", a, j)]] = 0.0
        R, C, V, lo_, hi_ = (list(x_) for x_ in A_base)
        for r_, lo_n, hi_n in wrows:                              # stage 2 judges against the FULL PI tolerance
            lo_[r_], hi_[r_] = lo_n, hi_n
        Amat = coo_matrix((V, (R, C)), shape=(len(lo_), n)).tocsr()
        lot_cols = [col[("s", i)] for i in range(Ls)]

        def tx_of(sl, D):
            return exact_tax(P, sl, ann_exit, D)["total"]                  # may be negative: a refund that arrives outside the portfolio (the `rf` column makes the cash balance work)

        def run(tau, sl, D):
            lb2[kt] = ub2[kt] = tau
            gs, gl = gains(P, sl)
            gc = coll_gain(P, sl)
            o, nn, pen = fixed_events(P, ann_exit)
            ea = D if early else 0.0
            rs, rl, ro, rc = rates4(P, gs, gl, o + D, nn, pen + ea, gc, typed_ira=D)
            dsl = ro + (P.tp.early_rate if early else 0.0)
            obj2 = obj.copy()
            lotslope = np.zeros(Ls)
            for i in range(Ls):
                if gST[i] or gLT[i]:
                    lotslope[i] = rs * gST[i] + (rc if isC[i] else rl) * gLT[i]            # extra sells and distributions are priced at the local tax slope (tau itself is fixed)
                    obj2[lot_cols[i]] += lotslope[i]
            for a in pre:
                obj2[col[("ta", a)]] += dsl * shares[a]
            res = _mp(obj2, constraints=LinearConstraint(Amat, np.array(lo_), np.array(hi_)), integrality=integ2, bounds=Bounds(lb2, ub2),
                       options={"time_limit": min(cfg.time_limit, tl) if tl else cfg.time_limit, "mip_rel_gap": cfg.stage2_gap, "presolve": use_presolve})
            return res, lotslope, dsl

        def rescue(iterates):
            """D147 (17 Nov 2026, the user: 'repair it'): the tax is not convex (the loss offset stops at $3,000 a year, a conversion moves the bracket), so the plan the stage-2 LP picks can JUMP as the assumed
            tax changes, and the secant iteration then never settles: 0.014% of the stress-test clients came back `check_failed` with $2,000 to $300,000 withheld too much. Here the solver's CHOICES are frozen
            (the trade-charge pattern, the sell switches, the refund switch and the tax slopes of the best iterate), which makes the plan a pure LP whose only parameter is the assumed tax; the gap
            F(tau) = exact tax of the plan - tau is then searched for a root by bisection. Where the plan itself jumps (two optima at the same tau) both are optimal there, so their convex combination is
            optimal too and the gap moves continuously along it: a second bisection on the weight finds the root. Returns an iterate tuple, or None when no root exists (the tax cannot be funded)."""
            from types import SimpleNamespace
            ref = min(iterates, key=lambda o: abs(o[5] - o[2]))
            x0, lotslope0, dsl0 = ref[1], ref[6], ref[7]
            saved = (lb2.copy(), ub2.copy(), integ2.copy())
            try:
                for c in zcells:
                    on = x0[col[("z",) + c]] > 0.5
                    lb2[col[("z",) + c]] = ub2[col[("z",) + c]] = 1.0 if on else 0.0
                    if not on:
                        lb2[col[("b",) + c]] = ub2[col[("b",) + c]] = 0.0
                for c in sell_cells:
                    lb2[col[("y",) + c]] = ub2[col[("y",) + c]] = 1.0 if x0[col[("y",) + c]] > 0.5 else 0.0
                lb2[k_u] = ub2[k_u] = 1.0 if x0[k_u] > 0.5 else 0.0
                integ2[:] = 0.0
                obj2 = obj.copy()
                for i in range(Ls):
                    if lotslope0[i]:
                        obj2[lot_cols[i]] += lotslope0[i]
                for a in pre:
                    obj2[col[("ta", a)]] += dsl0 * shares[a]
                cons = LinearConstraint(Amat, np.array(lo_), np.array(hi_))

                def lp(tau):
                    lb2[kt] = ub2[kt] = tau
                    r_ = _mp(obj2, constraints=cons, integrality=integ2, bounds=Bounds(lb2, ub2), options={"time_limit": min(cfg.time_limit, 2.0), "mip_rel_gap": cfg.stage2_gap, "presolve": use_presolve})
                    return r_.x

                def gap(x, tau):
                    sl_ = {i: float(x[lot_cols[i]]) for i in range(Ls)}
                    D_ = float(sum(shares[a] * x[col[("ta", a)]] for a in pre))
                    return tx_of(sl_, D_) - tau, sl_, D_

                def built(x, tau, f, sl_, D_):
                    stats["rescues"] = stats.get("rescues", 0) + 1
                    return (SimpleNamespace(x=x, fun=float(obj2 @ x), message="tax fixed point found by bisection (D147)", status=0), x, tau, D_, sl_, tau + f, lotslope0, dsl0)

                taus = [o[2] for o in iterates] + [o[5] for o in iterates]
                lo_t, hi_t = min(taus), max(taus)
                pad = 0.05 * max(1.0, hi_t - lo_t) + 1.0
                pts = []
                for k_ in range(13):
                    t = lo_t - pad + (hi_t - lo_t + 2 * pad) * k_ / 12.0
                    x = lp(t)
                    if x is None:
                        continue
                    f, sl_, D_ = gap(x, t)
                    if abs(f) <= 0.004:
                        return built(x, t, f, sl_, D_)
                    pts.append((t, f, x))
                pair = next(((pts[i], pts[i + 1]) for i in range(len(pts) - 1) if pts[i][1] * pts[i + 1][1] < 0), None)
                if pair is None:
                    return None                                          # the gap never changes sign over the fundable range: the tax cannot be funded exactly
                (ta, fa, xa), (tb, fb, xb) = pair
                for _ in range(60):
                    tm = 0.5 * (ta + tb)
                    xm = lp(tm)
                    if xm is None:
                        break
                    fm, sl_, D_ = gap(xm, tm)
                    if abs(fm) <= 0.004:
                        return built(xm, tm, fm, sl_, D_)
                    if fa * fm < 0:
                        tb, fb, xb = tm, fm, xm
                    else:
                        ta, fa, xa = tm, fm, xm
                    if tb - ta <= 1e-7 * max(1.0, abs(ta)):
                        break
                lo_m, hi_m = 0.0, 1.0                                    # weight of xa: g(1) = fa, g(0) = fb
                for _ in range(60):
                    mu = 0.5 * (lo_m + hi_m)
                    x = mu * xa + (1.0 - mu) * xb
                    tau_m = mu * ta + (1.0 - mu) * tb
                    f, sl_, D_ = gap(x, tau_m)
                    if abs(f) <= 0.004:
                        return built(x, tau_m, f, sl_, D_)
                    if f * fa > 0:
                        hi_m = mu
                    else:
                        lo_m = mu
                return None
            finally:
                lb2[:], ub2[:], integ2[:] = saved

        def fixed_point():
            D = d_hint
            cur = dict(sells)
            tau = tx_of(cur, D)
            prev = None
            out = None
            trace = []
            iterates = []
            for it in range(14):
                res, lotslope, dsl = run(tau, cur, D)
                if res.x is None:
                    stats["fp_lp_failed"] = "iteration %d at assumed tax %.2f: %s" % (it, tau, str(getattr(res, "message", ""))[:80])      # D154 diagnostic: why the iteration stopped
                    if out is None:
                        return None, [], trace
                    break
                x = res.x
                sl_new = {i: float(x[lot_cols[i]]) for i in range(Ls)}
                Dn = float(sum(shares[a] * x[col[("ta", a)]] for a in pre))
                txn = tx_of(sl_new, Dn)
                out = (res, x, tau, Dn, sl_new, txn, lotslope, dsl)
                trace.append((round(tau, 4), round(txn, 4)))
                iterates.append(out)
                if abs(txn - tau) <= 0.004:
                    break
                F = txn - tau                                         # fixed point tau = T(sells(tau), D(tau)): plain step, then secant
                if prev is None or abs(F - prev[1]) < 1e-12:
                    nxt = txn
                else:
                    nxt = tau - F * (tau - prev[0]) / (F - prev[1])
                prev = (tau, F)
                tau, cur, D = nxt, sl_new, Dn
            if len(iterates) > 1 and abs(out[5] - out[2]) > 0.004:             # no exact fixed point (the plan jumps with the tax): the iterate with the smallest gap, a small OVER-funding preferred
                out = min(iterates, key=lambda o: (0 if o[2] - o[5] >= -0.004 else 1, abs(o[5] - o[2])))
                if abs(out[5] - out[2]) > 1.0 and cfg.rescue_fixed_point:        # D147: not even close: freeze the choices and find the root of the gap
                    try:
                        r_ = rescue(iterates)
                    except Exception as e_:                                      # a rescue is an improvement only: it may never lose the plan the iteration found
                        r_ = None
                        stats["rescue_error"] = "%s: %s" % (type(e_).__name__, str(e_)[:100])
                    if r_ is not None:
                        out = r_
                        iterates.append(r_)
                        trace.append(("rescue", round(r_[2], 4)))
            return out, iterates, trace

        out, iterates, trace = fixed_point()
        if out is None:
            return None
        if abs(out[5] - out[2]) > 0.05 and pre and roth:
            # NO fixed point: with an IRA and a Roth both able to pay, the plan flips between "pay from the IRA (the distribution is taxed, the tax rises)" and "pay from the Roth (no tax)" because the
            # Roth-last price sits between the two marginal rates (generated seed 9029, a $625k conversion with no taxable money). Fallback: try each CLOSED in turn (no Roth / no IRA), each converges,
            # and keep the cheaper. Feasible and conserved, but a MIXED IRA + Roth funding could be cheaper still: not proven minimal in this corner (limitation).
            def score_of(o):
                r_, x_, tau_, Dn_, sl_, txn_, ls_, dsl_ = o
                return float(r_.fun) - dsl_ * Dn_ - float(sum(ls_[i] * sl_[i] for i in range(Ls))) - tau_ + txn_
            trials = []
            for closed, tag in ((roth, "roth_closed"), (pre, "ira_closed")):
                saved = [(col[("ta", a)], ub2[col[("ta", a)]]) for a in closed]
                for k_, _ in saved:
                    ub2[k_] = 0.0
                o2, i2, t2 = fixed_point()
                for k_, u_ in saved:
                    ub2[k_] = u_
                if o2 is not None and abs(o2[5] - o2[2]) <= 0.05:
                    trials.append((score_of(o2), tag, o2, i2, t2, closed))
            if trials:
                sc_, tag_, o2, i2, t2, closed = min(trials, key=lambda t: t[0])
                out, iterates, trace = o2, i2, t2 + [(tag_, 0.0)]
                for a in closed:
                    ub2[col[("ta", a)]] = 0.0                       # stays closed for the polish too
                roth_off.append(1)
                closed_names.append("roth" if tag_ == "roth_closed" else "ira")
        res, x, tau, Dn, sl_new, txn, lotslope, dsl = out
        # POLISH: the binaries are decided, so re-solve the continuous part as a pure LP with every charge switch and every sale FIXED. The MILP's big-M tolerance leaves sub-dollar noise (a
        # "buy" of $0.03 with its charge off); here an off cell is exactly 0 and the PI band is met exactly (found on generated seeds 5038, 7000, 7008).
        polished = False
        polish_error = None
        try:
            zon0 = {c: x[col[("z",) + c]] > 0.5 for c in zcells}
            yon0 = {c: x[col[("y",) + c]] > 0.5 for c in sell_cells}
            for c in zcells:
                lb2[col[("z",) + c]] = ub2[col[("z",) + c]] = 1.0 if zon0[c] else 0.0
                if not zon0[c]:
                    lb2[col[("b",) + c]] = ub2[col[("b",) + c]] = 0.0
            for c in sell_cells:
                lb2[col[("y",) + c]] = ub2[col[("y",) + c]] = 1.0 if yon0[c] else 0.0
            lb2[k_u] = ub2[k_u] = 1.0 if x[k_u] > 0.5 else 0.0
            for i, l in enumerate(P.lots):
                lb2[lot_cols[i]] = ub2[lot_cols[i]] = (float(x[lot_cols[i]]) if yon0[(l.acct, l.sym)] else 0.0)
            integ2[:] = 0.0
            res2, lotslope2, dsl2 = run(tau, sl_new, Dn)
            if res2.x is not None:
                x2 = res2.x
                sl2 = {i: (float(x2[lot_cols[i]])) for i in range(Ls)}
                Dn2 = float(sum(shares[a] * x2[col[("ta", a)]] for a in pre))
                txn2 = tx_of(sl2, Dn2)
                if abs(txn2 - tau) <= max(abs(txn - tau), 0.02) + 1e-9:                  # accept the polish if the tax stays funded to within two cents (it re-balances the funding slightly)
                    res, x, Dn, sl_new, txn, lotslope, dsl, polished = res2, x2, Dn2, sl2, txn2, lotslope2, dsl2, True
        except Exception as e_:                              # the polish is an improvement only: never let it lose a plan, but never hide why it failed either
            polished, polish_error = False, "%s: %s" % (type(e_).__name__, str(e_)[:120])
        zon = {c: x[col[("z",) + c]] > 0.5 for c in zcells}
        yon = {c: x[col[("y",) + c]] > 0.5 for c in sell_cells}
        buys = {c: float(x[col[("b",) + c]]) for c in buy_cells if (c in zon and zon[c] and x[col[("b",) + c]] >= cfg.min_trade * 0.5) or (c not in zon and x[col[("b",) + c]] > 1e-7)}          # a purchase counts only if its charge binary is ON (below that it is big-M tolerance noise: found on generated seeds 5038 and 7000)
        funding = {"outside_cash": float(x[kc]), "accounts": {P.accounts[a].aid: float(x[col[("ta", a)]]) for a in tax_accts if x[col[("ta", a)]] > 1e-9}}
        fee_paid = {P.accounts[a].aid: round(float(x[col[("fp", a)]]), 6) for a in fee_payers if x[col[("fp", a)]] > 1e-6}
        score = float(res.fun) - dsl * Dn - float(sum(lotslope[i] * sl_new[i] for i in range(Ls))) - tau + txn
        charged = {"buy": [(P.accounts[c[0]].aid, c[1], round(float(x[col[("b",) + c]]), 6)) for c in zcells if x[col[("z",) + c]] > 0.5],
                   "sell": [(P.accounts[c[0]].aid, c[1]) for c in sell_cells if x[col[("y",) + c]] > 0.5]}            # the fixed trade charges the solver PAID (audit: the ledger must show the same)
        def mk_plan(buys_, funding_, tau_):
            return Plan({i: v for i, v in sl_new.items() if v > SELL_EPS and yon[(P.lots[i].acct, P.lots[i].sym)]}, buys_, ann_exit, {"funding": funding_, "pretax_dist": float(sum(x[col[("ta", a)]] for a in pre)), "pretax_taxable": Dn, "milp_status": res.message, "tax_residual": float(txn - tau_), "charged_cells": charged, "fixed_point_trace": trace, "polished": polished, "funding_source_closed": closed_names[0] if closed_names else None, "polish_error": polish_error, "fee_paid_from": fee_paid})
        resid_ = float(txn - tau)                                   # > 0: the plan's exact tax is MORE than the cash it set aside (under-funded); < 0: it set aside too much
        if cfg.rescue_fixed_point and 0.004 < abs(resid_) <= max(25.0, 2e-5 * P.v_base) and funding["accounts"]:
            # D147: a plan whose tax is off by a few dollars (the iteration stopped inside the +-$4 the candidate filter accepts, and the evaluator tolerates almost nothing on the UNDER-funded side) is
            # balanced EXACTLY: one purchase of the account that pays the tax shrinks (or grows) by the difference and the tax drawn from that account changes by the same amount. The cheapest plan sits ON
            # the edge of the PI band, so each of the account's three largest purchases is tried and the first whose plan still passes the evaluator's band, conservation and funding checks is kept.
            from .evaluate import evaluate as _ev
            topped = False
            for aid_ in sorted(funding["accounts"], key=lambda k: -funding["accounts"][k]):
                ai_ = next((i for i, x_ in enumerate(P.accounts) if x_.aid == aid_), None)
                for c_ in (sorted((c for c in buys if c[0] == ai_), key=lambda c: -buys[c]) if ai_ is not None else [])[:3]:
                    b2 = dict(buys)
                    f2 = {"outside_cash": funding["outside_cash"], "accounts": dict(funding["accounts"])}
                    if resid_ > 0 and b2[c_] - resid_ >= cfg.min_trade:
                        b2[c_] -= resid_
                    elif resid_ < 0 and f2["accounts"][aid_] + resid_ >= 0.0:
                        b2[c_] -= resid_
                    else:
                        continue
                    f2["accounts"][aid_] += resid_
                    try:
                        ck_ = _ev(P, mk_plan(b2, f2, txn))["checks"]
                    except Exception:
                        continue
                    if ck_.get("pi_reached") and ck_.get("conservation_ok") and ck_.get("tax_funded_by_the_portfolio") and ck_.get("no_negative_holdings", True):
                        buys, funding, tau, topped = b2, f2, txn, True
                        score = float(res.fun) - dsl * Dn - float(sum(lotslope[i] * sl_new[i] for i in range(Ls))) - tau + txn
                        stats["topups"] = stats.get("topups", 0) + 1
                        break
                if topped:
                    break
        plan_out = mk_plan(buys, funding, tau)
        if not polished:
            # An UNPOLISHED plan is the raw MILP point: the MILP's feasibility tolerance is relative, so on a large plan it can sit dollars outside the PI band and look CHEAPER because of it (seed 2116 of the
            # fresh miss hunt: a $1,400.71 plan that missed the band by $53 beat the true $1,403.86 plan, and the engine then reported check_failed). Such a plan is kept only if the evaluator, which is
            # what certifies a result, finds the band met; otherwise this candidate does not exist.
            from .evaluate import evaluate as _evaluate
            try:
                if not _evaluate(P, plan_out)["checks"].get("pi_reached", True):
                    return None
            except Exception:
                return None
        return score, plan_out

    cands = []                                   # stage-1 candidates: (label, sells, distribution hint)
    if fixed_sells is not None:                  # test/oracle hook: sales given, only stage 2 runs
        cands.append(("fixed", {i: float(fixed_sells.get(i, 0.0)) for i in range(Ls)}, 0.0, None))
    else:
        def stage1(tag, nominal, start=None, blind=False):
            """one run of the cut loop; `nominal` = the PI band at its FULL width (the plain run uses a narrower one, see `margin`). `start` = a (short-term gain, long-term gain, distribution) point to linearise the
            tax at FIRST (the relinearisation round, D119) instead of the three fixed points. Returns the candidates it produced."""
            got = []
            if blind:                                                         # D119: a TAX-BLIND proposal: the tax is only bounded below by zero, so the MILP minimises the trade charges, spreads and fees (the fixed-charge structure) alone
                cuts = [([(kt, 1.0)], 0.0)]
            elif start is not None:
                cuts = [cut(start)]
            else:
                cuts = [cut((0.0, 0.0, 0.0)), cut((0.0, max(1.0, 0.1 * P.v_base), 0.0))]
                if pre:
                    cuts.append(cut((0.0, 0.0, max(1.0, 0.05 * P.v_base))))
                gcm = sum(l.v * (1.0 - l.basis_ratio) for l in P.lots if l.taxable and l.long_term and l.collectible and l.basis_ratio < 1.0)
                if gcm > 0:                                                    # D155: a tangent inside the 28% regime, so the first proposal already prices a collectible sale correctly
                    cuts.append(cut((0.0, 0.5 * gcm + max(1.0, 0.1 * P.v_base), 0.0, 0.5 * gcm)))      # plus a plain long-term gain, so the point is not on the kink where the plain part is zero
            seen = set()
            for it in range(max_cuts):
                R, C, V, lo_, hi_ = (list(x) for x in A_base)
                if nominal:
                    for r_, lo_n, hi_n in wrows:
                        lo_[r_], hi_[r_] = lo_n, hi_n
                r0 = len(lo_)
                for q, (ent, rhs) in enumerate(cuts):
                    for k, v in ent:
                        R.append(r0 + q), C.append(k), V.append(v)
                    lo_.append(rhs), hi_.append(np.inf)
                Amat = coo_matrix((V, (R, C)), shape=(len(lo_), n)).tocsr()
                res = _mp(obj, constraints=LinearConstraint(Amat, np.array(lo_), np.array(hi_)), integrality=integ, bounds=Bounds(lb, ub),
                           options={"time_limit": cfg.time_limit, "mip_rel_gap": cfg.stage1_gap, "presolve": use_presolve})
                stats.setdefault("stage1_objectives", []).append((tag, it, None if res.x is None else round(float(res.fun), 4)))        # what the MILP believed each proposal costs (a diagnostic: compare with the exact stage-2 price)
                if res.x is None:
                    if got or nominal:
                        break
                    if timed_out:
                        raise SolverTimeout("time limit (%.0f s) reached before any plan was found: not proven infeasible" % cfg.time_limit)
                    raise Infeasible("no feasible plan (%s)" % res.message)
                x = res.x
                sells = {i: float(x[col[("s", i)]]) for i in range(Ls)}
                D = float(sum(shares[a] * x[col[("ta", a)]] for a in pre))
                gs, gl = gains(P, sells)
                gc = coll_gain(P, sells)
                got.append(("%s%d" % (tag, it), sells, D, {c: bool(x[col[("z",) + c]] > 0.5) for c in zcells}))
                if blind:
                    break
                o, nn, pen = fixed_events(P, ann_exit)
                true_tax = marginal(P.tp, P.base, Events(st=gs, lt=gl, coll=gc, ordinary=o + D, nii_extra=nn, early_dist=pen + (D if early else 0.0), ret_kinds={"ira": D}))["total"]
                key = (round(gs, 0), round(gl, 0), round(D, 0), round(gc, 0))
                if abs(true_tax - float(x[kt])) <= 0.5 + 1e-4 * abs(true_tax) or key in seen:
                    break
                seen.add(key)
                cuts = [cut((gs, gl, D, gc))]        # successive linearisation at the current point (the tax function is not convex: old tangents are dropped)
            return got
        emit(cfg, "stage1.start", mode="exact" if cfg.milp else "fast", n_products=len(P.pi))
        cands += stage1("milp", False)
        emit(cfg, "stage1.narrow", n_candidates=len(cands), milp_seconds=round(stats["milp_seconds"], 3))
        full_band = []
        if cfg.full_band_pass and margin > 0 and stats["milp_seconds"] < cfg.time_budget / 3.0:      # a second proposer run at the FULL PI band: the margin run is fast and robust, this one can be a little cheaper; stage 2 picks the cheaper plan
            full_band = [(lab + "f",) + tuple(rest) for (lab, *rest) in stage1("milp", True)]
            cands += full_band
            emit(cfg, "stage1.full_band", n_candidates=len(full_band), milp_seconds=round(stats["milp_seconds"], 3))
        if cfg.blind_pass and cfg.milp and not (P.acct_outflow or P.moves_tax and P.moves_tax.get("total", 0.0) > 1e-9 and False) and stats["milp_seconds"] < 0.5 * cfg.time_budget:
            blind = [(lab + "b",) + tuple(rest) for (lab, *rest) in stage1("tb", True, blind=True)]            # D119: the structure the tax tangents can hide (seed 20143: a $26 trade charge); stage 2 prices it exactly like every other proposal
            cands += blind
            emit(cfg, "stage1.blind", n_candidates=len(blind), milp_seconds=round(stats["milp_seconds"], 3))
        # extreme candidates keep the engine no worse than the two naive routes
        cands.append(("min_sales", {i: (l.v if l.sym not in P.pi else 0.0) for i, l in enumerate(P.lots)}, 0.0, None))
    best = None
    scores = []
    phase[0] = "stage2"
    loose = None                                         # best candidate whose tax residual is above RESID_CAP (used only when nothing else survives)
    emit(cfg, "stage2.start", n_candidates=len(cands))
    for label, sl, dh, zp in cands:
        out = finish(sl, dh, zpat=zp, free_ok=not label.endswith("f"))
        scores.append((label, None if out is None else round(out[0], 4)))
        emit(cfg, "stage2.candidate", label=label, objective=None if out is None else round(out[0], 2))
        if out is not None and (best is None or out[0] < best[0] - 1e-9) and _resid_ok(out):
            best = (out[0], out[1], label)
        elif out is not None and (loose is None or out[0] < loose[0] - 1e-9):
            loose = (out[0], out[1], label)
        if (pre or roth) and zp is not None and out is not None and any(P.accounts[a].aid in out[1].meta["funding"]["accounts"] for a in pre + roth):
            for cl in [c_ for c_, accts in (("roth", roth), ("pre", pre)) if accts]:         # the funding source is a DISCRETE choice (IRA distribution or Roth cash, priced differently): price the closures too
                o2 = finish(sl, dh, zpat=zp, free_ok=not label.endswith("f"), close=cl)
                scores.append((label + "|" + cl + "_closed", None if o2 is None else round(o2[0], 4)))
                if o2 is not None and (best is None or o2[0] < best[0] - 1e-9) and _resid_ok(o2):
                    best = (o2[0], o2[1], label + "|" + cl + "_closed")
                elif o2 is not None and (loose is None or o2[0] < loose[0] - 1e-9):
                    loose = (o2[0], o2[1], label + "|" + cl + "_closed")
    if best is None and loose is not None:               # only candidates whose tax residual is above the cap exist: take the cheapest of them (the checks will say so)
        best = loose
    if best is not None and fixed_sells is None and not force_sell_all and cfg.milp and cfg.relinearize and not restricted:
        # D119: RELINEARISE AT THE INCUMBENT. The first proposals linearise the tax at three fixed points; the tax bends (loss netting, the preferential stack, the NIIT), so the MILP can believe a plan costs
        # -$1,583 (a refund from harvesting losses) while the exact tax says $298, and then choose by that belief (generated seed 20143: a $26 trade charge missed). Linearising AT the best exact plan makes the
        # MILP's own prices accurate around it; stage 2 re-prices what it proposes exactly; a cheaper plan becomes the incumbent. At most `relinearize_rounds` rounds, inside a share of the time budget.
        t_rl = time.perf_counter()
        n_rl = n_better = 0
        for rr in range(cfg.relinearize_rounds):
            if time.perf_counter() - t_rl > 0.35 * cfg.time_budget or stats["milp_seconds"] > 0.8 * cfg.time_budget:
                break
            gs, gl = gains(P, best[1].sells)
            gcp = coll_gain(P, best[1].sells)
            Dp = float(best[1].meta.get("pretax_taxable", best[1].meta.get("pretax_dist", 0.0)) or 0.0)
            got = stage1("rl%d" % rr, True, start=(gs, gl, Dp, gcp))
            n_rl += 1
            improved = False
            for label, sl, dh, zp in got:
                out = finish(sl, dh, zpat=zp, free_ok=False)
                scores.append((label + "r", None if out is None else round(out[0], 4)))
                if out is not None and _resid_ok(out) and out[0] < best[0] - 0.25:
                    best, improved = (out[0], out[1], label + "r"), True
                    n_better += 1
            if not improved:
                break
        if n_rl:
            stats["relinearize_rounds"], stats["relinearize_improved"] = n_rl, n_better
            emit(cfg, "relinearize", rounds=n_rl, improved=n_better, seconds=round(time.perf_counter() - t_rl, 3))
    if best is None and fixed_sells is None:
        emit(cfg, "fallback", name="free every cell, hold, sell all")
    if best is None and fixed_sells is None:             # FALLBACK 1: no candidate survived exact re-pricing (stage 1 sits on the PI band edges and the exact tax moves the cash by a few dollars): stage 2 with every cell free
        for label, sl, dh, zp in cands:
            out = finish(sl, dh, flex=True)
            scores.append((label + "+flex", None if out is None else round(out[0], 4)))
            if out is not None and (best is None or out[0] < best[0] - 1e-9):
                best = (out[0], out[1], label + "+flex")
    if best is None and fixed_sells is None and not force_sell_all and not restricted:
        hold = _hold_plan(P, ann_exit, allow_loss_lots=True)        # FALLBACK 2: the holdings already meet the PI and nothing is due: holding is feasible even if no trade reaches the band without a forbidden loss sale and rebuy
        if hold is not None:
            return hold
    if best is None and fixed_sells is None:             # the naive "sell everything" route is a last resort only: it is the hardest stage-2 problem (every product rebuilt)
        sl = {i: l.v for i, l in enumerate(P.lots)}
        out = finish(sl, 0.0)
        scores.append(("sell_all", None if out is None else round(out[0], 4)))
        if out is not None:
            best = (out[0], out[1], "sell_all")
    if best is None and not cfg.milp and fixed_sells is None:        # FAST mode found nothing: retry once in exact mode before giving up
        import dataclasses
        return solve(dataclasses.replace(P, cfg=dataclasses.replace(cfg, milp=True)), ann_exit, max_cuts, fixed_sells, force_sell_all)
    if best is None and timed_out:
        raise SolverTimeout("time limit (%.0f s) reached before a candidate plan reached the PI: not proven infeasible" % cfg.time_limit)
    if best is None:
        raise Infeasible("no candidate plan reaches the PI within the tolerance (the tax may exceed what the investable accounts can give, or the PI cannot be reached without selling and rebuying a loss product)")
    if fixed_sells is None and not force_sell_all and (cfg.deep_search or cfg.auto_ban) and cfg.milp and not restricted and best[1].sells:
        import time as _tm
        t_ds = _tm.perf_counter()
        # the DEEP layer and the AUTOMATIC one (default) both forbid, one at a time, the `deep_cells` (4) traded cells whose fixed charge is largest against their proceeds, sales and purchases alike, and keep any exactly cheaper plan; the automatic one has a shorter time cap. (Until 15 Nov the automatic layer skipped cells whose charge was under 0.25% of the proceeds; the second miss hunt found two $8 savings behind that filter, a $9 charge on a $46k purchase, so the filter was removed.)
        nb, n_try, n_imp = _ban_search(P, ann_exit, best, stats, t_ds + (cfg.deep_time if cfg.deep_search else max(2.0, 0.4 * cfg.time_budget)), cfg.deep_cells, 0.0)
        if n_try:
            emit(cfg, "deep_search", tried=n_try, improved=n_imp, gain=round(best[0] - nb[0], 2), seconds=round(_tm.perf_counter() - t_ds, 3))
            stats["deep_search_tried"], stats["deep_search_improved"] = n_try, n_imp
        if n_imp:
            scores.append(("deep_search", round(nb[0], 4)))
        best = nb
    if fixed_sells is None and not force_sell_all and cfg.merge_search and cfg.milp and not restricted and best[1].sells:       # polish steps belong to the exact mode: FAST is the screening pass of cost_many
        import time as _tm
        t_ms = _tm.perf_counter()
        nb, n_try, n_imp = _merge_search(P, ann_exit, best, stats, t_ms + max(3.0, 0.5 * cfg.time_budget))
        if n_try:
            emit(cfg, "merge_search", tried=n_try, improved=n_imp, gain=round(best[0] - nb[0], 2), seconds=round(_tm.perf_counter() - t_ms, 3))
            stats["merge_search_tried"], stats["merge_search_improved"] = n_try, n_imp
        if n_imp:
            scores.append(("merge_search", round(nb[0], 4)))
        best = nb
    if fixed_sells is None and not force_sell_all and cfg.lot_search and cfg.milp and not restricted and best[1].sells:
        import time as _tm
        t_ls = _tm.perf_counter()
        nb, n_try, n_imp = _lot_search(P, ann_exit, best, stats, t_ls + max(2.0, 0.35 * cfg.time_budget))
        if n_try:
            emit(cfg, "lot_search", tried=n_try, improved=n_imp, gain=round(best[0] - nb[0], 2), seconds=round(_tm.perf_counter() - t_ls, 3))
            stats["lot_search_tried"], stats["lot_search_improved"] = n_try, n_imp
        best = nb
        scores.append(("lot_search", round(best[0], 4)))
    if fixed_sells is None and not force_sell_all and cfg.descent_search and cfg.milp and not restricted and best[1].sells:
        import time as _tm
        t_dc = _tm.perf_counter()
        nb, n_try, n_imp = _descent_search(P, ann_exit, best, stats, t_dc + max(2.0, 0.4 * cfg.time_budget))
        if n_try:
            emit(cfg, "descent_search", tried=n_try, improved=n_imp, gain=round(best[0] - nb[0], 2), seconds=round(_tm.perf_counter() - t_dc, 3))
            stats["descent_search_tried"], stats["descent_search_improved"] = n_try, n_imp
        if n_imp:
            scores.append(("descent_search", round(nb[0], 4)))
        best = nb
    if fixed_sells is None and not force_sell_all and not restricted and best[0] >= -1e-9:
        hold = _hold_plan(P, ann_exit, allow_loss_lots=True)        # HOLD COMPETES: when doing nothing already meets the PI (the evaluator's tolerance) and nothing is due, it costs 0 and no plan that scores >= 0 can beat it. The solver's band is a little
        if hold is not None:                                        # NARROWER (BAND_SAFETY) than that tolerance, so without this a record that its own plan produced could look a cent outside the band and be "fixed" by a $53 trade (seed 7002)
            hold.meta["candidate_scores"] = scores + [("hold", 0.0)]
            return hold
    emit(cfg, "pick", label=best[2], objective=round(best[0], 2), n_scored=len(scores))
    plan = best[1]
    plan.meta.update({"solver_stats": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in stats.items()}, "n_binaries": int(integ.sum()), "n_columns": int(n), "candidate": best[2], "candidates_tried": len(cands), "candidate_scores": scores, "stage2_objective": best[0]})
    return plan
