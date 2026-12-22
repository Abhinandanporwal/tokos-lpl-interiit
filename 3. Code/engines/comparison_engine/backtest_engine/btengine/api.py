"""The engine's entry point. Dict in, dict out, never raises (like the transition gateway).

    bt = Backtester                                  # loads the panel once
    res = bt.run(record, persona=None, tax_profile=None, settings=None)
    cmp = bt.compare(res_ci, res_pi)

record = any CI-schema record: a CI, or a PI as the transition gateway's post_transition_record.
"""
from __future__ import annotations

import json
import time
import traceback
from collections import OrderedDict
from pathlib import Path

import numpy as np

from . import fastsim, intake, metrics, sim, tax_v2, taxes, te, windows
from . import shared_rebalance as SR
from .costs_bt import TradeCosts
from .data.panel import Panel
from .metrics import _f

ENGINE_VERSION = "0.6.0 (2 Dec 2026)"
ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {"mode": "full", "rebalance": "shared", "holdout": False,   # B55: "shared" = the team rule, SR-2 by default since  (SR-1 by settings; same as the retirement engine); "annual" / "quarterly" / "threshold" = older per-account rules; "none" = drift
            "rebalancing": None,                  # shared-rule settings (SR-2 defaults), the same keys as the retirement engine's "rebalancing" (calendar_months, band_group_absolute, band_relative, loss_stop,...); None = the defaults
            "lengths_years": list(windows.LENGTHS_YEARS),
            "rolling_step_months": 1, "fast_rolling_step_months": 3, "upgrade_legacy_ci": False,
            "span": None,
            "fee_for_unstated": None,             # yearly advisory fee on accounts whose record states none (run_pair: 1.00% on the PI, cost rule A01)
            "terminal_age": None,                 # after-tax deferred-money horizon; None = shared horizon rule (or 100 without synthetic data)
            "client": None,                       # engine-only client facts: {plan_until_age, withdrawal_start_age, risk_answer}; else the persona's, else defaults (flagged)
            "use_proxies": False,                 # full mode: the WHOLE run uses in-bundle proxies for late-starting products (labelled; B51)
            "proxy_run": False,                   # full mode: also a LABELLED run with in-bundle proxies for late-starting products (never in compare / fast)
            "tax_provider": "v2",                 # B52: "v2" = the team's tax engine v2 computes every tax figure (fallbacks flagged); "fast" = the transition engine's model only
            "tax_fallback_check": False,          # full mode: also show the fallback model against v2 on this run's tax years (diagnostic)
            "allocation_over_time": True,
            "walk_forward": dict(windows.WALK_FORWARD)}   # full mode: train / test folds for this portfolio; None turns it off
PROPOSED_FEE = {"base": 0.01, "low": 0.005, "high": 0.025, "rule": "A01 LPL SAM advisory fee: 1.00% a year (user decision 13 Nov), band 0.50% to 2.50%"}                      # optional [first_month, last_month]: run only inside these months (run_pair sets it)
STATEMENT = "Past results are evidence, not a guarantee of future results."
PROXY_LABEL = "LONG-HISTORY RUN WITH PROXIES: months before a product existed use the full-history product that tracks it best (e.g. SGOV <- BIL, IBIT <- BTC); not evidence about the product itself"


