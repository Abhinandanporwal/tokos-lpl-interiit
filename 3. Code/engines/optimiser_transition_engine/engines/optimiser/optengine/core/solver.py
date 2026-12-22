"""Core LP shared by every strategy (spec section 7, step 6): optimise mode and tracking mode, Rockafellar-Uryasev CVaR, the
risk-direction cone, the exact-tax re-pricing loop through the TaxModel, the MILP / relax-and-round layer, book settlement and
the common evaluation. Ported from v4.3 `lpl_step4/m3_optimizer.py` by copying (owner O1); the maths and the constraint order
are unchanged so the grid reproduces v4.3.

No hidden state (PROMPT rule 2): v4.3 read `cfg["_costs"]`, `cfg["_weekly_rule"]`, `cfg["_L"]`, cached the weekly matrix in
cfg and kept a module-global timer `_T`. Here one `Core` per client holds those services explicitly (costs, tax, weekly
data, loss limit) plus its own timers and weekly-matrix cache; the config is the read-only v4.3-shaped view of optengine's
config (`config.to_v43_view`).
"""
from __future__ import annotations

import dataclasses

import time as _time
from dataclasses import dataclass

import cvxpy as cp
import numpy as np
import pandas as pd

from ..config import get, to_v43_view
from ..lib.costs import fee_rate_of_positions
from ..lib.risk_rule import annuity_weekly_maps

OK = ("optimal", "optimal_inaccurate")
PROVEN = ("infeasible", "unbounded")     # certificates from an exact solver: no fallback to a looser one (S6)
CASH = "CASH_SWEEP"
DEPOSITS_ARE_CASH = True    # owner Q1 (phase 4): a D9 deposit DEP_<id> moves like cash (no spread, ticket, m cap)
LEGACY_TAX_PAY = False      # TEST ONLY (tools/_parity.py): v4.3's LP leaks (one-sided tax payment, free non-buyable b; T1)


def is_cash(t: str) -> bool:
    """The core's one test for 'cash' (no spread, no SAM ticket, outside the turnover cap)."""
    return t == CASH or (DEPOSITS_ARE_CASH and str(t).startswith("DEP_"))
WHOLE_CONTRACT_TYPES = {"fixed_annuity", "variable_annuity", "income_annuity", "cd"}


@dataclass
class Problem:
    lots: pd.DataFrame
    pairs: list                 # [(instrument, bucket)] that can be bought
    held: pd.DataFrame          # instrument x bucket dollars held today
    total_value: float
    w0_pre: float
    fee_ci: dict = None         # C07: advisory fee the client already pays, by (instrument, bucket)
    fee_new: float = 0.0        # A01: advisory fee on dollars moved into the program


