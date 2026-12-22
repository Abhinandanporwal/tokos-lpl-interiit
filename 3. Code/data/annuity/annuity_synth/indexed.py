"""Fixed indexed (FIA) and registered index-linked (RILA) annuities: crediting terms SOLVED from the option budget on
any date, the credit of a term from the index data, and term histories. Any strategy dict can be passed:
{family: fixed_indexed|index_linked, method: cap|participation|spread|buffer|floor, term_years, buffer?, floor?,
 premium_bonus?, surrender?}."""
from __future__ import annotations

import datetime as dt
import math

from . import maths
from .config import Config
from .market import Market


class IndexCrediting:
    def __init__(self, market: Market, cfg: Config | None = None):
        self.mk = market
        self.cfg = cfg or market.cfg
        self.p = self.cfg.a["index_crediting"]
        self.strategies = {k: v for k, v in self.cfg.c["index_strategies"].items() if not k.startswith("_") and isinstance(v, dict)}
        self.schedules = self.cfg.c["exit_schedules"]

    def strategy(self, name_or_dict):
        return dict(self.strategies[name_or_dict]) if isinstance(name_or_dict, str) else dict(name_or_dict)

    def default_strategy(self, family: str) -> dict:
        return self.strategy(self.cfg.c["index_strategies"]["default_for_" + family])

    def inputs(self, date):
        d = str(date)[:10]
        iv = self.p["implied_vol"]
        vr = self.mk.realised_vol(d, iv["window_trading_days"])
        q = self.mk.dividend_yield(d)
        if vr is None or q is None:
            return None
        return {"date": d, "vol": min(max(vr + iv["premium_over_realised"], iv["floor"]), iv["cap"]), "vol_realised": vr, "q": q}

    def solve_terms(self, date, strategy) -> dict | None:
        s = self.strategy(strategy)
        mi = self.inputs(date)
        if mi is None:
            return None
        T = int(s["term_years"])
        fam = s["family"]
        tenor = max(self.p["asset_tenor_years"][fam], T)
        ya = self.mk.par(date, tenor) + self.p["insurer_asset_spread"]["value"]
        mg = self.p["insurer_margin"]
        margin = min(mg["max"], mg["share_of_asset_yield"] * max(ya, 0.0))
        r = math.log(1 + self.mk.par(date, T))
        q, vol = mi["q"], mi["vol"]
        maxcap = self.p["max_cap_per_year_of_term"] * T
        out = {"strategy": s, "date": mi["date"], "cap": None, "participation": 1.0, "spread": None, "budget": None,
               "asset_yield": ya, "margin": margin, "vol": vol, "dividend_yield": q, "risk_free": r}
        if fam == "fixed_indexed":
            n_surr = len(self.schedules[s.get("surrender", fam)]["schedule"] or [1])
            budget = (ya - margin) / (1 + ya) - (s.get("premium_bonus", 0.0) or 0.0) / n_surr
            out["budget"] = budget
            if s["method"] == "cap":
                out["cap"] = maths.solve_cap(budget, T, r, q, vol, maxcap)
            elif s["method"] == "participation":
                out["participation"] = maths.solve_participation(budget, T, r, q, vol)
            elif s["method"] == "spread":
                out["spread"] = maths.solve_spread(budget, T, r, q, vol)
        else:
            zcb = (1 + ya) ** (-T)
            mpv = margin * T * zcb
            if s["method"] == "buffer":
                b = s["buffer"]
                cap = maths.solve_buffer_cap(b, zcb, mpv, T, r, q, vol, maxcap)
                if cap is not None and cap >= maxcap - 1e-9:
                    target = 1.0 - mpv - zcb + maths.bs_put(1.0 - b, T, r, q, vol)
                    out["cap"], out["participation"] = None, target / maths.bs_call(1.0, T, r, q, vol)
                else:
                    out["cap"] = cap
            elif s["method"] == "floor":
                out["cap"] = maths.solve_floor_cap(-s["floor"], mpv, T, r, q, vol, maxcap)
        return out

    @staticmethod
    def credit(R: float, terms: dict) -> float:
        s = terms["strategy"]
        par, cap = terms.get("participation") or 1.0, terms.get("cap")
        if s["family"] == "fixed_indexed":
            if s["method"] == "spread":
                return max(R - (terms["spread"] or 0.0), 0.0)
            x = max(par * R, s.get("floor", 0.0) or 0.0)
            return min(x, cap) if cap is not None else x
        if s["method"] == "buffer":
            b = s["buffer"]
            if R >= 0:
                return min(par * R, cap) if cap is not None else par * R
            return 0.0 if R >= -b else R + b
        return min(max(R, s["floor"]), cap) if cap is not None else max(R, s["floor"])

    def credited_return(self, start, strategy, terms: dict | None = None) -> dict | None:
        """Terms set at `start` (or given) and the credit earned over the term from the index; None if the term ends
        after the data."""
        terms = terms or self.solve_terms(start, strategy)
        if terms is None:
            return None
        s0 = dt.date.fromisoformat(str(start)[:10])
        T = int(terms["strategy"]["term_years"])
        end = dt.date(s0.year + T, s0.month, min(s0.day, 28))
        if end.isoformat() > self.mk.index_dates[-1]:
            return {"terms": terms, "end": end.isoformat(), "index_return": None, "credited": None}
        _, a = self.mk.index_level(s0)
        _, b = self.mk.index_level(end)
        R = b / a - 1
        return {"terms": terms, "end": end.isoformat(), "index_return": R, "credited": self.credit(R, terms)}