class Backtester:
    CACHE_SIZE = 32          # finished results kept for reuse (B53)

    def __init__(self, cache_dir=None):
        self._cache = OrderedDict()
        self.panel = Panel(cache_dir or ROOT / "cache")
        self.cost_book = TradeCosts(te.cost_book(), "base")

    # ------------------------------------------------------------------ public
    def run(self, record, persona=None, tax_profile=None, settings=None):
        """one portfolio -> result. The same inputs give the same result, so a finished result is kept and reused (B53):
        the CI of a client is computed once however many PIs are compared with it (key: record, household, settings,
        engine version and tax engine commit; results are shared, read them, never change them)."""
        t0 = time.time()
        self._decisions = {}                                                    #: the base run's rebalancing decisions, per window and level, this run only
        try:
            st = dict(DEFAULTS, **(settings or {}))
            key = _cache_key(record, persona, tax_profile, st)
            if key is not None and key in self._cache:
                self._cache.move_to_end(key)
                return dict(self._cache[key], from_cache=True, runtime_ms=round((time.time() - t0) * 1000))
            _use_tax(st)
            self._rb_cfg = _rb_cfg(st)
            res = self._run(record, persona, tax_profile, st, t0)
            if res.get("status") == "ok":
                res["tax_source"] = tax_v2.source_report(st.get("tax_provider"))
                if key is not None:
                    self._cache[key] = res
                    while len(self._cache) > self.CACHE_SIZE:
                        self._cache.popitem(last=False)
            return res
        except Exception as e:  # never raise
            return {"status": "failed", "error": {"code": "internal", "message": f"{type(e).__name__}: {e}",
                                                  "trace": traceback.format_exc().splitlines()[-6:]},
                    "engine_version": ENGINE_VERSION, "runtime_ms": round((time.time() - t0) * 1000)}

    def common_span(self, records):
        """[first, last] months that every record's holdings cover (each record read with its own household)"""
        first, last = 0, len(self.panel.months) - 1
        for rec, persona, tax_profile, st in records:
            book, err = intake.read(rec, self.panel, persona, tax_profile, (st or {}).get("upgrade_legacy_ci", False), None, (st or {}).get("client"))
            if err or any(p.source[0] == "missing" for p in book.positions()):
                return None
            if (st or {}).get("use_proxies") and self._splice(book)[1]:
                return None
            span, _ = self._coverage(book)
            if span is None:
                return None
            first, last = max(first, span[0]), min(last, span[1])
        return [self.panel.months[first], self.panel.months[last]] if first <= last else None

    def run_pair(self, record_a, record_b, persona=None, tax_profile=None, settings=None, labels=("CI", "PI"), pi_fee=PROPOSED_FEE["base"],
                 ci_fee="same"):
        """both portfolios on the SAME months (the months both cover), then compare. -> (result_a, result_b, comparison)
        A fee stated in a record is always used. The PI's managed accounts with no fee in the record pay `pi_fee` (the proposed
        LPL fee, cost rule A01, 1.00% a year; None charges none). The CI's managed accounts with no fee in the record pay
        `ci_fee`: "same" (default, B50) = the PI's rate, so a missing input never tilts the comparison; None = 0%, the CI as
        stated (B45).
        settings.use_proxies = True gives the labelled long-history pair (B51): late-starting products borrow a full-history
        product's returns for the months before they existed, so the pair runs over more months."""
        st = dict(settings or {})
        span = self.common_span([(record_a, persona, tax_profile, st), (record_b, persona, tax_profile, st)])
        if span is not None:
            st["span"] = span
        a = self.run(record_a, persona, tax_profile, dict(st, fee_for_unstated=pi_fee if ci_fee == "same" else ci_fee))
        b = self.run(record_b, persona, tax_profile, dict(st, fee_for_unstated=pi_fee))
        return a, b, self.compare(a, b, labels)

    def compare(self, a, b, labels=("CI", "PI")):
        from .compare import compare
        try:
            return compare(a, b, labels)
        except Exception as e:
            return {"status": "failed", "error": {"code": "internal", "message": f"{type(e).__name__}: {e}",
                                                  "trace": traceback.format_exc().splitlines()[-6:]}}

    # ------------------------------------------------------------------ internals
    def _coverage(self, book):
        P = self.panel
        first, last, per = 0, len(P.months) - 1, {}
        for p in book.positions():
            if p.source[0] == "panel":
                c = P.coverage(p.source[1])
                if c is None:
                    return None, per
                per[p.pid] = {"series": p.source[1], "first": P.months[c[0]], "last": P.months[c[1]]}
                first, last = max(first, c[0]), min(last, c[1])
                r = P.ret[P.idx[p.source[1]], c[0]:c[1] + 1]
                if np.isnan(r).any():
                    per[p.pid]["holes"] = int(np.isnan(r).sum())
            else:
                per[p.pid] = {"series": ":".join(str(x) for x in p.source), "first": P.months[0], "last": P.months[-1]}
        # holes inside the common span refuse the whole run (no forward-fill)
        for p in book.positions():
            if p.source[0] == "panel" and np.isnan(P.ret[P.idx[p.source[1]], first:last + 1]).any():
                return None, per
        return (first, last), per

    def _sim(self, book, w, level, reb, band="base", track=False, cost_scn="base"):
        cb = self.cost_book if cost_scn == "base" else self.cost_book.scenario(cost_scn)
        cfg = base_cfg = getattr(self, "_rb_cfg", None)
        if reb == "shared" and cfg is not None and cost_scn != "base":           # the trade-cost band prices the rule's trades in that cost case
            cfg = dict(cfg, trade_costs=dict(cfg["trade_costs"], case=cost_scn))
        band_trades = cost_scn != "base" and reb == "shared"                    # 30 Nov 2026: the SAME trades as the base case (decided at base costs), priced at the band's costs
        record = follow = None
        if reb == "shared":                                                     #: every band run repeats the base run's rebalancing decisions
            key = (id(book), w.start, w.end, level)
            memo = self.__dict__.setdefault("_decisions", {})
            if band == "base" and cost_scn == "base":
                record = memo[key] = {"months": set(), "legs": {}}
            else:
                follow = memo.get(key)
                if follow is None:                                              # the base run of this window and level was not made yet
                    follow = {"months": set(), "legs": {}}
                    sim.simulate(book, self.panel, w.start, w.end, level, reb, "base", self.cost_book, False, rb_cfg=base_cfg, record=follow)
                    memo[key] = follow
        return sim.simulate(book, self.panel, w.start, w.end, level, reb, band, cb, track, rb_cfg=cfg,
                            decision_cost_book=self.cost_book if band_trades else None, decision_rb_cfg=base_cfg if band_trades else None,
                            record=record, follow=follow)

    def _block(self, book, w, reb, full=True):
        """all three levels of one window -> metrics block"""
        P = self.panel
        rf = P.rf[w.start:w.end + 1]
        labs = [P.months[w.start - 1] if w.start > 0 else "2016-11"] + P.months[w.start:w.end + 1]
        sims = {lv: self._sim(book, w, lv, reb, track=(full and lv in ("net_tax", "net_fees"))) for lv in ("gross", "net_fees", "net_tax")}
        out = {"window": {"kind": w.kind, "label": w.label, "start": P.months[w.start], "end": P.months[w.end], "months": w.months},
               "levels": {lv: metrics.path_returns(s.returns, rf, labs) for lv, s in sims.items()}}
        nt, nf, gr = sims["net_tax"], sims["net_fees"], sims["gross"]
        v0 = nt.start_value
        cpi0, cpi1 = P.cpi[w.start], P.cpi[w.end + 1]
        infl = cpi1 / cpi0 if (cpi0 and cpi1 and not np.isnan(cpi0) and not np.isnan(cpi1)) else None
        for lv, s in sims.items():
            mult = s.values[-1] / v0 if v0 > 0 else None
            out["levels"][lv]["cagr_real"] = _f(metrics.cagr(mult / infl, w.months)) if (mult and infl) else None
        at = nt.end_after_tax
        a0 = nt.after_tax_start
        out["money"] = {
            "start_value": _f(v0, 2), "end_value_gross": _f(gr.values[-1], 2), "end_value_net_fees": _f(nf.values[-1], 2),
            "end_value_pre_tax": _f(nt.values[-1], 2), "end_value_after_tax": _f(at, 2), "end_value_cash_out_today": _f(nt.end_after_tax_lump, 2),
            "start_value_after_tax": _f(a0, 2),
            "after_tax_cagr": _f(metrics.cagr(at / a0, w.months)) if (at and a0) else None,
            "after_tax_cagr_real": _f(metrics.cagr(at / a0 / infl, w.months)) if (at and a0 and infl) else None,
            "advisory_and_contract_fees": _f(nf.fees.sum(), 2), "trade_costs": _f(nf.costs.sum(), 2),
            "tax_paid_yearly": _f(nt.taxes.sum(), 2), "tax_federal": _f(nt.tax_detail["federal"], 2), "tax_state": _f(nt.tax_detail["state"], 2),
            "tax_niit": _f(nt.tax_detail["niit"], 2), "tax_at_end_if_sold": _f((nt.end_tax_detail or {}).get("year_and_sale_tax"), 2),
            "deferred_tax_liability_at_end": _f((nt.end_tax_detail or {}).get("deferred_tax"), 2) if nt.end_tax_detail else None,
            "deferred_average_rate": _f((nt.end_tax_detail or {}).get("deferred_average_rate"), 4),
            "marginal_ordinary_rate": _f((nt.end_tax_detail or {}).get("marginal_ordinary_rate"), 4),
            "surrender_charges_if_cashed_out": _f((nt.end_tax_detail or {}).get("surrender_charges_at_end"), 2) if nt.end_tax_detail else None,
            "income_by_character": {k: _f(v, 2) for k, v in nt.income.items()},
            "inflation_factor": _f(infl, 5)}
        cg, cf, ct = (out["levels"][x]["cagr"] for x in ("gross", "net_fees", "net_tax"))
        out["drag"] = {"fee_and_cost_drag": _f(cg - cf) if None not in (cg, cf) else None,
                       "yearly_tax_drag": _f(cf - ct) if None not in (cf, ct) else None,
                       "tax_at_end_drag": _f(ct - out["money"]["after_tax_cagr"]) if None not in (ct, out["money"]["after_tax_cagr"]) else None,
                       "note": "after-tax growth runs from the after-tax value at the start to the after-tax value at the end (same rule both ends)"}
        bench, stock, bond = metrics.benchmark_returns(P, w.start, w.end)
        out["versus_benchmark"] = {k: metrics.versus(nf.returns, b, rf) for k, b in bench.items()}
        out["benchmark_cagr"] = {k: _f(metrics.cagr(np.prod(1 + b), w.months)) for k, b in bench.items()}
        out["equal_risk"] = metrics.equal_risk(nf.returns, stock, bond, rf)
        out["makeup"] = {"turnover_per_year": _f(nf.turnover, 4), "trades": nf.trades}
        out["notes"] = sorted(set(nt.notes + nf.notes))
        out["_sims"] = sims
        return out

    def _batch(self, book, wins, reb, level="net_fees"):
        """pre-tax paths of many same-length windows at once (fastsim; equal to the reference loop). The shared rule SR-1
        plans across accounts, so it runs window by window in the reference loop (same result shape)."""
        if reb == "shared":
            runs = [self._sim(book, w, level, reb) for w in wins]
            return fastsim.Batch(np.array([w.start for w in wins]), wins[0].months, np.array([r.values for r in runs]), np.array([r.fees for r in runs]),
                                 np.array([r.costs for r in runs]), np.array([r.trades for r in runs]),
                                 np.array([r.turnover * float(np.mean(r.values)) * r.values.size / 12 for r in runs]), runs[0].start_value if runs else 0.0)
        return fastsim.simulate_batch(book, self.panel, [w.start for w in wins], wins[0].months, level, reb, self.cost_book)

    def _light(self, book, w, reb, track=False, nf_end=None, after_tax=True):
        """rolling windows: net_fees (pre-tax; from the batch when given) and net_tax (after-tax)"""
        P = self.panel
        if nf_end is None:
            nf_end = self._sim(book, w, "net_fees", reb).values[-1]
        row = {"start": P.months[w.start], "end": P.months[w.end], "months": w.months}
        if not after_tax:
            v0 = sum(p.value for p in book.positions())
            row.update({"cagr_pre_tax": metrics.cagr(nf_end / v0, w.months) if v0 > 0 else None, "end_pre_tax": float(nf_end), "start_value": v0})
            return row
        nt = self._sim(book, w, "net_tax", reb, track=track)
        v0 = nt.start_value
        mdd = metrics.drawdown(nt.returns)[0]
        at = nt.end_after_tax
        nf = type("NF", (), {"values": [nf_end]})
        return {**row,
                "cagr_pre_tax": metrics.cagr(nf.values[-1] / v0, w.months) if v0 > 0 else None,
                "cagr_after_tax": metrics.cagr(at / nt.after_tax_start, w.months) if (at and nt.after_tax_start) else None,
                "max_drawdown": mdd, "end_pre_tax": float(nf.values[-1]), "end_after_tax": at, "start_value": v0,
                "after_tax_path": nt.after_tax_path, "after_tax_start": nt.after_tax_start}

    def _run(self, record, persona, tax_profile, st, t0):
        P = self.panel
        bad = _check_settings(st, P)
        if bad:
            return {"status": "refused", "error": {"code": "bad_settings", "message": bad}, "engine_version": ENGINE_VERSION, "runtime_ms": round((time.time() - t0) * 1000)}
        if not isinstance(record, dict):
            return {"status": "refused", "error": {"code": "bad_record", "message": f"the portfolio must be a record (a dict), got {type(record).__name__}"},
                    "engine_version": ENGINE_VERSION, "runtime_ms": round((time.time() - t0) * 1000)}
        try:
            client_settings = dict(st["client"] or {})
            if client_settings.get("plan_until_age") is None and st["terminal_age"] is not None:
                client_settings["terminal_age"] = st["terminal_age"]
            book, err = intake.read(record, P, persona, tax_profile, st["upgrade_legacy_ci"], st["fee_for_unstated"], client_settings)
        except (ValueError, TypeError, KeyError, AttributeError) as e:     # an unreadable field: the input's fault, said plainly
            return {"status": "refused", "error": {"code": "bad_record", "message": f"a field could not be read: {type(e).__name__}: {e}"},
                    "engine_version": ENGINE_VERSION, "runtime_ms": round((time.time() - t0) * 1000)}
        base = {"engine_version": ENGINE_VERSION, "mode": st["mode"], "settings": {k: st[k] for k in DEFAULTS},
                "panel": {"built": P.info["built"], "months": P.info["months"], "products": P.info["products"]},
                "holdout_start": windows.HOLDOUT_START, "rebalancing_rule": _rule_info(st)}
        if err:
            return dict(base, status="refused", error=err, runtime_ms=round((time.time() - t0) * 1000))
        base["fee_unknown_accounts"] = [f.split(":")[1].strip() for f in book.flags if f.startswith("fee_unknown:")]
        fee_accounts = [f.split(":", 1)[0] for f in book.flags if "no advisory fee in the record;" in f]
        base["fee_policy"] = {"rate_for_unstated": st["fee_for_unstated"], "applied_to_accounts": fee_accounts}
        base.update({"portfolio_id": book.record_id, "persona_id": book.persona_id, "household_source": book.household_source,
                     "valuation_date": book.valuation_date, "total_value": book.total_value, "flags": book.flags,
                     "needs_input": book.needs_input, "risk_answer": book.risk_answer, "client": book.client,
                     "data_warnings": self._data_warnings(book), "household": _household(book)})
        base["deferred_horizon"] = {"age": (book.client.get("plan_until_age") or {}).get("value"),
                                    "source": (book.client.get("plan_until_age") or {}).get("source")}
        base["withdrawal_start_age"] = book.client.get("withdrawal_start_age")
        if any(p.source[0] == "missing" for p in book.positions()):
            return dict(base, status="refused", error={"code": "needs_input", "message": "a holding has no return series", "details": book.needs_input},
                        runtime_ms=round((time.time() - t0) * 1000))
        if st["use_proxies"]:
            used, refused_px = self._splice(book)
            if refused_px:
                return dict(base, status="refused", error={"code": "no_proxy", "message": "a late-starting product has no full-history product that tracks it", "details": refused_px},
                            runtime_ms=round((time.time() - t0) * 1000))
            base["proxies_used"] = {"label": PROXY_LABEL, "proxies": used}
        span, per = self._coverage(book)
        base["coverage"] = {"per_holding": per}
        if span is None:
            return dict(base, status="refused", error={"code": "no_common_data", "message": "the holdings share no run of months without gaps"},
                        runtime_ms=round((time.time() - t0) * 1000))
        first, last = span
        if st.get("span"):
            a, b = st["span"]
            first, last = max(first, P.month_idx.get(a, first)), min(last, P.month_idx.get(b, last))
            if last - first + 1 < windows.MIN_MONTHS:
                return dict(base, status="refused", error={"code": "span_too_short", "message": f"the requested months {a}..{b} leave {last - first + 1} months of common data"},
                            runtime_ms=round((time.time() - t0) * 1000))
            base["coverage"]["span_requested"] = [a, b]
        if last - first + 1 < windows.MIN_MONTHS:
            return dict(base, status="refused", error={"code": "span_too_short", "message": f"the holdings share {last - first + 1} months of data; a back-test needs at least {windows.MIN_MONTHS}"},
                        runtime_ms=round((time.time() - t0) * 1000))
        base["coverage"].update({"first": P.months[first], "last": P.months[last], "months": last - first + 1})
        mode = st["mode"]
        wins, refused = windows.plan(P.months, first, last, mode, st["lengths_years"], st["holdout"])
        base["refused_windows"] = refused
        reb = st["rebalance"]
        full_w = next(w for w in wins if w.kind == "full")

        if mode == "fast":
            return self._fast(book, base, wins, full_w, reb, st, t0)

        full = self._block(book, full_w, reb)
        sims = full.pop("_sims")
        # unknown distribution character: band on the after-tax value
        lo = self._sim(book, full_w, "net_tax", reb, band="low").end_after_tax
        hi = self._sim(book, full_w, "net_tax", reb, band="high").end_after_tax
        full["money"]["end_value_after_tax_band"] = {"all_unknown_qualified": _f(lo, 2), "base": full["money"]["end_value_after_tax"],
                                                     "all_unknown_ordinary": _f(hi, 2)}
        # cost basis not given (B40): the other end of the basis band
        if book.basis_assumed():
            alt = self._sim(book.with_alt_basis(), full_w, "net_tax", reb).end_after_tax
            full["money"]["end_value_after_tax_basis_band"] = {
                "base": full["money"]["end_value_after_tax"], "other_end": _f(alt, 2),
                "holdings": [{"holding_id": h, "rule": r} for h, r in book.basis_assumed()],
                "note": "a taxable holding's cost basis was not given: base and other end of the band, as stated per holding"}
        # trade costs: the cost data's favours / against figures (B42)
        tcb = {}
        for scn in ("favours", "against"):
            snf = self._sim(book, full_w, "net_fees", reb, cost_scn=scn)
            snt = self._sim(book, full_w, "net_tax", reb, cost_scn=scn)
            tcb[scn] = {"trade_costs": _f(snf.costs.sum(), 2), "end_value_net_fees": _f(snf.values[-1], 2), "end_value_after_tax": _f(snt.end_after_tax, 2)}
        full["money"]["trade_cost_band"] = {"low_cost": tcb["favours"], "base": {"trade_costs": full["money"]["trade_costs"], "end_value_net_fees": full["money"]["end_value_net_fees"],
                                                                                 "end_value_after_tax": full["money"]["end_value_after_tax"]},
                                            "high_cost": tcb["against"],
                                            "rule": "per trade: SAM trade charge + (half spread + exchange fee) x amount; low / high = the cost data's favours / against figures"}
        # rebalanced vs left to drift (no trades): both shown, then the difference (B41)
        other = "none" if reb != "none" else "shared"
        bh = self._block(book, full_w, other, full=False)
        bh_sims = bh.pop("_sims")
        full["rebalancing_effect"] = _rebalancing_effect(full, bh, sims, bh_sims, reb, other)
        full["rebalancing_effect"]["rolling"] = self._rebalance_rolling(book, wins, reb, other, st)
        full["makeup"].update(metrics.concentration(sims["net_fees"].weights_start))
        full["makeup"]["locked_by_exit_charges"] = self._locked(book)
        # rolling, non-overlapping
        rolling, nonoverlap = {}, {}
        longest = max([w for w in wins if w.kind == "rolling"], key=lambda w: w.months, default=None)
        for L in st["lengths_years"]:
            rw = [w for w in wins if w.kind == "rolling" and w.label == f"{L}y"][::max(1, st["rolling_step_months"])]
            if not rw:
                continue
            bat = self._batch(book, rw, reb)
            rows = [self._light(book, w, reb, track=(longest is not None and w.months == longest.months), nf_end=bat.values[i, -1])
                    for i, w in enumerate(rw)]
            rolling[f"{L}y"] = _rolling_summary(rows)
            rolling[f"{L}y"]["_rows"] = rows
            nonoverlap[f"{L}y"] = [{k: (_f(v) if isinstance(v, float) else v) for k, v in self._light(book, w, reb).items()
                                    if k not in ("after_tax_path", "after_tax_start")} for w in wins if w.kind == "nonoverlap" and w.label == f"{L}y"]
        stress = []
        for w in [w for w in wins if w.kind == "stress"]:
            b = self._block(book, w, reb, full=False)
            b.pop("_sims")
            inside = {}
            for nm, ss in (("rebalanced", sims if other == "none" else bh_sims), ("drift", bh_sims if other == "none" else sims)):
                v = ss["net_fees"].values
                k0, k1 = w.start - full_w.start, w.end - full_w.start
                prev = v[k0 - 1] if k0 > 0 else ss["net_fees"].start_value
                seg = np.concatenate([[prev], v[k0:k1 + 1]])
                inside[nm] = {"return": _f(seg[-1] / seg[0] - 1), "max_drawdown": _f(float((seg / np.maximum.accumulate(seg) - 1).min()))}
            stress.append({"name": w.label, "window": b["window"], "return_net_fees": b["levels"]["net_fees"]["cumulative"],
                           "max_drawdown": b["levels"]["net_fees"]["max_drawdown"], "benchmark_return": {k: _f(np.prod(1 + v) - 1) for k, v in metrics.benchmark_returns(P, w.start, w.end)[0].items()},
                           "months_to_recover_after": _recovery_after(sims["net_fees"], full_w, w),
                           "return_after_tax_yearly": b["levels"]["net_tax"]["cumulative"],
                           "inside_full_period": dict(inside, note="the same months read from the full-period paths: the drift portfolio has wandered since the start, the rebalanced one has not")})
        hold = {}
        for kind in ("in_sample", "holdout"):
            w = next((x for x in wins if x.kind == kind), None)
            if w is not None:
                b = self._block(book, w, reb, full=False)
                b.pop("_sims")
                hold[kind] = b
        res = dict(base)
        if st["tax_fallback_check"]:
            res["tax_fallback_check"] = tax_v2.compare_fallback(book, sims["net_tax"], taxes.fast_incremental_tax)
        if st["proxy_run"]:
            res["proxy_run"] = self._proxy_run(record, persona, tax_profile, st, book)
        if st["walk_forward"]:
            res["walk_forward"] = self._walk_forward_fixed(book, full_w, reb, st["walk_forward"])
        res.update({"status": "ok", "full_period": full, "calendar_years": _calendar(P, sims, full_w),
                    "rolling": {k: {kk: vv for kk, vv in v.items() if kk != "_rows"} for k, v in rolling.items()},
                    "nonoverlapping": nonoverlap, "stress": stress, "holdout": hold or None,
                    "attribution": _attribution(book, sims["net_fees"], P, full_w), "charts": _charts(P, sims, full_w, rolling, st["allocation_over_time"], bh_sims, other),
                    "checks": _checks(sims), "disclosure": _disclosure(book, P, full_w, refused)})
        res["engine_status"] = "failed" if any(not c["pass"] for c in res["checks"]) else "ok"
        res["_paths"] = {"full": {lv: s for lv, s in sims.items()}, "rolling_rows": {k: v["_rows"] for k, v in rolling.items()}}
        res["runtime_ms"] = round((time.time() - t0) * 1000)
        return res

    def _rebalance_rolling(self, book, wins, reb, other, st):
        """every rolling window under both rules (pre-tax, after fees; batched): how often rebalancing came out ahead"""
        out = {}
        for L in st["lengths_years"]:
            rw = [w for w in wins if w.kind == "rolling" and w.label == f"{L}y"]
            if not rw:
                continue
            a = self._batch(book, rw, reb).values[:, -1]
            b = self._batch(book, rw, other).values[:, -1]
            rebal, drift = (a, b) if other == "none" else (b, a)
            v0 = sum(p.value for p in book.positions())
            d = metrics.cagr_array(rebal / v0, rw[0].months) - metrics.cagr_array(drift / v0, rw[0].months)
            tie = np.abs(d) < 1e-9
            out[f"{L}y"] = {"windows": len(rw), "rebalanced_ahead_share": _f(float((d > 1e-9).mean())), "drift_ahead_share": _f(float((d < -1e-9).mean())),
                            "tie_share": _f(float(tie.mean())), "tie_meaning": "no rebalancing date falls inside the window, so both are the same" if tie.all() else None,
                            "yearly_growth_difference": {"worst": _f(float(d.min())), "median": _f(float(np.median(d))), "best": _f(float(d.max()))}}
        return out

    def _fast(self, book, base, wins, full_w, reb, st, t0):
        """fast mode ENDS BEFORE THE HOLDOUT (2024-10) unless settings.holdout is true: a search that ranks on fast output
        must not see Nov 2024 onwards."""
        P = self.panel
        if not st["holdout"]:
            h = P.month_idx[windows.HOLDOUT_START] - 1
            if full_w.end > h:
                if h - full_w.start + 1 < 12:
                    return dict(base, status="refused", error={"code": "no_in_sample_data", "message": "the holdings have under 12 months before the holdout start"},
                                runtime_ms=round((time.time() - t0) * 1000))
                wins, _ = windows.plan(P.months, full_w.start, h, "fast", st["lengths_years"], False)
                full_w = next(w for w in wins if w.kind == "full")
                base["fast_ends_before_holdout"] = P.months[h]
        rf = P.rf[full_w.start:full_w.end + 1]
        nf = self._sim(book, full_w, "net_fees", reb)
        nt = self._sim(book, full_w, "net_tax", reb)
        m = metrics.path_returns(nf.returns, rf)
        v0 = nt.start_value
        at = nt.end_after_tax
        out = {"cagr_net_fees": m["cagr"], "volatility": m["volatility"], "max_drawdown": m["max_drawdown"], "sharpe": m["sharpe"],
               "end_value_after_tax": _f(at, 2), "start_value_after_tax": _f(nt.after_tax_start, 2),
               "after_tax_cagr": _f(metrics.cagr(at / nt.after_tax_start, full_w.months)) if (at and nt.after_tax_start) else None,
               "start_value": _f(v0, 2), "months": full_w.months}
        med = {}
        for L in st["lengths_years"]:
            rw = [w for w in wins if w.kind == "rolling" and w.label == f"{L}y"][::max(1, st["fast_rolling_step_months"])]
            if rw:
                vals = [self._light(book, w, reb)["cagr_after_tax"] for w in rw]
                vals = [v for v in vals if v is not None]
                allw = [w for w in wins if w.kind == "rolling" and w.label == f"{L}y"]
                bat = self._batch(book, allw, reb)
                pre = metrics.cagr_array(bat.values[:, -1] / bat.start_value, allw[0].months)
                mdd = metrics.max_drawdown_array(bat.returns)
                med[f"{L}y"] = {"windows": len(rw), "median_after_tax_cagr": _f(float(np.median(vals))) if vals else None,
                                "pre_tax_all_windows": {"windows": len(allw), "median_cagr": _f(float(np.median(pre))), "p10_cagr": _f(float(np.quantile(pre, .1))),
                                                        "worst_cagr": _f(float(pre.min())), "share_losing_money": _f(float((pre < 0).mean())),
                                                        "median_max_drawdown": _f(float(np.median(mdd))), "worst_max_drawdown": _f(float(mdd.min()))}}
        res = dict(base)
        res.update({"status": "ok", "fast": out, "rolling_medians": med, "runtime_ms": round((time.time() - t0) * 1000),
                    "_paths": {"full": {"net_fees": nf, "net_tax": nt}}})
        return res

    # ------------------------------------------------------------------ walk-forward
    def _fold_stats(self, book, w, reb):
        P = self.panel
        nf = self._sim(book, w, "net_fees", reb)
        nt = self._sim(book, w, "net_tax", reb)
        m = metrics.path_returns(nf.returns, P.rf[w.start:w.end + 1])
        at, a0 = nt.end_after_tax, nt.after_tax_start
        return {"window": {"start": P.months[w.start], "end": P.months[w.end], "months": w.months},
                "cagr_net_fees": m["cagr"], "cumulative_net_fees": m["cumulative"], "volatility": m["volatility"], "max_drawdown": m["max_drawdown"],
                "sharpe": m["sharpe"], "after_tax_cagr": _f(metrics.cagr(at / a0, w.months)) if (at and a0) else None,
                "end_after_tax": _f(at, 2), "start_after_tax": _f(a0, 2), "_returns": nf.returns}

    def _walk_forward_fixed(self, book, full_w, reb, cfg):
        """one fixed portfolio over walk-forward folds: what it did in each train period and in the test block after it.
        For a portfolio that is not re-chosen this is a consistency check (does the past period say anything about the next?);
        the optimiser's real walk-forward re-chooses the PI each fold: Backtester.walk_forward."""
        cfg = dict(windows.WALK_FORWARD, **(cfg or {}))
        folds = windows.walk_forward(self.panel.months, full_w.start, full_w.end, cfg["train_years"], cfg["test_years"], cfg["anchored"])
        if not folds:
            return {"status": "refused", "reason": f"the common data ({full_w.months} months) is shorter than one train period plus 6 test months"}
        rows, oos = [], []
        for tr, ts in folds:
            a, b = self._fold_stats(book, tr, reb), self._fold_stats(book, ts, reb)
            oos.append(b.pop("_returns"))
            a.pop("_returns")
            rows.append({"train": a, "test": b})
        chain = np.concatenate(oos)
        ist = [r["train"]["cagr_net_fees"] for r in rows]
        oss = [r["test"]["cagr_net_fees"] for r in rows]
        same_sign = [(x > 0) == (y > 0) for x, y in zip(ist, oss) if None not in (x, y)]
        return {"status": "ok", "settings": cfg, "folds": rows,
                "out_of_sample_chained": {"start": rows[0]["test"]["window"]["start"], "end": rows[-1]["test"]["window"]["end"], "months": int(len(chain)),
                                          **{k: v for k, v in metrics.path_returns(chain).items() if k in ("cumulative", "cagr", "volatility", "max_drawdown")}},
                "mean_test_minus_train_cagr": _f(float(np.mean([y - x for x, y in zip(ist, oss) if None not in (x, y)]))) if rows else None,
                "folds_test_same_sign_as_train": f"{sum(same_sign)} of {len(same_sign)}",
                "note": "test blocks never overlap; train periods do (anchored). Pre-tax figures net of fees; after-tax per fold uses the same after-tax rule as every window."}

    def walk_forward(self, ci_record, build_pi, persona=None, tax_profile=None, settings=None, labels=("CI", "PI")):
        """the optimiser's walk-forward. For every fold, build_pi(train_end_month 'YYYY-MM') returns the PI record chosen using
        data up to that month ONLY (the caller's promise: the engine cannot check what data the optimiser read); the engine
        replays that PI and the CI over the test block after it. -> dict, never raises.
        Chained out-of-sample paths are pre-tax net of fees; each re-choice is assumed free (re-transition costs are not
        priced here; the gateway prices one transition at a time)."""
        try:
            st = dict(DEFAULTS, **(settings or {}))
            _use_tax(st)
            self._rb_cfg = _rb_cfg(st)
            cfg = dict(windows.WALK_FORWARD, **(st.get("walk_forward") or {}))
            P = self.panel
            ci_book, err = intake.read(ci_record, P, persona, tax_profile, st["upgrade_legacy_ci"], None, st["client"])
            if err:
                return {"status": "refused", "error": err}
            span, _ = self._coverage(ci_book)
            if span is None:
                return {"status": "refused", "error": {"code": "no_common_data", "message": "the CI's holdings share no run of months"}}
            last = span[1]
            if not st["holdout"]:                       # B38: like fast mode, the optimiser hook never sees the holdout unless asked
                last = min(last, P.month_idx[windows.HOLDOUT_START] - 1)
            folds = windows.walk_forward(P.months, span[0], last, cfg["train_years"], cfg["test_years"], cfg["anchored"])
            rows, ca, cb = [], [], []
            for tr, ts in folds:
                train_end = P.months[tr.end]
                try:
                    rec = build_pi(train_end)
                except Exception as e:
                    rows.append({"train_end": train_end, "status": "refused", "reason": f"build_pi failed: {type(e).__name__}: {e}"})
                    continue
                try:
                    pb, err = intake.read(rec, P, persona, tax_profile, st["upgrade_legacy_ci"], PROPOSED_FEE["base"], st["client"]) if isinstance(rec, dict) else \
                        (None, {"code": "bad_record", "message": f"build_pi returned {type(rec).__name__}, not a record"})
                except (ValueError, TypeError, KeyError, AttributeError) as e:
                    pb, err = None, {"code": "bad_record", "message": f"a field could not be read: {type(e).__name__}: {e}"}
                if not err and any(p.source[0] == "missing" for p in pb.positions()):
                    err = {"code": "needs_input", "message": "a holding of the PI has no return series", "details": pb.needs_input}
                if err:
                    rows.append({"train_end": train_end, "status": "refused", "error": err})
                    continue
                sp, _ = self._coverage(pb)
                if sp is None or sp[0] > ts.start or sp[1] < ts.end:
                    rows.append({"train_end": train_end, "status": "refused", "reason": "the PI's holdings do not cover the test block"})
                    continue
                a, b = self._fold_stats(ci_book, ts, st["rebalance"]), self._fold_stats(pb, ts, st["rebalance"])
                ca.append(a.pop("_returns"))
                cb.append(b.pop("_returns"))
                rows.append({"train_end": train_end, "status": "ok", labels[0]: a, labels[1]: b,
                             "pi_ahead_after_tax": (b["after_tax_cagr"] > a["after_tax_cagr"]) if None not in (a["after_tax_cagr"], b["after_tax_cagr"]) else None})
            ok = [r for r in rows if r["status"] == "ok"]
            out = {"status": "ok" if ok else "refused", "settings": cfg, "folds": rows, "ends": P.months[last],
                   "holdout_included": bool(st["holdout"]),
                   "pi_ahead_after_tax": f"{sum(1 for r in ok if r['pi_ahead_after_tax'])} of {len(ok)} test blocks (independent: blocks never overlap)",
                   "note": "build_pi must use data up to train_end only. Re-transition costs at each re-choice are not priced. The PI pays the proposed fee "
                           f"{PROPOSED_FEE['base']:.2%} on managed accounts with none stated."}
            if ok:
                for lab, ch in ((labels[0], ca), (labels[1], cb)):
                    c = np.concatenate(ch)
                    out[f"chained_out_of_sample_{lab}"] = {k: v for k, v in metrics.path_returns(c).items() if k in ("cumulative", "cagr", "volatility", "max_drawdown")}
            return out
        except Exception as e:
            return {"status": "failed", "error": {"code": "internal", "message": f"{type(e).__name__}: {e}", "trace": traceback.format_exc().splitlines()[-6:]}}

    def _data_warnings(self, book):
        """products held whose data has a known problem (panel metadata flags, e.g. unresolved corporate actions)"""
        out = []
        for p in book.positions():
            if p.source[0] == "panel":
                fl = (self.panel.meta.get(p.source[1]) or {}).get("flags") or []
                if fl:
                    out.append({"holding_id": p.pid, "series": p.source[1], "flags": fl})
        return out

    def _proxy_run(self, record, persona, tax_profile, st, book):
        """LABELLED run for late-starting products (decision B4): each holding whose series starts after the panel's first
        month borrows, for the months before, the full-history product in the same data folder whose returns track it
        best over the months both have (at least 24). Reported apart; never used by compare, fast mode or the main numbers."""
        P = self.panel
        late = [p for p in book.positions() if p.source[0] == "panel" and (P.coverage(p.source[1]) or (0, 0))[0] > 0]
        if not late:
            return {"status": "not_needed", "reason": "every holding covers the whole panel"}
        chosen, refused = {}, []
        for p in late:
            px = self._proxy_for(p.source[1])
            if px is None:
                refused.append({"holding_id": p.pid, "series": p.source[1], "reason": "no full-history product in the same data folder tracks it (24+ shared months, correlation >= 0.5)"})
            else:
                chosen[p.pid] = px
        if refused:
            return {"status": "refused", "refused": refused, "proxies": list(chosen.values())}
        pb, _ = intake.read(record, P, persona, tax_profile, st["upgrade_legacy_ci"], st["fee_for_unstated"], st["client"])
        for pos in pb.positions():
            if pos.pid in chosen:
                pos.source = ("splice", pos.source[1], chosen[pos.pid]["proxy"])
        first = 0
        for pos in pb.positions():
            if pos.source[0] == "panel":
                first = max(first, (P.coverage(pos.source[1]) or (0, 0))[0])
        last = len(P.months) - 1
        if st.get("span"):
            first = max(first, P.month_idx.get(st["span"][0], first))
            last = min(last, P.month_idx.get(st["span"][1], last))
        w = windows.Window("full", f"proxy run {P.months[first]}..{P.months[last]}", first, last)
        b = self._block(pb, w, st["rebalance"], full=False)
        b.pop("_sims")
        return {"status": "ok", "label": "PROXY RUN: months before a product existed use another product's returns; not evidence about the product itself",
                "proxies": list(chosen.values()), "window": b["window"], "levels": b["levels"], "money": b["money"]}

    def _splice(self, book):
        """every late-starting holding borrows its proxy's returns for the months before it existed (B51).
        -> (proxies used, refused holdings). Changes the book in place."""
        P = self.panel
        used, refused = {}, []
        for p in book.positions():
            if p.source[0] == "panel" and (P.coverage(p.source[1]) or (0, 0))[0] > 0:
                px = self._proxy_for(p.source[1])
                if px is None:
                    refused.append({"holding_id": p.pid, "series": p.source[1]})
                else:
                    p.source = ("splice", p.source[1], px["proxy"])
                    used[px["product"]] = px
        return list(used.values()), refused

    def _proxy_for(self, pid):
        P = self.panel
        if not hasattr(self, "_proxy_cache"):
            self._proxy_cache = {}
        if pid in self._proxy_cache:
            return self._proxy_cache[pid]
        folder = (P.meta.get(pid) or {}).get("folder")
        c = P.coverage(pid)
        r = P.ret[P.idx[pid]]
        best = None
        for q in P.ids:
            if q == pid or (P.meta.get(q) or {}).get("folder") != folder:
                continue
            cq = P.coverage(q)
            if cq is None or cq[0] != 0 or np.isnan(P.ret[P.idx[q], :c[0] + 1]).any():
                continue
            both = ~np.isnan(r) & ~np.isnan(P.ret[P.idx[q]])
            if both.sum() < 24:
                continue
            x, y = r[both], P.ret[P.idx[q]][both]
            if np.std(x) == 0 or np.std(y) == 0:
                continue
            cor = float(np.corrcoef(x, y)[0, 1])
            if cor >= 0.5 and (best is None or cor > best[1]):
                best = (q, cor, int(both.sum()))
        out = None if best is None else {"product": pid, "proxy": best[0], "correlation": round(best[1], 3), "shared_months": best[2],
                                           "proxy_months": f"{P.months[0]}..{P.months[c[0] - 1]}", "folder": folder}
        self._proxy_cache[pid] = out
        return out

    def _locked(self, book):
        locked, frees = 0.0, []
        for p in book.positions():
            if p.exit_terms:
                try:
                    rate, _ = self.cost_book.exit_rate(p.exit_terms, book.valuation_date)
                except Exception:
                    rate = None
                if rate:
                    locked += p.value
                    if p.exit_terms.get("end_date"):
                        frees.append(p.exit_terms["end_date"])
        return {"share": _f(locked / book.total_value, 4) if book.total_value else None, "frees_on": max(frees) if frees else None}