class Core:
    """The solver services for one client Context. Build once per client (cheap) and reuse for every solve."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.cfg = to_v43_view(ctx.config)
        self.account_types = (ctx.config.get("core") or {}).get("account_types") or {}   # owner G1
        self.intake, self.screen, self.mi = ctx.profile.intake, ctx.universe.screen, _with_cash_sweep(ctx.market.mi, ctx.universe.screen)
        self.tax, self.costs = ctx.models.tax, ctx.models.costs
        self.rates = self.tax.marginal_rates()
        hh = self.intake.household
        self.L, self.direction = hh["L"], hh.get("risk_direction")
        crediting = get(ctx.config, "intake.annuity.crediting_rate_base")
        _const, _drag = annuity_weekly_maps(self.intake.annuities, ctx.market.proxies, crediting)       #: a variable annuity has its funds' history less its contract charges
        self.weekly_rule = (None if ctx.market.weekly is None else (ctx.market.weekly, ctx.market.proxies, _const, _drag))
        self.timers = {"lp_solve": 0.0, "milp_solve": 0.0, "tax_pricing": 0.0, "evaluate": 0.0}
        self._wk_cache: dict = {}
        self.prob = self._setup()

    # ------------------------------------------------------------------ problem
    def _setup(self) -> Problem:
        intake, mi = self.intake, self.mi
        lots = intake.lots.copy()
        inst = self.screen.instruments.set_index("instrument")
        pairs = [(t, a) for t in mi.instruments if t in inst.index
                 for a in inst.loc[t, "eligible_accounts"] if inst.loc[t, "buy_allowed"]]
        if not LEGACY_TAX_PAY:
            # owner G1 (found on R5135): a pot is buyable only if one of its accounts can hold funds (a household whose
            # taxable pot is bank deposits only cannot buy funds there; placement could never place them)
            from .placement import holds_funds
            ok = {b for b, ty in zip(lots.account_bucket, lots.account_type) if holds_funds(self.account_types, ty)[0]}
            if self.cfg.get("v4", {}).get("annuity_surrender") and (lots.account_bucket == "nq_annuity").any():
                ok.add("taxable")       # A1 audit: surrender cash lands in taxable; with no such pot the LP destroyed it (placement opens one)
            pairs = [(t, a) for t, a in pairs if a in ok]
        buckets = sorted(set(lots.account_bucket) | {a for _, a in pairs})
        held = pd.DataFrame(0.0, index=mi.instruments, columns=buckets)
        for _, l in lots.iterrows():
            held.loc[l.instrument, l.account_bucket] += l.value
        w0_pre = sum(mi.kappa[a] * held[a].sum() for a in buckets)
        return Problem(lots=lots, pairs=pairs, held=held, total_value=float(lots.value.sum()), w0_pre=w0_pre,
                       fee_ci=self.costs.fee_ci(lots, intake.accounts), fee_new=self.costs.advisory_fee_new())

    def cash_key(self, pot: str):
        """ X5b: settlement cash lands in (CASH_SWEEP, pot); the universe always has it when it has any cash-sleeve
        instrument to price it (`_with_cash_sweep`); None = nowhere (flagged short)."""
        return (CASH, pot) if CASH in self.mi.instruments else None

    def ci_positions(self) -> pd.Series:
        return self.prob.held.stack().rename_axis(["instrument", "bucket"])[lambda x: x > 0]

    def _scenario_matrix(self, R):
        """Columns follow the position vector order: one per (instrument, bucket) with any possible holding."""
        mi, prob = self.mi, self.prob
        cols = [(t, a) for t in mi.instruments for a in prob.held.columns
                if prob.held.loc[t, a] > 0 or (t, a) in prob.pairs]
        idx = {t: k for k, t in enumerate(mi.instruments)}
        fee = prob.fee_ci or {}
        G = np.column_stack([mi.kappa[a] * (1 + R[:, idx[t]] - mi.er[t] - fee.get((t, a), 0.0)
                                            - (mi.drag[t] if a == "taxable" else 0.0)) for t, a in cols])
        return cols, G

    def track_groups(self, cols, by: str) -> dict:
        """Column -> tracking group: the instrument itself, or its sleeve (CASH_SWEEP -> 'cash')."""
        if by == "instrument":
            return {c: c[0] for c in cols}
        sl = self.screen.instruments.set_index("instrument")["sleeve"].to_dict()
        sl.setdefault("CASH_SWEEP", "cash")
        return {c: sl.get(c[0], "other") for c in cols}

    # ------------------------------------------------------------------ weekly risk-direction data (v4 S2)
    def _weekly_matrix(self, cols, held_vec):
        """weeks x cols weekly total returns, mapped as the risk rule maps them (own series, SYNTHETIC proxies, annuity
        crediting / 52). Window = the weeks where every instrument the CI holds has a series; a column with gaps there takes
        its own mean in the missing weeks (neutral for dispersion). None if no data."""
        wr = self.weekly_rule
        if not wr or wr[0] is None or wr[0].empty:
            return None
        key = tuple(cols)
        if key in self._wk_cache:
            return self._wk_cache[key]
        wk, prox, const, drag = wr
        cols_s = {}
        for c in cols:
            inst = c[0]
            if inst in const:
                cols_s[c] = pd.Series(float(const[inst]) / 52, index=wk.index)
            else:
                legs = prox.get(inst, {inst: 1.0})
                cols_s[c] = (sum(wk[t] * f for t, f in legs.items()) - float(drag.get(inst, 0.0)) / 52 if all(t in wk.columns for t in legs)
                             else pd.Series(np.nan, index=wk.index))
        df = pd.DataFrame(cols_s)
        held_cols = [c for c, h in zip(cols, held_vec) if h > 0]
        df = df[df[held_cols].notna().all(axis=1)] if held_cols else df.dropna(how="all")
        if len(df) < 104:
            self._wk_cache[key] = None
            return None
        m = df.to_numpy(dtype=float)
        m = np.where(np.isnan(m), np.nanmean(m, axis=0, keepdims=True), m)
        m = np.nan_to_num(m, nan=0.0)
        self._wk_cache[key] = m
        return m

    def record_implied_sales(self, sol: dict) -> None:
        """A settlement that had to take money from a HELD position (no buy left to trim) sold part of it: record that as a
        sale of the holding's lots (pro rata to what is left unsold), so the trade list and the book agree. In the taxable
        pot the realised gain is not re-priced: flagged in the settlement log (cents on a few dollars)."""
        lots = self.prob.lots
        for a, log in (sol.get("settlement") or {}).items():
            for (t, b), x in (log.pop("implied_sales", None) or {}).items():
                m = (lots.instrument == t) & (lots.account_bucket == b)
                left = (lots.value - lots.lot_id.map(lambda l: sol["sells"].get(l, 0.0)))[m & ~self._pinned_lots()].clip(lower=0.0)
                if left.sum() <= 0:
                    continue
                for lid, share in zip(lots.lot_id[left.index], left / left.sum()):
                    sol["sells"][lid] = sol["sells"].get(lid, 0.0) + x * share
                log.setdefault("implied_sales_recorded", {})[f"{t}|{b}"] = round(x, 2)
                if b == "taxable":
                    log["note"] = "a held taxable position was trimmed: its realised gain is not in the exact tax"

    def out_room(self, floor: dict | None = None):
        """owner F1 (phase 4): a callable (k, pos) -> dollars that may be TAKEN from position k without breaking a floor the LP
        enforces: the A4 floor group (`floor`) and the liquidity-reserve sleeves in the accessible pots; inf otherwise.
        Shared floors are re-measured on the current book at every call."""
        hh = self.intake.household
        inst = self.screen.instruments.set_index("instrument")
        need = self.reserve_floor()
        ok_b = {"taxable"} | ({"tax_deferred", "tax_free"} if hh.get("retirement_accounts_accessible") else set())
        reserve = lambda k: need > 0 and k[1] in ok_b and k[0] in inst.index and bool(inst.loc[k[0], "is_reserve"])
        pinned = self._pinned_value()
        fl = None
        if floor:
            grp = self.track_groups(list(self.prob.held.stack().index) + list(self.prob.pairs), floor.get("group_by", "sleeve"))
            fl = (set(floor["groups"]), float(floor["dollars"]), grp)

        def room(k, pos) -> float:
            r = np.inf
            if k in pinned:                      # A1 audit: settlement may never trim a locked / unsellable / whole-contract lot
                r = max(float(pos.get(k, 0.0)) - pinned[k], 0.0)
            if fl is not None and fl[2].get(k, self.track_groups([k], "sleeve")[k]) in fl[0]:
                have = sum(v for kk, v in pos.items() if fl[2].get(kk, self.track_groups([kk], "sleeve")[kk]) in fl[0])
                r = min(r, max(have - fl[1], 0.0))
            if reserve(k):
                r = min(r, max(sum(v for kk, v in pos.items() if reserve(kk)) - need, 0.0))
            return r
        return room

    def reserve_have(self, pos) -> float:
        """Dollars of liquidity-reserve sleeves in the accessible pots of a position vector."""
        hh = self.intake.household
        inst = self.screen.instruments.set_index("instrument")
        ok_b = {"taxable"} | ({"tax_deferred", "tax_free"} if hh.get("retirement_accounts_accessible") else set())
        return float(sum(v for k, v in pos.items() if k[1] in ok_b and k[0] in inst.index and bool(inst.loc[k[0], "is_reserve"])))

    def reserve_floor(self) -> float:
        """Owner Q-B (16 Nov): the reserve is HARD for new money. Only when the CI itself is below the need (and
        `reserve_soft_floor` is on) the floor is the CI's own level: the book may not go lower, the shortfall is flagged."""
        need = float(self.intake.household.get("near_liquidity_need", 0.0) or 0.0)
        if need <= 0:
            return 0.0
        return min(need, self.reserve_have(self.ci_positions())) if self.cfg.get("v4", {}).get("reserve_soft_floor") else need

    def _pinned_lots(self) -> np.ndarray:
        """Lots the LP never partly sells outside the MILP: locked (when enforced), unsellable, whole-contract / annuity."""
        lots = self.prob.lots
        pin = np.zeros(len(lots), bool)
        if self.cfg.get("v4", {}).get("enforce_locked") and "locked" in lots:
            pin |= lots.locked.fillna(False).astype(bool).values
        if "sellable" in lots:
            pin |= ~lots.sellable.astype(bool).values
        pin |= lots.product_type.astype(str).isin(WHOLE_CONTRACT_TYPES).values | lots.is_annuity.astype(bool).values
        return pin

    def _pinned_value(self) -> dict:
        lots, pin = self.prob.lots, self._pinned_lots()
        return lots.value[pin].groupby([lots.instrument[pin], lots.account_bucket[pin]]).sum().to_dict()

    def cap_room(self, k, pos: pd.Series, buys: dict) -> float:
        """Dollars that may still be ADDED to position k = (instrument, pot) as a buy without breaking a cap the LP enforces
        (owner C1): the per-fund buy cap, the single-stock and all-stocks caps, the all-crypto cap (shared caps counted over
        every pot). The cash sweep has no cap."""
        t = k[0]
        if is_cash(t):
            return np.inf
        cfg, tot = self.cfg, self.prob.total_value
        inst = self.screen.instruments.set_index("instrument")
        room = cfg["max_single_fund_buy"] * tot - sum(v for kk, v in buys.items() if kk[0] == t)
        held = pos.groupby(level=0).sum()
        flag = lambda col: [x for x in held.index if x in inst.index and bool(inst.loc[x, col])]
        if t in inst.index and bool(inst.loc[t, "is_stock"]):
            room = min(room, cfg["max_single_stock"] * tot - float(held.get(t, 0.0)),
                       cfg["max_stocks_total"] * tot - float(held[flag("is_stock")].sum()))
        if t in inst.index and bool(inst.loc[t, "is_crypto"]):
            room = min(room, cfg["max_crypto"] * tot - float(held[flag("is_crypto")].sum()))
        return max(float(room), 0.0)

    # ------------------------------------------------------------------ costs outside the LP
    def flow_pot(self, bucket: str) -> str:
        """The pot whose cash a sale in `bucket` lands in (D4: a surrendered non-qualified annuity pays into taxable)."""
        return "taxable" if bucket == "nq_annuity" and self.cfg.get("v4", {}).get("annuity_surrender") else bucket

    def ticket_charges_by_pot(self, sells, buys: dict) -> dict:
        """COSTS_V2 SAM trade charges: one per holding sold and one per position bought (cash sweep and 401(k) plan free),
        by the pot that pays them (owner P4: each pot pays its own fixed charges; v4.3 paid all of them from taxable).
        shortcut: fixed per-trade dollars sit outside the convex program (added after the solve); the MILP carries them."""
        lots, costs = self.prob.lots, self.costs
        sold, out = {}, {}
        for (t, a, at), x in zip(zip(lots.instrument, lots.account_bucket, lots.account_type.astype(str)), sells):
            if x > 1.0 and not is_cash(t) and not at.startswith("plan_"):
                sold[(t, a)] = 1
        for t, a in sold:
            out[self.flow_pot(a)] = out.get(self.flow_pot(a), 0.0) + costs.ticket(t)
        for k, v in buys.items():
            if v > 1.0 and not is_cash(k[0]):
                out[k[1]] = out.get(k[1], 0.0) + costs.ticket(k[0])
        return out

    def ticket_charges(self, sells, buys: dict) -> float:
        return float(sum(self.ticket_charges_by_pot(sells, buys).values()))

    def closure_fees(self, sells: dict) -> tuple[float, list]:
        """C03 / C04: $125 once per in-scope CI account the candidate sells out completely. Returns (dollars, account ids)."""
        lots = self.prob.lots
        sold = lots.lot_id.map(lambda l: sells.get(l, 0.0))
        locked = lots.locked.fillna(False).astype(bool)
        # an account with any locked lot left is never closed (A1 audit: its other lots sold out is not a closure)
        closed = [a for a, g in lots.groupby("account_id")
                  if not locked[g.index].any() and (sold[g.index] >= g.value - 1.0).all() and g.value.sum() > 1.0]
        return self.costs.closure_fee() * len(closed), closed

    def closure_fees_by_pot(self, closed: list) -> dict:
        b = self.prob.lots.drop_duplicates("account_id").set_index("account_id").account_bucket
        out = {}
        for a in closed:
            out[self.flow_pot(b[a])] = out.get(self.flow_pot(b[a]), 0.0) + self.costs.closure_fee()
        return out

    # ------------------------------------------------------------------ one solve
    def solve_one(self, gamma, m, tau_eff=None, R=None, mode="direct", target=None, lam=None, milp=False, floor=None,
                  extra=None, _cash_branch=None, reserve=None, tax_cap=None) -> dict:
        """One solve (v4.3 solve_one). tau_eff overrides the (st, lt) rates after an exact re-pricing.
        mode="track": min L1 distance to target weights + lam x (tax + costs); milp=True: binary actions (relax-and-round when
        configured); floor: holdings in the floor groups >= dollars (A4); extra: callable(vars) -> extra constraints."""
        cfg, mi, prob, intake = self.cfg, self.mi, self.prob, self.intake
        v4 = cfg.get("v4", {})
        R = mi.scen if R is None else R
        cols, G = self._scenario_matrix(R)
        lots = prob.lots
        hh = intake.household
        n_l, n_c = len(lots), len(cols)
        s = cp.Variable(n_l, nonneg=True)
        b = cp.Variable(n_c, nonneg=True)
        t = cp.Variable(nonneg=True)
        buyable = np.array([1.0 if c in prob.pairs else 0.0 for c in cols])
        held_vec = np.array([prob.held.loc[ti, a] for ti, a in cols])
        A_sell = np.zeros((n_c, n_l))
        for j, (_, l) in enumerate(lots.iterrows()):
            A_sell[cols.index((l.instrument, l.account_bucket)), j] = 1.0
        v = held_vec - A_sell @ s + cp.multiply(buyable, b)

        # COSTS_V2: each product's half spread (+ crypto exchange fee) on every leg; mutual funds at NAV; the cash sweep and
        # 401(k) plan exchanges cost nothing. Fixed ticket charges are added after the solve.
        costs = self.costs
        is_cash_l = lots.instrument.map(is_cash).values.astype(bool)
        in_plan = lots.account_type.astype(str).str.startswith("plan_").values
        exit_fee = np.array([costs.exit_fee(l) for _, l in lots.iterrows()])
        sell_cost_rate = np.array([0.0 if (c or p) else costs.per_dollar(ti)
                                   for ti, c, p in zip(lots.instrument, is_cash_l, in_plan)]) + exit_fee
        buy_cost_rate = np.array([0.0 if is_cash(ti) else costs.per_dollar(ti) for ti, a in cols])
        cost = sell_cost_rate @ s + buy_cost_rate @ b

        # tax upper bound from the TaxModel's per-lot linear coefficients
        lin = self.tax.linearise(lots)
        gf, st_mask, k_ann = lin.gain.values, lin.short.values.astype(bool), lin.ordinary.values
        x = (gf * st_mask) @ s
        y = (gf * ~st_mask) @ s
        tau_st, tau_lt = (self.rates["st_gain"], self.rates["lt_gain"]) if tau_eff is None else tau_eff
        z = k_ann @ s
        L1, L2 = tau_st * x + tau_lt * y + z, tau_lt * (x + y) + z
        cons = [s <= lots.value.values, t >= L1, t >= L2]
        if v4.get("enforce_locked") and "locked" in lots and lots.locked.fillna(False).astype(bool).any():
            cons.append(s[np.where(lots.locked.fillna(False).astype(bool).values)[0]] == 0)
        if "sellable" in lots and not lots.sellable.astype(bool).all():
            cons.append(s[np.where(~lots.sellable.astype(bool).values)[0]] == 0)

        # R11: persona cash_available_for_taxes pays the tax first; the taxable bucket pays u >= max(t - cash, 0)
        cash_tax = float(hh.get("cash_available_for_taxes") or 0.0) if v4.get("cash_for_taxes") else 0.0
        t_pay = t
        kw = dict(tau_eff=tau_eff, R=R, mode=mode, target=target, lam=lam, milp=milp, floor=floor, extra=extra,
                  reserve=reserve, tax_cap=tax_cap)
        #  sweep fix X3: without outside cash the same leak (t above its bound burns taxable cash, lam < 2) needs the
        # same exact split: (0) t = 0 >= L1, L2; (2) t = L1 >= L2; (3) t = L2 >= L1
        if cash_tax <= 0 and mode == "track" and not LEGACY_TAX_PAY and _cash_branch is None:
            sols = [self.solve_one(gamma, m, _cash_branch=k, **kw) for k in (0, 2, 3)]
            ok = [x for x in sols if x["status"] in OK]
            return min(ok, key=lambda x: x["objective"]) if ok else sols[-1]
        if cash_tax <= 0 and _cash_branch is not None:
            cons += [t == 0, L1 <= 0, L2 <= 0] if _cash_branch == 0 else (
                [t == L1, L1 >= L2] if _cash_branch == 2 else [t == L2, L2 >= L1])
        # X3: a household with no taxable pot pays the tax from no pot: t costs nothing and could float above its bound
        if "taxable" not in prob.held.columns and not LEGACY_TAX_PAY and not (np.any(gf) or np.any(k_ann)):
            cons.append(t == 0)
        if cash_tax > 0:
            # owner T1 (phase 4): in tracking mode nothing pushes the pot's tax payment down, so v4.3's one-sided
            # t_pay >= t - C let the LP burn taxable cash to shrink the book toward its target. Exact fix without a MILP:
            # two LPs, (1) t <= C, t_pay = 0 and (2) t >= C, t_pay = t - C; the better objective is kept (advisor review)
            # owner T2 (16 Nov): with lam < 2 branch (2) still lifted t above its own bound (each $ of t shrinks the book; GEN_4300
            # 60/40 $1,023). t = max(L1, L2) is not convex, so (2) is split by the active bound: (2) t = L1 >= L2, (3) t = L2 >= L1
            if mode == "track" and not LEGACY_TAX_PAY and _cash_branch is None:
                sols = [self.solve_one(gamma, m, _cash_branch=k, **kw) for k in (1, 2, 3)]
                ok = [x for x in sols if x["status"] in OK]
                if not ok:
                    return sols[-1]
                return min(ok, key=lambda x: x["objective"])      # each branch records its own cash_branch
            t_pay = cp.Variable(nonneg=True)
            cons.append(t_pay >= t - cash_tax)
            if _cash_branch == 1:
                cons += [t <= cash_tax, t_pay == 0]
            elif _cash_branch in (2, 3):
                cons += [t >= cash_tax, t_pay == t - cash_tax] + ([t == L1, L1 >= L2] if _cash_branch == 2 else [t == L2, L2 >= L1])
        # self-financing per bucket; D4: a surrendered non-qualified annuity pays out cash into the taxable bucket
        flow_bucket = lots.account_bucket.replace({"nq_annuity": "taxable"}) if v4.get("annuity_surrender") else lots.account_bucket
        for a in prob.held.columns:
            lm = (flow_bucket == a).values.astype(float)
            cm = np.array([1.0 if aa == a else 0.0 for _, aa in cols])
            cm_cost_b = cm * buy_cost_rate
            out = (lm * sell_cost_rate) @ s + cm_cost_b @ b + (t_pay if a == "taxable" else 0) + (reserve or {}).get(a, 0.0)
            cons.append(lm @ s == cm @ cp.multiply(buyable, b) + out)
        cons.append(v >= 0)
        # owner T1 (phase 4, same leak family): v4.3's LP left b free on columns that cannot be bought; b counts nowhere in the
        # book but its spread enters the pot's cash constraint, so a tracking LP could "buy" phantom dollars to burn pot cash
        # (GEN_4310: $17bn of phantom buys, $218k burnt). The MILP path always fixed them to 0; now the LP does too.
        nb_cols = np.where(buyable <= 0)[0]
        if len(nb_cols) and not LEGACY_TAX_PAY and not milp:
            cons.append(b[nb_cols] == 0)
        mt = hh.get("max_tax_this_year")
        if mt is not None:                                   # owner O4: hard, whatever the other-income switch says
            cons.append(t <= float(mt) if tax_cap is None else t <= min(float(mt), tax_cap))
        for ti in sorted(set(ti for ti, _ in prob.pairs)):
            cm = np.array([1.0 if c[0] == ti and c in prob.pairs else 0.0 for c in cols])
            cons.append(cm @ b <= cfg["max_single_fund_buy"] * prob.total_value)
        noncash_val = lots.value[~is_cash_l].sum()
        cons.append((~is_cash_l).astype(float) @ s <= m * noncash_val)
        inst = self.screen.instruments.set_index("instrument")
        # D-012 (integrated engine): a concentration cap cannot force a sale the client has ruled out. A lot that is locked / not sellable stays whatever the cap says, so each cap is
        # max(cap, what is locked in that group). Before this, a client holding 46% of the book in a locked stock had NO feasible book at all (round L3: CL053, CL089, CL038, CL059).
        frozen = (lots.locked.fillna(False).astype(bool) | ~lots.sellable.astype(bool)).values
        fz = pd.Series(lots.value.values * frozen, index=lots.instrument.values).groupby(level=0).sum()
        is_stock_i = lambda t: t in inst.index and bool(inst.loc[t, "is_stock"])
        is_crypto_i = lambda t: t in inst.index and bool(inst.loc[t, "is_crypto"])
        for ti in sorted({c[0] for c in cols}):
            if is_stock_i(ti):
                cm = np.array([1.0 if c[0] == ti else 0.0 for c in cols])
                cons.append(cm @ v <= max(cfg["max_single_stock"] * prob.total_value, float(fz.get(ti, 0.0))))
        cm = np.array([1.0 if is_crypto_i(c[0]) else 0.0 for c in cols])
        if cm.any():
            cons.append(cm @ v <= max(cfg["max_crypto"] * prob.total_value, float(sum(x for t, x in fz.items() if is_crypto_i(t)))))
        cm = np.array([1.0 if is_stock_i(c[0]) else 0.0 for c in cols])
        if cm.any():
            cons.append(cm @ v <= max(cfg["max_stocks_total"] * prob.total_value, float(sum(x for t, x in fz.items() if is_stock_i(t)))))
        need = self.reserve_floor()                      # Q-B: hard (soft only down to the CI's own level)
        res_short = None
        if need > 0:
            ok_b = {"taxable"} | ({"tax_deferred", "tax_free"} if hh.get("retirement_accounts_accessible") else set())
            cm = np.array([1.0 if (c[0] in inst.index and inst.loc[c[0], "is_reserve"] and c[1] in ok_b) else 0.0 for c in cols])
            cons.append(cm @ v >= need)

        # scenario wealth and CVaR (Rockafellar-Uryasev)
        fee_extra = np.array([mi.kappa[a] * (prob.fee_new - (prob.fee_ci or {}).get((ti, a), 0.0)) for ti, a in cols]) * buyable
        W = G @ v - fee_extra @ b
        loss = prob.w0_pre - W
        N = R.shape[0]
        zeta = cp.Variable()
        u = cp.Variable(N, nonneg=True)
        alpha = cfg["cvar_alpha"]
        cvar = zeta + cp.sum(u) / ((1 - alpha) * N)
        cons += [u >= loss - zeta, cvar <= hh["L"] * prob.w0_pre]
        dirn = hh.get("risk_direction")
        rr = milp and bool(v4.get("relax_and_round")) and not v4.get("milp_max_funds")
        direction_check = None
        has_cone = False
        lazy_cone = None
        if v4.get("risk_rule_d1") and v4.get("m3_direction") and dirn in ("less", "same") and mode != "track":
            k = float(v4.get("m3_less_dispersion_factor", 0.90)) if dirn == "less" else 1.0
            Wk = self._weekly_matrix(cols, held_vec)
            if Wk is not None:
                A, sig_ci = _weekly_vol_factor(Wk, held_vec)
                direction_check = (A, k * sig_ci)
                if not milp or rr:
                    cone_c = cp.norm(A @ v, 2) <= k * sig_ci
                    if v4.get("lazy_cone") and not rr:
                        lazy_cone = cone_c
                    else:
                        cons.append(cone_c)
                        has_cone = True
            else:                                              # no weekly data: the one-year scenarios (earlier stand-in)
                W_ci = G @ held_vec
                mad_ci = float(np.mean(np.abs(W_ci - W_ci.mean())))
                dev = cp.Variable(N, nonneg=True)
                cons += [dev >= W - cp.sum(W) / N, dev >= cp.sum(W) / N - W, cp.sum(dev) / N <= k * mad_ci]
        kappa_v = np.array([mi.kappa[a] for _, a in cols])
        exp_gain = cp.sum(W) / N - kappa_v @ v
        H = hh["H_years"]
        eps = 1e-5 * (cp.sum(s) + cp.sum(b))                   # tie-break: free trades (401(k) exchanges) are not churned

        if floor:
            fg = self.track_groups(cols, floor.get("group_by", "sleeve"))
            cm = np.array([1.0 if fg[c] in set(floor["groups"]) else 0.0 for c in cols])
            cons.append(cm @ v >= floor["dollars"])

        tickets = 0
        if milp:
            m_min = float(v4.get("milp_min_trade_usd", 250.0))
            big = cfg["max_single_fund_buy"] * prob.total_value
            hid = lots.holding_id.astype(str).values
            hold_ids = list(dict.fromkeys(hid))
            za = cp.Variable(len(hold_ids), boolean=not rr)
            zp = cp.Variable(len(hold_ids), boolean=not rr)
            h_idx, h_val, h_part = [], [], []
            ptype = lots.product_type.astype(str).values
            locked = lots.locked.fillna(False).astype(bool).values if "locked" in lots else np.zeros(len(lots), bool)
            tick_h = []
            for k, h in enumerate(hold_ids):
                idx = np.where(hid == h)[0]
                Vh = float(lots.value.values[idx].sum())
                Sh = cp.sum(s[idx])
                cons += [za[k] + zp[k] <= 1, Sh >= Vh * za[k], Sh <= Vh * za[k] + max(Vh - m_min, 0.0) * zp[k], Sh >= m_min * zp[k]]
                whole = ptype[idx[0]] in WHOLE_CONTRACT_TYPES or bool(lots.is_annuity.values[idx[0]])
                if whole or Vh <= 2 * m_min:
                    cons.append(zp[k] == 0)
                h_idx.append(idx); h_val.append(Vh); h_part.append(not (whole or Vh <= 2 * m_min))
                if v4.get("enforce_locked") and locked[idx].any():
                    cons += [za[k] == 0, zp[k] == 0]
                t0 = lots.instrument.values[idx[0]]
                free = is_cash(t0) or str(lots.account_type.values[idx[0]]).startswith("plan_")
                tick_h.append(0.0 if free else costs.ticket(t0))
            bidx = np.where(buyable > 0)[0]
            ub = cp.Variable(len(bidx), boolean=not rr)
            cons += [b[bidx] <= big * ub, b[bidx] >= m_min * ub]
            if rr:
                cons += [za >= 0, za <= 1, zp >= 0, zp <= 1, ub >= 0, ub <= 1]
            nb = np.where(buyable <= 0)[0]
            if len(nb):
                cons.append(b[nb] == 0)
            tick_b = np.array([0.0 if is_cash(cols[k][0]) else costs.ticket(cols[k][0]) for k in bidx])
            tickets = np.array(tick_h) @ (za + zp) + tick_b @ ub
            if v4.get("milp_max_funds"):
                yk = cp.Variable(n_c, boolean=True)
                cons += [v <= prob.total_value * yk, cp.sum(yk) <= int(v4["milp_max_funds"])]
        cost_all = cost + tickets

        if mode == "track":
            grp = self.track_groups(cols, target.get("by", "sleeve"))
            ann_ids = set(getattr(intake, "annuities", {}) or {})
            tradable = np.array([0.0 if c[0] in ann_ids else 1.0 for c in cols])   # annuities stay outside the target
            gkeys = sorted(set(grp[c] for c in cols if tradable[cols.index(c)] > 0))
            w = {g: float(target["w"].get(g, 0.0)) for g in gkeys}
            tot_w = sum(w.values())
            w = {g: xx / tot_w for g, xx in w.items()} if tot_w > 0 else w
            total_tr = tradable @ v
            devs = []
            for g in gkeys:
                cm = np.array([1.0 if (grp[c] == g and tradable[i] > 0) else 0.0 for i, c in enumerate(cols)])
                d = cp.Variable(nonneg=True)
                cons += [d >= cm @ v - w[g] * total_tr, d >= w[g] * total_tr - cm @ v]
                devs.append(d)
            obj = cp.Minimize(cp.sum(cp.hstack(devs)) + float(lam) * (t + cost_all) - 1e-3 * H * exp_gain + eps
                              + (10.0 * res_short if res_short is not None else 0))
        else:
            obj = cp.Maximize(H * exp_gain - gamma * cvar - t - cost_all - eps - (10.0 * res_short if res_short is not None else 0))
        if extra is not None:
            more = extra({"s": s, "b": b, "t": t, "v": v, "x": x, "y": y, "cols": cols, "lots": lots, "buyable": buyable,
                          "prob": prob, "cfg": cfg})
            if more:
                cons += list(more)
        pr = cp.Problem(obj, cons)
        t_solve = _time.time()
        rr_used = None
        if milp and rr:
            rr_solver = cp.CLARABEL if has_cone else cp.HIGHS
            try:
                pr.solve(solver=rr_solver)                     # 1) LP relaxation
            except cp.error.SolverError:
                pass
            if pr.status in OK:
                sv0 = np.maximum(s.value, 0.0)
                za_r, zp_r, ub_r = _round_actions(np.array([sv0[i].sum() for i in h_idx]), np.array(h_val),
                                                  np.array(h_part, bool), np.maximum(b.value[bidx], 0.0), m_min)
                pr = cp.Problem(obj, cons + [za == za_r, zp == zp_r, ub == ub_r])   # 2) actions fixed: an LP again
                try:
                    pr.solve(solver=rr_solver)
                except cp.error.SolverError:
                    pass
            if pr.status not in OK:                            # 3) rounding infeasible: the timed MILP
                self.cfg = dict(cfg, v4=dict(v4, relax_and_round=False))
                try:
                    sol = self.solve_one(gamma, m, _cash_branch=_cash_branch, **dict(kw, milp=True))   # A1 audit: keep extra / reserve / tax cap
                finally:
                    self.cfg = cfg
                sol.setdefault("solver_info", {})["finish_method"] = "milp (rounding infeasible)"
                return sol
            rr_used = True
        if milp and not rr_used:
            try:
                pr.solve(solver=cp.HIGHS, time_limit=float(v4.get("milp_time_limit_s", 30)),
                         mip_rel_gap=float(v4.get("milp_rel_gap", 0.005)))
            except cp.error.SolverError:
                pass
        else:
            order = ([cp.HIGHS, cp.CLARABEL, cp.SCS] if v4.get("lp_highs_first") else [cp.CLARABEL, cp.HIGHS, cp.SCS])
            if has_cone:
                order = [cp.CLARABEL] + [o for o in order if o != cp.CLARABEL]
            _solve_chain(pr, order)
            # lazy cone: a constraint that does not bind leaves the optimum unchanged, so add it only when the book breaks it
            if (lazy_cone is not None and pr.status in OK
                    and np.linalg.norm(direction_check[0] @ np.maximum(v.value, 0.0)) > direction_check[1] * 1.0001):
                pr = cp.Problem(obj, cons + [lazy_cone])
                _solve_chain(pr, [cp.CLARABEL] + [o for o in order if o != cp.CLARABEL])
        solver_info = {"milp": bool(milp), "mode": mode, "status": pr.status, "seconds": round(_time.time() - t_solve, 2),
                       "n_scenarios": int(N), "solver": getattr(pr.solver_stats, "solver_name", None),
                       "solver_seconds": getattr(pr.solver_stats, "solve_time", None),
                       "compile_seconds": getattr(pr, "compilation_time", None)}
        self.timers["milp_solve" if milp else "lp_solve"] += _time.time() - t_solve
        if milp:
            solver_info["finish_method"] = "relax_and_round" if rr_used else "milp"
            solver_info["mip_gap"] = None
            if not rr_used:
                try:
                    solver_info["mip_gap"] = float(pr.solver_stats.extra_stats.mip_gap)
                except Exception:  # noqa: BLE001
                    solver_info["mip_gap"] = None
            if pr.status == "user_limit" or (not rr_used and pr.status not in OK and s.value is not None):
                solver_info["time_limited"] = True                # PROMPT rule 5: flagged, not hidden
        usable = pr.status in OK or (milp and s.value is not None)
        if not usable:
            return {"status": pr.status, "gamma": gamma, "m": m, "solver_info": solver_info}
        sv = np.maximum(s.value, 0.0)
        bv = np.where(buyable > 0, np.maximum(b.value, 0.0), 0.0)
        lot_pot = np.array([self.flow_pot(a) for a in lots.account_bucket])
        col_pot = np.array([a for _, a in cols])

        def per_dollar_by_pot(sv_, bv_):
            return {a: float((sell_cost_rate * sv_)[lot_pot == a].sum() + (buy_cost_rate * bv_)[col_pot == a].sum())
                    for a in prob.held.columns}
        cost_lp = per_dollar_by_pot(sv.copy(), bv.copy())      # what the LP funded inside each pot
        # solver tolerance can sell a few cents-to-dollars above a lot's value (S18, seed 7105: +$1.3 on a $300k holding) and leave
        # v slightly negative, which the clip then turned into money. Cap each sale at its lot and take the unreceived dollars
        # out of the same pot's buys, so the book is held - sold + bought exactly.
        over = np.maximum(sv - lots.value.values, 0.0)
        sv = sv - over
        for a in set(lot_pot[over > 0]):
            d = float(over[lot_pot == a].sum())
            ks = [k for k in range(n_c) if col_pot[k] == a and bv[k] > 0]
            tot = float(sum(bv[k] for k in ks))
            for k in ks:
                bv[k] *= max(1.0 - d / tot, 0.0)
        v_exact = held_vec - A_sell @ sv + np.where(buyable > 0, bv, 0.0)
        for j, (_, l) in enumerate(lots.iterrows()):            # net a sale against a buy of the same fund in the same pot
            k = cols.index((l.instrument, l.account_bucket))
            d = min(sv[j], bv[k])
            sv[j] -= d
            bv[k] -= d
        sells = {lid: float(xx) for lid, xx in zip(lots.lot_id, sv)}
        buys = {cols[k]: float(xx) for k, xx in enumerate(bv) if xx > 0.5}
        tick = self.ticket_charges_by_pot(sv, buys)
        net = per_dollar_by_pot(sv, bv)
        trade_cost = float(sell_cost_rate @ sv + buy_cost_rate @ bv) + float(sum(tick.values()))
        pot_costs = {a: {"lp": cost_lp[a] + (reserve or {}).get(a, 0.0), "actual": net[a] + tick.get(a, 0.0)}
                     for a in prob.held.columns}
        tax_paid_lp = float(t_pay.value) if t_pay is not t else float(t.value)
        if "taxable" not in prob.held.columns and not LEGACY_TAX_PAY:
            tax_paid_lp = 0.0      # X3 (found on R5122): no pot paid it; settling it would create cash in a pot that is not there
        bound = max(0.0, tau_st * float(x.value) + tau_lt * float(y.value) + float(z.value),
                    tau_lt * (float(x.value) + float(y.value)) + float(z.value))
        if _cash_branch is not None:
            solver_info["cash_branch"] = _cash_branch
        pos = pd.Series(np.maximum(v_exact, 0.0), index=pd.MultiIndex.from_tuples(cols, names=["instrument", "bucket"]))
        status = pr.status if pr.status in OK else "optimal_inaccurate"     # MILP incumbent
        ok_dir = True if direction_check is None else bool(
            np.linalg.norm(direction_check[0] @ np.maximum(v.value, 0.0)) <= direction_check[1] * 1.0001)
        res = {"status": status, "gamma": gamma, "m": m, "sells": sells, "buys": buys, "positions": pos,
                "tax_linear": float(t.value), "trade_cost": trade_cost, "cvar_model": float(cvar.value),
                "realised_st": float(x.value), "realised_lt": float(y.value), "solver_info": solver_info,
                "direction_ok": ok_dir, "pot_costs": pot_costs, "tax_paid_lp": tax_paid_lp,
                "objective": float(pr.value) if pr.value is not None else np.inf,
                # > 0: pot cash paid as tax above what the LP's own bound needs (a leak). With outside cash C, t may sit
                # anywhere in [bound, C] at no cost to the book, so only the pot's payment above max(bound - C, 0) counts
                "tax_linear_excess": (0.0 if "taxable" not in prob.held.columns       # no pot pays it: nothing burnt (X3)
                                      else tax_paid_lp - max(bound - cash_tax, 0.0) if t_pay is not t else float(t.value) - bound),
                "reserve_shortfall": max(float(hh.get("near_liquidity_need", 0.0) or 0.0) - self.reserve_have(pos), 0.0)}
        #  sweep fix X3c (found on R5135, via the relax-and-round finisher): in optimise mode t is minimised, but t_pay >= t - C is one-sided, so a book that gains from
        # shrinking (e.g. dropping low-yield deposits) can still burn taxable cash as "tax" (R5135: $144k). Only when that
        # happens: the same exact branches as T2, best objective kept (optimise maximises)
        if (mode != "track" and not LEGACY_TAX_PAY and _cash_branch is None and cash_tax > 0 and not milp
                and res["tax_linear_excess"] > 1.0):
            sols = [res] + [self.solve_one(gamma, m, _cash_branch=k, **kw) for k in (1, 2, 3)]
            ok = [x for x in sols[1:] if x["status"] in OK]
            # no branch is feasible: the book only exists by burning taxable cash (e.g. relax-and-round forced sales whose
            # cash no allowed buy can take): not a book (the finisher then keeps the LP book)
            return max(ok, key=lambda x: x["objective"]) if ok else sols[-1]
        return res

    # ------------------------------------------------------------------ exact-tax loop (the core owns it, D3)
    def solve(self, gamma, m, tau_eff=None, max_iter=None, **kw) -> dict:
        """_solve_exact, then (owner mode;  sweep fixes X2 / X4) up to 3 repairs of a final book that the LP could not
        see: (X2) fixed charges (tickets, closure fees) a pot could not pay inside itself -> re-solve with that pot reserving
        them; (X4) exact tax above max_tax_this_year (the LP caps its linear tax) -> re-solve with the linear cap lowered by
        the excess; still above after the repairs -> infeasible with the reason (caps are hard, owner O4)."""
        sol = self._solve_exact(gamma, m, tau_eff, max_iter, **kw)
        if LEGACY_TAX_PAY or not self.cfg.get("v4", {}).get("settle_book", False):
            return sol
        mt = self.intake.household.get("max_tax_this_year")
        reserve, cap = dict(kw.pop("reserve", None) or {}), kw.pop("tax_cap", None)
        repairs = []
        for _ in range(3):
            if sol["status"] not in OK:
                break
            short = {a: float(v.get("short", 0.0)) for a, v in (sol.get("settlement") or {}).items() if v.get("short", 0.0) > 0.01}
            over = (float(sol["tax_exact"]) - float(mt)) if mt is not None else 0.0
            if not short and over <= 1.0:
                break
            for a, x in short.items():
                reserve[a] = reserve.get(a, 0.0) + x + 0.01
            if over > 1.0:
                cap = (float(sol["tax_linear"]) if cap is None else cap) - over - 0.01
            repairs.append({"reserve": dict(reserve), "tax_cap": cap})
            sol = self._solve_exact(gamma, m, tau_eff, max_iter, reserve=reserve, tax_cap=cap, **kw)
        if repairs:
            sol["repairs"] = repairs
        if sol["status"] in OK and mt is not None and float(sol["tax_exact"]) > float(mt) + 1.0:
            return {"status": "infeasible", "gamma": gamma, "m": m, "solver_info": dict(sol.get("solver_info") or {}),
                    "reason": f"exact tax {sol['tax_exact']:,.0f} stays above max_tax_this_year {float(mt):,.0f} after "
                              f"{len(repairs)} re-solves with a lower linear tax cap (owner O4: the tax limit is hard)"}
        return sol

    def _solve_exact(self, gamma, m, tau_eff=None, max_iter=None, **kw) -> dict:
        """Solve, price the trades exactly through the TaxModel, re-solve at the effective rates until the linear and exact
        tax agree within max(tol_abs, tol_rel x tax); reports `tax_loop_converged` (v4.3 solve_with_m4)."""
        cfg = self.cfg
        hist = []
        converged = False
        sol = None
        for it in range(cfg["engine_max_iter"] if max_iter is None else int(max_iter)):
            sol = self.solve_one(gamma, m, tau_eff=tau_eff, **kw)
            if sol["status"] not in OK:
                return sol
            t_p = _time.time()
            exact = self.tax.price(sol["sells"])
            self.timers["tax_pricing"] += _time.time() - t_p
            raw = float(exact["tax_increase"]["total_tax"])
            tx = max(raw, 0.0)                       # Q-D: a refund is never credited as cash; the raw number stays in `tax_raw`
            gap = abs(tx - sol["tax_linear"])
            hist.append({"iter": it + 1, "tax_linear": sol["tax_linear"], "tax_exact": tx, "gap": gap})
            sol["tax_exact"], sol["tax_raw"], sol["tax_detail"], sol["m4_iterations"] = tx, raw, exact, hist
            if gap <= max(cfg["engine_tol_abs"], cfg["engine_tol_rel"] * max(tx, 1.0)):
                converged = True
                break
            g = exact["realised_st"] + exact["realised_lt"]
            eff = tx / g if g > 0 else 0.0
            tau_eff = (max(eff, self.rates["st_gain"]), eff)
        sol["tau_eff_final"] = tau_eff
        sol["tax_loop_converged"] = converged
        if cfg.get("v4", {}).get("account_closure_fee") and sol.get("sells"):
            fee, closed = self.closure_fees(sol["sells"])
            sol["trade_cost"] += fee
            sol["closed_accounts"] = closed
            for a, f in self.closure_fees_by_pot(closed).items():
                sol["pot_costs"][a]["actual"] += f
        if cfg.get("v4", {}).get("settle_book", False):
            cash = (float(self.intake.household.get("cash_available_for_taxes") or 0.0)
                    if cfg.get("v4", {}).get("cash_for_taxes") else 0.0)
            used = min(cash, max(sol["tax_exact"], 0.0))       # R11: outside cash that paid part of the tax
            sol["cash_for_taxes_used"] = used
            settle_by_pot(sol, used, room=self.cap_room, out_room=self.out_room(kw.get("floor")), cash=self.cash_key)
            self.record_implied_sales(sol)
        return sol

    # ------------------------------------------------------------------ evaluation (same metrics for every book)
    def evaluate(self, name, positions: pd.Series, tax: float, cost: float, R=None) -> dict:
        """positions: Series by (instrument, bucket) of dollars after the transition; scored on the 10,000 scenarios."""
        t_e = _time.time()
        try:
            return self._evaluate(name, positions, tax, cost, R)
        finally:
            self.timers["evaluate"] += _time.time() - t_e

    def _evaluate(self, name, positions, tax, cost, R=None) -> dict:
        mi, prob = self.mi, self.prob
        R = mi.scen_eval if R is None else R
        idx = {t: k for k, t in enumerate(mi.instruments)}
        fee_rate = fee_rate_of_positions(positions, self.ci_positions(), prob.fee_ci or {}, prob.fee_new).to_dict()
        W = np.zeros(R.shape[0])
        v_after = 0.0
        exp_ret_parts = 0.0
        for (t, a), v in positions.items():
            if v <= 0:
                continue
            k = mi.kappa[a]
            net = R[:, idx[t]] - mi.er[t] - fee_rate.get((t, a), 0.0) - (mi.drag[t] if a == "taxable" else 0.0)
            W += k * v * (1 + net)
            v_after += k * v
            exp_ret_parts += k * v * (mi.mu_after.loc[t, a] - fee_rate.get((t, a), 0.0))
        loss = prob.w0_pre - W
        alpha = self.cfg["cvar_alpha"]
        var = np.quantile(loss, alpha)
        cvar = loss[loss >= var].mean()
        return {"portfolio": name, "after_tax_value_after_transition": v_after,
                "expected_after_tax_return": exp_ret_parts / v_after if v_after > 0 else 0.0,
                "expected_after_tax_gain_1y": exp_ret_parts,
                "expected_W_1y_scen": W.mean(),
                "CVaR95_loss": cvar, "CVaR95_pct": cvar / prob.w0_pre, "VaR95_pct": var / prob.w0_pre,
                "prob_loss_gt_L": float((loss > self.L * prob.w0_pre).mean()),
                "transition_tax": tax, "transition_cost": cost, "one_time_total": tax + cost,
                "meets_risk_limit": cvar <= self.L * prob.w0_pre + 1e-6}


