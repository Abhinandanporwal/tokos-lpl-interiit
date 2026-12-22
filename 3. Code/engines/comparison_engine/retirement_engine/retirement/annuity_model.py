"""How a deferred annuity contract grows on a simulated path (retirement_engine_V16, 30 Nov 2026).

Before: a fixed annuity grew at its stated crediting rate (or its guaranteed minimum), an indexed annuity at its guaranteed
minimum only (locked), a variable annuity with its sub-account classes but without the contract's own charges.
 uses the synthetic annuity package (annuity_synth, via synth_link) for what the client record does not state; the client's
own term always wins. Without the package every contract behaves exactly as before (this module returns None).

  fixed          the stated crediting_rate while its guarantee period runs; afterwards (or when no rate is stated) the package's
                 renewal rate (market-based, never below the guaranteed minimum). Nominal rate, deflated by the path's inflation.
  fixed_indexed  each contract year the index (us_large_cap path, price only: total return less the dividend yield the package
  index_linked   used to solve the terms) is compounded month by month; at the 12th month the contract is credited with
                 credit(R) = the stated or package-solved cap / participation / spread / buffer / floor rule. Between credits the
                 contract value is level in dollars (so it loses inflation in real terms) - exactly how these contracts work.
  variable       sub-accounts keep growing with their own classes (and the per-fund layer); the contract charges
                 (mortality and expense + administration + rider fee, the client's stated charges first) are taken monthly.
  income types   unchanged (they pay income, they do not grow).
"""
from __future__ import annotations

import hashlib
import json

from . import synth_link as _sl

INDEX_CLASS = "us_large_cap"
VA_DEFAULT_CLASS = "balanced_target_date"
MAX_FIXED_RATE = 0.15        # no fixed annuity credits 15% a year; a higher stated figure is a data error (e.g. 4 meaning 4%)     # the package default VA allocation is a moderate (balanced) blend
_CACHE = {}


def terms_for(acc_raw, h_raw, valuation_date, persona):
    """The completed contract (package), cached per (account, holding, valuation date); None without the package."""
    if not _sl.available():
        return None
    key = hashlib.sha256(json.dumps([acc_raw.get("account_facts"), h_raw, str(valuation_date), (persona or {}).get("household")], sort_keys=True, default=str).encode()).hexdigest()   # by content, not by id
    if key not in _CACHE:
        try:
            _CACHE[key] = _sl.complete(acc_raw, h_raw, str(valuation_date), persona)
        except Exception as e:                                       # a contract the package cannot read keeps the old behaviour
            _CACHE[key] = {"error": "%s: %s" % (type(e).__name__, str(e)[:160])}
    t = _CACHE[key]
    return None if (t is None or "error" in t) else t


def _rider_fee(ann):
    ch = (ann or {}).get("annual_charges") or {}
    return float(ch.get("rider") or 0.0)


def growth(acc, h, returns, infl, frac, ctx, step):
    """Real return of one annuity holding for one period, or None when this module does not decide (old rule applies)."""
    ann, t = acc.get("annuity"), h.get("synth")
    if ann is None or t is None:
        return None
    typ = ann.get("annuity_type")
    month = frac != 1.0
    defl = (1.0 / (1.0 + infl)) ** frac                               # a level dollar loses this much in real terms over the period
    if typ == "fixed":
        rate = t.get("crediting_rate")
        try:
            rate = float(rate)
        except (TypeError, ValueError):
            return None
        if not (0.0 <= rate <= MAX_FIXED_RATE):                       # a fixed contract never credits below 0; an absurd rate is a data error: old rule
            ctx["flags"].add("fixed annuity %s: crediting rate %r outside 0 to %.0f%%, ignored" % (acc["id"], rate, 100 * MAX_FIXED_RATE))
            return None
        ctx["flags"].add("fixed annuity %s: crediting rate from %s (%s)" % (acc["id"], (t.get("sources") or {}).get("crediting_rate", "client record"), _sl.LABEL))
        return (1.0 + rate) ** frac * defl - 1.0
    if typ in ("fixed_indexed", "index_linked"):
        terms = t.get("index_terms")
        if not terms or not isinstance(terms.get("strategy"), dict) or INDEX_CLASS not in returns:
            return None                                               # no usable terms: the old rule (the guaranteed minimum)
        q = float(terms.get("dividend_yield") or 0.0)
        r_nom_price = (1.0 + returns[INDEX_CLASS]) * (1.0 + infl) ** frac * (1.0 - q) ** frac - 1.0
        st = h.setdefault("_index_year", {"level": 1.0})
        if not month:                                                 # a whole-year step: credit once
            c = _credit(terms, r_nom_price)
            ctx["flags"].add("indexed annuity %s: yearly credit %s on the simulated index (%s)" % (acc["id"], _describe(terms), _sl.LABEL))
            return (1.0 + c) * defl - 1.0
        st["level"] *= 1.0 + r_nom_price
        if step % 12 == 11:                                            # the contract anniversary (each projected year)
            c = _credit(terms, st["level"] - 1.0)
            st["level"] = 1.0
            ctx["flags"].add("indexed annuity %s: yearly credit %s on the simulated index (%s)" % (acc["id"], _describe(terms), _sl.LABEL))
            return (1.0 + c) * defl - 1.0
        return defl - 1.0
    if typ == "variable":
        if ann.get("crediting_rate") is not None:                     # the client's own stated rate wins ( rule)
            return None
        fees = t.get("va_fees") or {}
        drag = float(fees.get("mortality_and_expense") or 0.0) + float(fees.get("administrative") or 0.0) + _rider_fee(ann)
        if h["cls"] not in returns:                                    # sub-accounts not stated (class 'annuity'): the package's default moderate allocation,
            if VA_DEFAULT_CLASS not in returns:                        # grown as the balanced class, less every contract charge including the sub-account fee
                return None
            ctx["flags"].add("variable annuity %s: sub-accounts unknown, grown as %s less %.2f%% a year of charges (%s)" % (acc["id"], VA_DEFAULT_CLASS, 100 * (drag + float(fees.get("subaccount") or 0.0)), _sl.LABEL))
            return returns[VA_DEFAULT_CLASS] - (drag + float(fees.get("subaccount") or 0.0)) * frac
        ctx["flags"].add("variable annuity %s: contract charges %.2f%% a year taken (M&E, administration, rider; %s)" % (acc["id"], 100 * drag, _sl.LABEL))
        return ("drag", drag)
    return None


def _credit(terms, R):
    """the contract's credit for an index return R; 0 (the floor of every FIA, a RILA's own floor applies inside credit) if the terms cannot be read"""
    from annuity_synth.indexed import IndexCrediting          # the package is on sys.path once synth_link has loaded it
    try:
        c = float(IndexCrediting.credit(R, terms))
    except (KeyError, TypeError, ValueError):
        return 0.0
    return c if c == c else 0.0                                   # NaN guard


def _describe(terms):
    s = terms.get("strategy") or {}
    parts = ["(%s)" % s.get("method", "?")]
    if terms.get("cap") is not None:
        parts.append("cap %.1f%%" % (100 * terms["cap"]))
    if terms.get("participation") not in (None, 1.0):
        parts.append("participation %.0f%%" % (100 * terms["participation"]))
    if s.get("buffer"):
        parts.append("buffer %.0f%%" % (100 * s["buffer"]))
    return " ".join(parts)