# ---------------------------------------------------------------------- helpers
def _rule_info(st):
    """what rebalancing rule this run uses, in words and as settings (B55)"""
    if st["rebalance"] == "shared":
        cfg = SR.config(st.get("rebalancing") if st.get("rebalancing") is not None else "shared")
        return {"setting": "shared", "rule_id": SR.RULE_ID, "rule_date": SR.RULE_DATE, "in_words": SR.describe(cfg), "settings": cfg,
                "same_as": "the retirement engine's rebalancing (retirement/shared_rebalance.py, the same file)"}
    words = {"annual": "every 12 months, each holding back to its day-0 weight inside its account (older rule, B7)",
             "quarterly": "every 3 months, each holding back to its day-0 weight inside its account (older rule, B7)",
             "threshold": "checked monthly, every account back to day-0 weights when a holding is 5 percentage points off (older rule, B7)",
             "none": "no trades: the portfolio drifts"}[st["rebalance"]]
    return {"setting": st["rebalance"], "rule_id": None, "in_words": words,
            "note": "not the shared rule SR-1: numbers will not line up with the retirement projection's rebalancing"}


def _rb_cfg(st):
    """the SR-1 settings of this run (None when the run uses an older rule or the settings are invalid: _check_settings refuses those)"""
    try:
        return SR.config(st.get("rebalancing") if st.get("rebalancing") is not None else "shared")
    except (ValueError, TypeError, AttributeError):
        return None