# ---------------------------------------------------------------------- helpers (pure)
def _with_cash_sweep(mi, screen):
    """ sweep fix X5b: settlement cash goes to the cash sweep (owner C1), but a household that holds none had no
    CASH_SWEEP column (KeyError in the evaluation). Add it, priced like the universe's lowest-volatility cash-sleeve
    instrument with no expense ratio (a bank sweep, as for a held sweep); no cash instrument -> unchanged (flagged short)."""
    if CASH in mi.instruments:
        return mi
    inst = screen.instruments.set_index("instrument")
    c = [t for t in mi.instruments if t in inst.index and inst.loc[t, "sleeve"] == "cash" and t in mi.B.index
         and not str(t).startswith("DEP_")]
    if not c:
        return mi
    px = min(c, key=lambda t: float(np.nan_to_num(inst.loc[t, "volatility"], nan=1.0)))
    j = mi.instruments.index(px)
    add = lambda df: pd.concat([df, df.loc[[px]].rename(index={px: CASH})])
    mu_after = add(mi.mu_after)
    mu_after.loc[CASH] = mi.mu_after.loc[px] + float(mi.er[px])          # no expense ratio on the sweep
    sig = add(mi.sigma)
    sig[CASH] = sig[px]
    return dataclasses.replace(
        mi, instruments=list(mi.instruments) + [CASH], B=add(mi.B), sigma=sig,
        mu=pd.concat([mi.mu, pd.Series({CASH: mi.mu[px]})]), er=pd.concat([mi.er, pd.Series({CASH: 0.0})]),
        yields=add(mi.yields), drag=pd.concat([mi.drag, pd.Series({CASH: mi.drag[px]})]), mu_after=mu_after,
        scen=np.column_stack([mi.scen, mi.scen[:, j]]), scen_eval=np.column_stack([mi.scen_eval, mi.scen_eval[:, j]]),
        log=list(mi.log) + [f"CASH_SWEEP (settlement cash) added, priced like {px} with no expense ratio (X5b)"])



