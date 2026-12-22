""" (29 Nov 2026): the exit terms of a CI annuity contract, in ONE place (the full surrender in model.py, the 1035 exchange in moves.py and the target ranking in engine.py all call it).

With the synthetic annuity package (synth_link) the following are added to 's rules; without it the answer is exactly 's:
  T1  a contract whose own surrender schedule is missing (or `none` on a deferred annuity) gets the DEFAULT BY CONTRACT TYPE (variable 7 years, FIA 10, RILA 6, fixed as D109) instead of the highest fixed-MVA rate for every type;
  T2  bonus recapture is COUNTED as an exit cost (the share of the purchase bonus the insurer takes back, by contract year), not only flagged;
  T3  the value of a forfeited income rider is REPORTED next to the cost (never added to it, D68), `given_up`;
  T4  the market value adjustment is COUNTED from the package's Treasury curve history (a positive MVA is limited to the surrender charge) instead of $0 with a range flag (this reverses D110);
  T8  the free-withdrawal share the CI does not state is read from the package, so the two stay in step.
Every number from the package is labelled synthetic in its flag. The CI's own terms always win."""
import datetime as dt
from . import synth_link
from .costs import FLAG_SEP, split_flags

OLD_DEFAULT_PREFIXES = ("assumed:surrender schedule", "assumed:the CI records exit terms", "assumed:anchor date missing", "assumed:surrender schedule and end date",
                        "band:exit terms incomplete")


def terms(cost, cfg, acct, h, fa, val, persona):
    """-> dict(rate, free, flags, bonus_frac, mva_factor, given_up, synthetic). `free` stays None when the CI does not state it (the caller applies the engine's R4 default and band)."""
    rate, rflag = cost.exit_rate(h["exit_terms"], val, cfg.scenario, deferred_annuity=True)
    free = h["exit_terms"].get("free_withdrawal_pct")
    out = {"rate": rate, "free": free, "flags": split_flags(rflag), "bonus_frac": 0.0, "mva_factor": 0.0, "given_up": None, "synthetic": False, "free_from_package": False, "interim_credit": None}
    if not (getattr(cfg, "annuity_synth", True) and synth_link.available()):
        return out
    try:
        cc = synth_link.complete(acct, h, val, persona, cfg.scenario)
    except Exception as e:                                                            # never break a price: fall back to  and say so
        out["flags"].append("assumed:the synthetic annuity package could not complete this contract (%s: %s); the engine's own V11 defaults are used" % (type(e).__name__, str(e)[:120]))
        return out
    out["synthetic"] = True
    src = cc.get("sources") or {}
    # ---- T1 default schedule by contract type, only where the CI's own schedule is missing
    if str(src.get("schedule", "")).startswith("synthetic"):
        r = cc["surrender_rate"]
        out["rate"] = float(r[cfg.scenario])
        out["flags"] = [f for f in out["flags"] if not f.startswith(OLD_DEFAULT_PREFIXES)]
        out["flags"] += ["assumed:%s [%s]; rate %.1f%% of the amount above the free share (%s)" % (f[len("assumed:"):].strip() if f.startswith("assumed:") else f, synth_link.LABEL, 100 * out["rate"], cc.get("annuity_type")) for f in (cc.get("flags") or [])[:2]]
        out["flags"].append("band:exit terms missing, type default (%s): favours %.0f%% / base %.0f%% / against %.0f%% of the amount above the free share" % (cc.get("annuity_type"), 100 * r["favours"], 100 * r["base"], 100 * r["against"]))
    # ---- T8 free-withdrawal share the CI does not state: the package's bands (favours 10% / base 0% / against 0%) are the engine's own (R4), so nothing is overridden
    # ---- T2 bonus recapture: a fraction of the premium, by contract year
    bf = cc.get("bonus_recapture_share_of_premium")
    if bf:
        out["bonus_frac"] = float(bf)
    # ---- T4 market value adjustment
    m = cc.get("mva")
    if m and m.get("factor") is not None and h["exit_terms"].get("market_value_adjustment") is not False:
        f = float(m["factor"])
        if f > 0:
            f = min(f, out["rate"])                                                       # a positive adjustment is limited to the surrender charge OF THIS BAND (0% in the favours band for a defaulted schedule)
        out["mva_factor"] = f
        out["flags"].append("assumed:market value adjustment %+.2f%% of the amount above the free share, from the %s Treasury curve history (issue %s, %.1f years left); a positive adjustment is limited to the surrender charge"
                            % (100 * f, synth_link.LABEL, str(fa.get("issue_date"))[:10], m.get("remaining_years") or 0.0))
    # ---- T5 interim value of a RILA inside its term: the package has no formula; the exit is priced by schedule, MVA and bonus only (stated limit)
    if cc.get("annuity_type") in ("index_linked", "fixed_indexed"):           #: what the index has earned since the term started (None when the data or the term is missing)
        try:
            out["interim_credit"] = accrued_credit(cc, fa, val)
        except Exception:                                                     # never break a price for a side figure
            out["interim_credit"] = None
    if cc.get("annuity_type") == "index_linked":
        out["flags"].append("range:the interim value of a RILA inside its crediting term (index performance since the term start, buffer effect) is NOT priced: the exit uses the schedule, MVA and bonus only [%s]" % synth_link.LABEL)
    # ---- T3 forfeited rider: a value given up, reported beside the cost
    rd = cc.get("rider")
    if rd:
        out["given_up"] = {"holding_id": h["holding_id"], "what": "income rider / guaranteed lifetime withdrawal benefit", "value": rd.get("forfeit"), "low": rd.get("forfeit_low"), "high": rd.get("forfeit_high"),
                           "annual_income": rd.get("annual_income"), "source": src.get("rider"), "label": synth_link.LABEL}
    return out


def accrued_credit(cc, fa, val):
    """ (1 Dec 2026): the index move since the start of the CURRENT crediting term and the credit the contract's own terms would give for it if the term ended today.
    Term start = the latest issue-date anniversary that is a multiple of the term length; the index level is the package's price series (price return, no dividends, as the crediting is).
    -> {term_start, term_years, elapsed_years, index_return, credit} or None (no issue date, no terms, the term starts today, or the series does not cover the dates)."""
    it = cc.get("index_terms") or {}
    st = it.get("strategy") or {}
    years = int(st.get("term_years") or 0)
    issue = str(fa.get("issue_date") or "")[:10]
    if not (years > 0 and issue):
        return None
    vd, d0 = dt.date.fromisoformat(str(val)[:10]), dt.date.fromisoformat(issue)
    if vd <= d0:
        return None
    k = (vd.year - d0.year) // years
    start = dt.date(d0.year + k * years, d0.month, min(d0.day, 28))
    while start > vd:
        k -= 1
        start = dt.date(d0.year + k * years, d0.month, min(d0.day, 28))
    if start >= vd:
        return None
    sy = synth_link.synth()
    mk = sy.indexed.mk
    last = dt.date.fromisoformat(mk.index_dates[-1])
    if start.isoformat() < mk.index_dates[0] or (vd - last).days > 10:           # the series may end a few days before the valuation date (the last close is used); a longer gap: not computed
        return None
    _, a = mk.index_level(start)
    _, b = mk.index_level(vd)
    R = b / a - 1.0
    return {"term_start": start.isoformat(), "term_years": years, "elapsed_years": round((vd - start).days / 365.25, 3), "index_return": R, "credit": float(sy.indexed.credit(R, it))}