def _use_tax(st):
    """the run's tax provider (B52); the counts behind result.tax_source start from zero"""
    taxes.use("fast" if st.get("tax_provider") == "fast" else "v2")
    tax_v2.reset_stats()


def _cache_key(record, persona, tax_profile, st):
    """-> a key for the result cache (B53), or None when the inputs cannot be written as JSON (then no reuse)"""
    try:
        return json.dumps([ENGINE_VERSION, tax_v2.COMMIT, record, persona, tax_profile, st], sort_keys=True, allow_nan=True)
    except (TypeError, ValueError):
        return None


def _check_settings(st, P):
    """-> a message when a setting cannot be honoured, else None (checked before any work)"""
    if st["mode"] not in ("full", "fast"):
        return f"mode must be 'full' or 'fast', got {st['mode']!r}"
    if st["rebalance"] not in sim.REBALANCE_RULES:
        return f"rebalance must be one of {sim.REBALANCE_RULES}, got {st['rebalance']!r}"
    try:
        SR.config(st.get("rebalancing") if st.get("rebalancing") is not None else "shared")
    except ValueError as e:
        return str(e)
    L = st["lengths_years"]
    if not isinstance(L, (list, tuple)) or not L or not all(isinstance(x, int) and 1 <= x <= 9 for x in L):
        return f"lengths_years must be a non-empty list of whole years from 1 to 9 (the data holds 9.9 years), got {L!r}"
    for k in ("rolling_step_months", "fast_rolling_step_months"):
        if not isinstance(st[k], int) or st[k] < 1:
            return f"{k} must be a whole number of months, 1 or more, got {st[k]!r}"
    ta = st.get("terminal_age")
    if ta is not None and (not isinstance(ta, (int, float)) or not 0 < ta < 130):
        return f"terminal_age must be an age in years greater than 0 and less than 130, got {ta!r}"
    sp = st.get("span")
    if sp is not None:
        if not (isinstance(sp, (list, tuple)) and len(sp) == 2 and all(isinstance(x, str) and x in P.month_idx for x in sp)):
            return f"span must be [first month, last month] as 'YYYY-MM' inside {P.months[0]}..{P.months[-1]}, got {sp!r}"
        if sp[0] > sp[1]:
            return f"span runs backwards: {sp[0]} is after {sp[1]}"
    wf = st.get("walk_forward")
    if wf is not None and not isinstance(wf, dict):
        return f"walk_forward must be a dict like {{'train_years': 3, 'test_years': 1}} or None, got {wf!r}"
    if isinstance(wf, dict) and not all(isinstance(v, (int, bool)) for v in wf.values()):
        return f"walk_forward values must be whole numbers (and anchored true/false), got {wf!r}"
    cl = st.get("client")
    if cl is not None:
        if not isinstance(cl, dict):
            return f"client must be a dict of client facts, got {cl!r}"
        for k in ("plan_until_age", "withdrawal_start_age", "terminal_age"):
            if k in cl and cl[k] is not None and (not isinstance(cl[k], (int, float)) or not 0 < cl[k] < 130):
                return f"client.{k} must be an age in years, got {cl[k]!r}"
        ra = cl.get("risk_answer")
        if ra is not None:
            if not isinstance(ra, dict) or ra.get("change_vs_current") not in ("less", "same", "more", None):
                return f"client.risk_answer.change_vs_current must be 'less', 'same' or 'more', got {ra!r}"
            m = ra.get("max_tolerable_loss")
            if m is not None and (not isinstance(m, (int, float)) or not 0 < m <= 1):
                return f"client.risk_answer.max_tolerable_loss must be a share between 0 and 1 (0.2 = a 20% fall), got {m!r}"
    if st.get("tax_provider") not in ("v2", "fast"):
        return f"tax_provider must be 'v2' (the team's tax engine v2) or 'fast' (the transition engine's model), got {st.get('tax_provider')!r}"
    if not isinstance(st.get("use_proxies"), bool):
        return f"use_proxies must be true or false, got {st.get('use_proxies')!r}"
    if st.get("use_proxies") and st["mode"] == "fast":
        return "use_proxies is for full runs only: fast mode never uses proxies"
    for k in ("fee_for_unstated",):
        v = st.get(k)
        if v is not None and (not isinstance(v, (int, float)) or not 0 <= v <= 0.2):
            return f"{k} must be a yearly rate from 0 to 0.20, got {v!r}"
    return None