def _solve_chain(pr, order) -> None:
    """Try the solvers in order. A proven status ends the chain (S6: SCS after a proven "infeasible" once returned an inaccurate
    book of an infeasible LP); an "optimal_inaccurate" answer is kept only if no later solver proves "optimal" (A1 audit:
    the first solver's inaccurate answer used to end the chain)."""
    fallback = None
    for solver in order:
        if fallback is not None and solver == cp.SCS:
            continue                       # SCS is the slow last resort: not worth it once an accepted answer exists
        try:
            pr.solve(solver=solver)
        except cp.error.SolverError:
            continue
        if pr.status in ("optimal",) + PROVEN:
            return
        if pr.status in OK and fallback is None:
            fallback = solver
    if fallback is not None and pr.status != "optimal":
        pr.solve(solver=fallback)          # the stored solution must be the accepted one


def _round_actions(sold, value, part_ok, bought, m_min):
    """Relax-and-round: 0/1 actions from the relaxed LP's trades (sell all / sell part / buy), feasible with the MILP's
    rules: sell all -> sold = value; sell part -> m_min <= sold <= value - m_min (only if part_ok); buy -> bought >= m_min."""
    traded = sold >= m_min / 2
    sell_all = traded & np.where(part_ok, sold >= value - m_min / 2, sold >= 0.5 * value)
    sell_part = traded & part_ok & ~sell_all
    buy = bought >= m_min / 2
    return sell_all.astype(float), sell_part.astype(float), buy.astype(float)