FS_NAMES = {"single": "single", "mfj": "married filing jointly", "mfs": "married filing separately", "hoh": "head of household", "qw": "qualifying surviving spouse"}


def _household(book):
    """the tax facts the engine used, as one summary (from the baseline the tax model built)"""
    b = book.baseline
    g = lambda k: getattr(b, k, None)  # noqa: E731
    return {"state": g("state"), "filing_status": FS_NAMES.get(g("fs"), g("fs")), "age": _f(g("age"), 1), "dependents": g("dependents"),
            "people_65_plus": g("n65"), "ordinary_income": _f(g("ordinary"), 2), "qualified_dividends_and_gains": _f(g("pref"), 2),
            "social_security": _f(g("ss"), 2), "deduction": _f(g("deduction"), 2), "source": book.household_source}


def _side(block, sims):
    lv, m = block["levels"], block["money"]
    nf = sims["net_fees"]
    return {"cagr_gross": lv["gross"]["cagr"], "cagr_net_fees": lv["net_fees"]["cagr"], "after_tax_cagr": m["after_tax_cagr"],
            "end_value_net_fees": m["end_value_net_fees"], "end_value_after_tax": m["end_value_after_tax"],
            "volatility": lv["net_fees"]["volatility"], "max_drawdown": lv["net_fees"]["max_drawdown"], "sharpe": lv["net_fees"]["sharpe"],
            "sortino": lv["net_fees"]["sortino"], "worst_12m": lv["net_fees"]["worst_12m"],
            "trade_costs": m["trade_costs"], "tax_paid_yearly": m["tax_paid_yearly"], "trades": int(nf.trades), "turnover_per_year": _f(nf.turnover, 4),
            "weights_end": {k: _f(v, 4) for k, v in nf.weights_end.items()}}


def _rebalancing_effect(full, bh, sims, bh_sims, reb, other):
    """the portfolio rebalanced by its rule and the same portfolio left to drift (no trades at all), side by side, and the
    difference rebalanced - drift (B41)"""
    main, base = _side(full, sims), _side(bh, bh_sims)
    rebal, drift = (main, base) if other == "none" else (base, main)
    rule = reb if other == "none" else other
    diff = {k: (_f(rebal[k] - drift[k], 2 if k.startswith(("end_", "trade", "tax")) else 6) if None not in (rebal[k], drift[k]) else None)
            for k in rebal if k not in ("weights_end",)}
    w0 = sims["net_fees"].weights_start
    we = drift["weights_end"]
    moved = sorted(((k, (we.get(k) or 0.0) - (w0.get(k) or 0.0)) for k in w0), key=lambda kv: -abs(kv[1]))
    out = {"rebalance_rule": rule, "rebalanced": rebal, "drift": drift, "difference_rebalanced_minus_drift": diff,
           "weight_drift": {"share_of_portfolio_moved": _f(0.5 * sum(abs(x) for _, x in moved), 4),
                            "largest_moves": [{"holding_id": k, "weight_start": _f(w0.get(k), 4), "weight_end_if_left": _f(we.get(k), 4), "change": _f(x, 4)} for k, x in moved[:5]],
                            "meaning": "how far the mix wanders from the starting weights when nothing is traded for the whole period"},
           "note": "drift = the same portfolio with no trades at all; rebalanced = back to the starting weights by the rule, inside each account, paying trade costs and the tax its sales cause"}
    # the old keys (main rule minus the other), kept for callers of 0.2
    out.update({"rule": reb, "baseline_rule": other,
                "cagr_net_fees_difference": _f((full["levels"]["net_fees"]["cagr"] or 0) - (bh["levels"]["net_fees"]["cagr"] or 0)),
                "after_tax_end_difference": _f((full["money"]["end_value_after_tax"] or 0) - (bh["money"]["end_value_after_tax"] or 0), 2)
                if None not in (full["money"]["end_value_after_tax"], bh["money"]["end_value_after_tax"]) else None,
                "volatility_difference": _f((full["levels"]["net_fees"]["volatility"] or 0) - (bh["levels"]["net_fees"]["volatility"] or 0)),
                "max_drawdown_difference": _f((full["levels"]["net_fees"]["max_drawdown"] or 0) - (bh["levels"]["net_fees"]["max_drawdown"] or 0)),
                "trade_costs_of_rule": full["money"]["trade_costs"]})
    return out