def _weekly_vol_factor(Wk: np.ndarray, held_vec: np.ndarray) -> tuple[np.ndarray, float]:
    """A with ||A v|| = weekly dollar volatility of book v (PSD square root of the weekly covariance, so a constant column
    contributes nothing), and the CI's own value ||A held||. The covariance is PSD by construction (PROMPT rule 12)."""
    S = np.atleast_2d(np.cov(Wk, rowvar=False))
    w, Q = np.linalg.eigh((S + S.T) / 2)
    assert w.min() > -1e-9 * max(1.0, abs(w).max()), "weekly covariance is not positive semi-definite"
    A = (Q * np.sqrt(np.clip(w, 0.0, None))).T
    return A, float(np.linalg.norm(A @ held_vec))


def settle_by_pot(sol: dict, cash_used: float, room=None, out_room=None, cash=None) -> None:
    """Book = CI + outside cash used - exact tax - reported cost (v4 fix M2), settled pot by pot (owner P4, 15 Nov 2026).
    Each pot's LP funded its per-dollar costs at the LP's trades; the netting of a sale against a buy, the SAM tickets and the
    closure fees change that, and the taxable pot also settles (exact tax - outside cash) vs the LP's linear tax."""
    delta = {a: c["lp"] - c["actual"] for a, c in sol["pot_costs"].items()}
    delta["taxable"] = delta.get("taxable", 0.0) + sol["tax_paid_lp"] - (sol["tax_exact"] - cash_used)
    pos = sol["positions"].astype(float).copy()
    sol["buys"] = dict(sol["buys"])
    sol["settlement"] = apply_pot_deltas(pos, sol["buys"], delta, room, v43_rule="settle_book", out_room=out_room, cash=cash)
    sol["positions"] = pos.clip(lower=0.0)