def _rolling_summary(rows):
    def stats(key):
        v = np.array([r[key] for r in rows if r[key] is not None], dtype=float)
        if len(v) == 0:
            return None
        return {"worst": _f(v.min()), "p10": _f(np.quantile(v, .1)), "median": _f(np.median(v)), "p90": _f(np.quantile(v, .9)), "best": _f(v.max())}
    pre = [r["cagr_pre_tax"] for r in rows if r["cagr_pre_tax"] is not None]
    return {"windows": len(rows), "overlapping": True, "cagr_pre_tax": stats("cagr_pre_tax"), "cagr_after_tax": stats("cagr_after_tax"),
            "max_drawdown": stats("max_drawdown"), "share_losing_money": _f(np.mean([c < 0 for c in pre])) if pre else None,
            "first_start": rows[0]["start"], "last_start": rows[-1]["start"]}


def _recovery_after(s, full_w, w):
    """months after the stress window's start until the full-period path regains its level before the stress"""
    k0 = w.start - full_w.start
    lvl = s.values[k0 - 1] if k0 > 0 else s.start_value
    after = np.where(s.values[k0:] >= lvl)[0]
    return int(after[0]) + 1 if len(after) else None


def _calendar(P, sims, w):
    rows = {}
    for k in range(w.months):
        y = P.months[w.start + k][:4]
        r = rows.setdefault(y, {"months": 0, "g": 1.0, "f": 1.0, "t": 1.0, "tax": 0.0, "income": 0.0, "b6040": 1.0, "ivv": 1.0})
        r["months"] += 1
        r["g"] *= 1 + sims["gross"].returns[k]
        r["f"] *= 1 + sims["net_fees"].returns[k]
        r["t"] *= 1 + sims["net_tax"].returns[k]
        r["tax"] += sims["net_tax"].taxes[k]
        r["income"] += sims["net_tax"].income_m[k]
        b, _, _ = metrics.benchmark_returns(P, w.start + k, w.start + k)
        r["b6040"] *= 1 + b["60_40_VTI_BND"][0]
        r["ivv"] *= 1 + b["IVV_SP500"][0]
    return [{"year": y, "months": r["months"], "partial": r["months"] < 12, "return_gross": _f(r["g"] - 1), "return_net_fees": _f(r["f"] - 1),
             "return_net_tax": _f(r["t"] - 1), "benchmark_60_40": _f(r["b6040"] - 1), "benchmark_ivv": _f(r["ivv"] - 1),
             "tax_paid": _f(r["tax"], 2), "income": _f(r["income"], 2)} for y, r in rows.items()]