def apply_pot_deltas(pos: pd.Series, buys: dict, delta: dict, room=None, v43_rule: str = "settle_book",
                     v43_key=None, out_room=None, cash=None) -> dict:
    """THE settlement seam (mutates pos and buys; returns the log). delta: pot -> dollars to add (+) or take out (-).
    Each pot's difference stays in that pot (owner P4; v4.3 settled every gap in taxable).
    Taking money out: the pot's buys first, else its positions, pro rata (as v4.3).
    Adding money (owner C1): only as buys with room under every cap (`room(k, pos, buys)`), each clamped to its room and
    re-checked after every addition (shared caps), the rest to the pot's cash sweep.
    v43_rule / v43_key name what v4.3 did at this call site ("settle_book", or "largest_taxable_buy" with its key); only the
    test-only parity mode (tools/_parity.py) reads them."""
    log = {}
    for a, d in sorted(delta.items()):
        gap = -d                                               # > 0: the pot holds too much
        if abs(gap) <= 0.01:
            continue
        if gap < 0 and room is not None:
            if a not in {k[1] for k in pos.index}:              # X3: never create cash in a pot the client does not have
                log[a] = {"gap_settled": 0.0, "from": "none (no such pot)", "short": gap}
                continue
            log[a] = _add_within_caps(pos, buys, a, -gap, room, cash)
            continue
        if gap > 0 and out_room is not None:
            log[a] = _take_above_floors(pos, buys, a, gap, out_room)
            continue
        pb = [k for k, v in buys.items() if k[1] == a and v > 0]
        pp = [k for k in pos.index if k[1] == a and pos[k] > 0]
        if pb and sum(buys[k] for k in pb) > gap:
            keys, base, where = pb, np.array([buys[k] for k in pb]), "buys"
        elif pp and pos[pp].sum() > gap:
            keys, base, where = pp, pos[pp].values, "positions"
        else:                                                  # flagged by check_book; no cash crosses pots
            log[a] = {"gap_settled": 0.0, "from": "none", "short": gap}
            continue
        share = gap * base / base.sum()
        for k, x in zip(keys, share):
            pos[k] -= x
            if k in buys:
                buys[k] = max(buys[k] - x, 0.0)
        log[a] = {"gap_settled": gap, "from": where}
    return log


def _add_within_caps(pos: pd.Series, buys: dict, pot: str, amount: float, room, cash=None) -> dict:
    """Water-fill `amount` over the pot's buys pro rata, each addition clamped to its cap room at that moment; what no buy
    can take goes to (CASH_SWEEP, pot) as a buy. Mutates pos and buys."""
    left = amount
    for _ in range(20):                                        # each round either places everything or fills >= 1 key
        keys = [k for k, v in buys.items() if k[1] == pot and v > 0 and room(k, pos, buys) > 0.005]
        if left <= 0.005 or not keys:
            break
        base = np.array([buys[k] for k in keys])
        for k, want in zip(keys, left * base / base.sum()):
            x = min(want, room(k, pos, buys))
            pos[k] = pos.get(k, 0.0) + x
            buys[k] += x
            left -= x
    to_cash = max(left, 0.0)
    k = (CASH, pot) if cash is None else cash(pot)   #  X5b: the pot's cash column the evaluation universe has
    if to_cash > 0.005 and k is None:
        return {"gap_settled": -(amount - to_cash), "from": "buys within caps", "short": -to_cash}
    if to_cash > 0.005:
        pos[k] = pos.get(k, 0.0) + to_cash
        buys[k] = buys.get(k, 0.0) + to_cash
    return {"gap_settled": -amount, "from": "buys within caps" + (f" + {to_cash:,.2f} to {k[0]}" if to_cash > 0.005 else "")}