def _attribution(book, s, P=None, w=None):
    v0 = s.start_value or 1.0
    by_h, by_cls, by_acc = [], {}, {}
    for p in book.positions():
        g = s.by_position_gain.get(p.pid, 0.0)
        growth = None
        if P is not None and w is not None:
            r = sim._series(p, P, w.start, w.end)[0]
            growth = float(np.prod(1 + np.nan_to_num(r)))
        by_h.append({"holding_id": p.pid, "series": ":".join(str(x) for x in p.source), "product": sim._series_name(p), "account_id": p.account_id, "value_start": _f(p.value, 2),
                     "weight_start": _f(s.weights_start.get(p.pid), 4), "weight_end": _f(s.weights_end.get(p.pid), 4),
                     "gain_after_fees": _f(g, 2), "contribution": _f(g / v0),
                     "own_growth_full_period": _f(growth, 6), "own_cagr_full_period": _f(metrics.cagr(growth, w.months), 6) if growth and growth > 0 else None})
        cls = p.exposure_class or p.product_type or "unknown"
        by_cls[cls] = by_cls.get(cls, 0.0) + g / v0
        by_acc[p.account_id] = by_acc.get(p.account_id, 0.0) + g / v0
    return {"basis": "full period, after fees, before tax; contribution = gain / start value", "by_holding": by_h,
            "by_asset_class": {k: _f(v) for k, v in by_cls.items()}, "by_account": {k: _f(v) for k, v in by_acc.items()}}


def _charts(P, sims, w, rolling, allocation=True, other_sims=None, other_rule=None):
    labs = P.months[w.start:w.end + 1]
    v0 = sims["gross"].start_value
    bench, _, _ = metrics.benchmark_returns(P, w.start, w.end)
    g = {lv: [_f(x / v0, 5) for x in s.values] for lv, s in sims.items()}
    if other_sims:
        g["drift_net_fees" if other_rule == "none" else "rebalanced_net_fees"] = [_f(x / v0, 5) for x in other_sims["net_fees"].values]
    nt = sims["net_tax"]
    if nt.after_tax_path is not None and nt.after_tax_start:
        g["after_tax"] = [_f(x / nt.after_tax_start, 5) for x in nt.after_tax_path]   # after-tax growth of $1 of after-tax money
    for k, b in bench.items():
        g[k] = [_f(x, 5) for x in np.cumprod(1 + b)]
    r = sims["net_fees"].returns
    w1 = np.concatenate([[1.0], np.cumprod(1 + r)])
    dd = (w1 / np.maximum.accumulate(w1) - 1)[1:]
    roll12 = [_f(np.prod(1 + r[i - 11:i + 1]) - 1) if i >= 11 else None for i in range(len(r))]
    vol12 = [_f(np.std(r[i - 11:i + 1], ddof=1) * np.sqrt(12)) if i >= 11 else None for i in range(len(r))]
    hist, edges = np.histogram(r, bins=20)
    return {"months": labs, "growth_of_1": g, "underwater": [_f(x) for x in dd], "rolling_12m_return": roll12, "rolling_12m_volatility": vol12,
            "monthly_return_histogram": {"edges": [_f(x) for x in edges], "counts": hist.tolist()},
            "rolling_outcome_spread": {k: v["cagr_after_tax"] for k, v in rolling.items()},
            "allocation_over_time": ({grp: {k: [_f(x, 4) for x in v] for k, v in d.items()} for grp, d in sims["net_fees"].allocation.items()}
                                     if allocation and sims["net_fees"].allocation else None),
            "waterfall": _waterfall(sims)}


def _waterfall(sims):
    gr, nf, nt = sims["gross"], sims["net_fees"], sims["net_tax"]
    v0 = gr.start_value
    steps = [("start", v0), ("market_gain", gr.values[-1] - v0), ("fees", -nf.fees.sum()),
             ("trade_costs_and_compounding", (nf.values[-1] - gr.values[-1]) + nf.fees.sum()),
             ("yearly_tax_and_compounding", nt.values[-1] - nf.values[-1])]
    if nt.end_after_tax is not None:
        steps.append(("tax_if_sold_and_deferred_liability", nt.end_after_tax - nt.values[-1]))
        steps.append(("after_tax_end", nt.end_after_tax))
    return [{"step": a, "amount": _f(b, 2)} for a, b in steps]


def _checks(sims):
    out = []
    for lv, s in sims.items():
        recon = s.start_value + sum(s.by_position_gain.values()) - s.costs.sum() - s.taxes.sum() - s.values[-1]
        out.append({"check": f"value reconciles ({lv})", "difference": _f(recon, 4), "pass": abs(recon) <= 0.01})
        out.append({"check": f"no negative value ({lv})", "pass": bool((s.values >= -1e-6).all())})
    return out


def _disclosure(book, P, w, refused):
    proxies = [f for f in book.flags if "proxy" in f.lower()]
    return {"test_period": f"{P.months[w.start]} to {P.months[w.end]} ({w.months} months)", "data": "final asset bundle (ASSET_DATA_V2): one price source per product plus its distributions; monthly total return",
            "proxies": proxies, "refused_windows": refused, "unknown_inputs": book.needs_input,
            "assumptions": [
                "Today's portfolio is replayed in every window; it is not the trades the client made.",
                "2026 tax law and today's household (ages, income, state) in every year.",
                "Fund expense ratios are inside fund prices and are never charged again.",
                "Distributions are reinvested at the end of the month of their ex-date.",
                "Rebalancing stays inside each account and returns it to the starting weights; lots are sold least tax first.",
                "Tax is settled every 12 months from the window start and paid from the taxable accounts; no outside cash.",
                "After-tax value: taxable lots sold; tax-deferred money withdrawn evenly to the plan-until age on top of the household's income (its average tax rate); Roth and HSA in full; a cash-out-today band (one year, early-withdrawal tax and surrender charges) beside it.",
                "A capital loss carried to the next year keeps its short- or long-term character.",
                "Tax-deferred withdrawals are stacked on today's household income, wages included: for a client still working this taxes IRA money harder than retirement would, which favours Roth conversions.",
                "Each taxable lot keeps today's basis-to-value ratio and holding period at every window start.",
                "A cost basis that was not given is estimated from the product's price history (or taken as bought today in the simple format); it is flagged and both ends are shown.",
                "Trade cost per trade: the SAM trade charge plus half the spread plus any exchange fee per leg; the cost data's low and high figures give a band.",
                "Unknown dividend character: base case uses each product's own known share (or a labelled rule); the band runs from all qualified to all ordinary.",
                "Wash sales are not modelled."],
            "survivorship": "All products in the data still trade today; funds and companies that closed since 2016 are missing, so history looks slightly better than it was.",
            "period": "Dec 2016 to Oct 2026 was mostly a strong decade for stocks with low rates until 2022; this favours higher-risk portfolios.",
            "statement": STATEMENT}