def _take_above_floors(pos: pd.Series, buys: dict, pot: str, amount: float, out_room) -> dict:
    """owner F1: take `amount` out of the pot in tiers, each water-filled pro rata and clamped: (1) buys outside any floor,
    (2) floor / reserve buys down to the floor, (3) positions outside any floor, (4) floor / reserve positions down to the
    floor. What cannot be taken is logged as short (check_book flags it; no cash crosses pots). Mutates pos and buys."""
    left, implied = amount, {}
    for on_buys, protected in ((True, False), (True, True), (False, False), (False, True)):
        for _ in range(20):
            src = buys if on_buys else pos
            keys = [k for k, v in src.items() if k[1] == pot and v > 0.005 and np.isfinite(out_room(k, pos)) == protected
                    and min(v, out_room(k, pos), pos.get(k, 0.0)) > 0.005
                    and (on_buys or pot != "taxable" or is_cash(k[0]))]   # Q-C: no implied taxable sale (its gain is not priced)
            if left <= 0.005 or not keys:
                break
            base = np.array([src[k] for k in keys])
            for k, want in zip(keys, left * base / base.sum()):
                x = min(want, src[k], out_room(k, pos), pos.get(k, 0.0))
                pos[k] -= x
                if on_buys:
                    buys[k] = max(buys[k] - x, 0.0)
                else:                                      # a held position trimmed = a sale (recorded by the Core)
                    implied[k] = implied.get(k, 0.0) + x
                left -= x
    out = {"gap_settled": amount - max(left, 0.0), "from": "buys / positions above floors"}
    if implied:
        out["implied_sales"] = implied
    if left > 0.01:
        out["short"] = left
    return out


def same_book(p: pd.Series, q: pd.Series, tol: float) -> bool:
    """Two books are the same option when their L1 distance is at most tol x the first book's value."""
    return float(p.subtract(q, fill_value=0).abs().sum()) <= tol * float(p.sum())


def break_even_years(opt: dict, ci: dict) -> float:
    gain = opt["expected_after_tax_gain_1y"] - ci["expected_after_tax_gain_1y"]
    if opt["one_time_total"] <= 0:
        return 0.0
    return opt["one_time_total"] / gain if gain > 0 else np.inf
