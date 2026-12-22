"""Tax provider of the back-test (B52, 20 Nov 2026): the team's tax engine v2 (branch tax-engine-v2-latest, folder
annual_tax_engine/), the same engine the retirement projection calls every projected year. Every tax figure of a run
comes from here: the tax of each simulated year's portfolio events, the end-of-window sale, the tax-deferred withdrawal.

What v2 computes (incremental tax = tax(household income + portfolio events) - tax(household income alone)):
  * federal regular tax (rate schedules, preferential rates, the 2025 law's senior deduction for age 65+), NIIT,
    the taxable part of Social Security, capital-loss netting, the yearly limit and the carryover by character;
  * residence-state income tax, with each state's own rules from the final tax data.
What does NOT come from v2 (said on every result, field tax_source):
  * state tax where v2 has no schedule or the state starts from its own income figure (AL, AR, MA, MI, MS, NJ, PA, UT,
    and married-separate / head-of-household in some states; for 65+ households also states with no age-65 allowance in
    v2's data, e.g. AZ, CT, HI, KY, LA, NY, WV): the transition engine's state model, flagged per state;
  * the 10% additional tax on withdrawals before 59.5: a flat 10% of the early amount (the same law, one line);
  * a whole year v2 refuses (needs_input) or an absent v2: the transition engine's tax model for that year, flagged.
 (RE-161): the part of Social Security that the federal return taxes is subtracted from the state base only where the project's data says the state exempts it (the final tax table of the tax engine's own folder, read with
state_social_security.py, a byte for byte copy of the retirement engine's module);  subtracted it in every state. BT_STATE_SOCIAL_SECURITY=always gives the  behaviour back.
The household's income, deduction and benefit come from the household record; NIIT bases (MAGI, investment income) are
built here, as v2's interface asks the caller to establish them.

Where v2 is looked for (first found wins): BT_TAX_ENGINE, external/tax_engine/ (tools/setup_tax_check.py, git-ignored),
the repo root after the merge (annual_tax_engine/), then a folder next to the engines or the repo clone.
"""
from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path

from . import state_social_security as sss          # RE-161: the project's Social Security rule of each state
from . import te

COMMIT = "56fcc06"
_HERE = Path(__file__).resolve()
CANDIDATES = [Path(p) for p in [os.environ.get("BT_TAX_ENGINE")] if p] + [
    _HERE.parents[1] / "external" / "tax_engine" / "annual_tax_engine",     # tools/setup_tax_check.py (branch tax-engine-v2-latest)
    _HERE.parents[2] / "annual_tax_engine",                                # repo root, once the tax engine branch is merged in
    _HERE.parents[2] / "_tax_engine_v2" / "annual_tax_engine",             # a folder next to the engines
    _HERE.parents[3] / "_tax_engine_v2" / "annual_tax_engine",             # a folder next to the repo clone
    _HERE.parents[2] / "retirement_engine" / "tax_engine"]                 # 30 Nov 2026: the copy shipped beside it in the comparison bundle (the one the stack uses)
ROOT = next((p for p in CANDIDATES if (p / "annual_tax" / "engine.py").exists()), CANDIDATES[0])
_SRC = ROOT.parent / "SOURCE.txt"
if _SRC.exists():                                                        # a copy made by setup_tax_check: report the commit it came from
    COMMIT = _SRC.read_text(encoding="utf-8").split()[-1]
TOL = 1.00            # dollars a component may differ and still "agree" (diagnostic comparison only)
_E = {}
STATE_SS = os.environ.get("BT_STATE_SOCIAL_SECURITY", "data")    #  (RE-161): "data" = the final tax table decides per state; "always" =, the federally taxed Social Security is subtracted in every state
if STATE_SS not in ("data", "always"):
    raise ValueError("BT_STATE_SOCIAL_SECURITY must be 'data' or 'always', not %r" % (STATE_SS,))
_SS_INFO = {}
STATE_RX = os.environ.get("BT_STATE_RETIREMENT_EXCLUSION", "on")      #  (21 Nov 2026): "on" = the state's exclusion of pension and retirement income (typed streams of the baseline, tax engine) is subtracted; "off" = 
AGE_SPLIT = os.environ.get("BT_STATE_AGE65_SPLIT", "on")      #  (RE-160): "on" = the state calculator is told how many of the aged-or-blind conditions are age 65 (blindness is not known here, so 0); "off" = 
if AGE_SPLIT not in ("on", "off"):
    raise ValueError("BT_STATE_AGE65_SPLIT must be 'on' or 'off', not %r" % (AGE_SPLIT,))


def rule_table_present():
    """: True when the final tax table the Social Security rule is read from holds the rules added on 20 Nov 2026 (North Dakota is one of them), False for an older table: ND NE WV MO WA MT NM CO CT MN are then 'not_in_data' (nothing subtracted)."""
    if not _SS_INFO:
        sss.use_table(ROOT / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv")
    return "ND" in sss.data_rows()


def ss_info(e, state):
    """the state's Social Security rule (state_social_security.treatment) from the tax engine's own copy of the final table and the engine's state record; looked up once per state"""
    if state not in _SS_INFO:
        if not _SS_INFO:
            sss.use_table(ROOT / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv")
        rule = e.state_rules().rules.get(state)
        _SS_INFO[state] = sss.treatment(state, getattr(rule, "provisions", ()) if rule is not None else ())
    return _SS_INFO[state]


def _note_ss(b, outcome):
    row = STATS["state_ss"].setdefault("%s/%s" % (b.state, b.fs), {})
    row[outcome] = row.get(outcome, 0) + 1


def engine():
    """-> ((AnnualTaxEngine, state coverage, taxable_social_security), None) or (None, reason)"""
    if "e" in _E:
        return _E["e"]
    if not (ROOT / "annual_tax" / "engine.py").exists():
        _E["e"] = (None, f"tax engine v2 not found at {ROOT} (run tools/setup_tax_check.py or set BT_TAX_ENGINE)")
        return _E["e"]
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from annual_tax.engine import AnnualTaxEngine
        from annual_tax.social_security import taxable_social_security
        from annual_tax import fast_path
        fast_path.enable()          # v2's own memo of repeated rule lookups (equal answers: v2's test_fast_path_equivalence);
                                    # without it the senior deduction rescans all 34,000 rows on every call. Safe here: the
                                    # back-test never edits v2's rows.
        e = AnnualTaxEngine()
        cov = e.state_coverage_v1()["jurisdictions"]
        if STATE_SS == "data" and not (ROOT / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv").exists():
            raise FileNotFoundError("the final tax table is not in the tax engine's folder (needed for the state Social Security rule; BT_STATE_SOCIAL_SECURITY=always gives the V2 behaviour)")
        _E["e"] = ((e, cov, taxable_social_security), None)
    except Exception as ex:  # an engine that cannot load is reported, and the run falls back (flagged)
        _E["e"] = (None, f"tax engine v2 failed to load: {type(ex).__name__}: {ex}")
    return _E["e"]


def _m(x):
    return f"{Decimal(repr(round(float(x), 2))):f}"


def _fed_facts(e, fs, noncap, qd, st, lt, carry, deduction, n65, magi_extra_nii, nii, senior):
    ev = []
    if st:
        ev.append({"event_id": "st", "scope_id": "r", "owner_id": "o", "account_id": "a", "date": "2026-06-30", "character": "short_term",
                   "adjusted_gain": _m(st), "source_id": "backtest"})
    if lt:
        ev.append({"event_id": "lt", "scope_id": "r", "owner_id": "o", "account_id": "a", "date": "2026-06-30", "character": "long_term",
                   "adjusted_gain": _m(lt), "source_id": "backtest"})
    ded = {"method": "standard_detailed", "eligible": True, "itemized_amount": None, "source_id": "household",
           "standard_details": {"dependent": False, "earned_income": None, "eligible_age_blind_count": n65,
                                "spouse_itemizes": False if fs == "mfs" else None}}
    if deduction is not None:
        ded = {"method": "itemized", "eligible": True, "itemized_amount": _m(deduction), "source_id": "household"}
    if senior:
        ded["senior_details"] = {"qualified_count": min(n65, 2 if fs == "mfj" else 1), "eligibility_established": True}
    return {"schema_version": "annual_federal_facts", "event_year": 2026, "selected_policy_id": e.policy.selected_federal_bundle.identity,
            "return_scope_id": "r", "filing_status": fs,
            "coverage": {"start_date": "2026-01-01", "end_date": "2026-12-31", "owners": ["o"], "accounts": ["a"], "income_sources": ["household", "portfolio"],
                         "complete": True, "source_id": "backtest"},
            "wash_status": {"final": True, "pending": False, "coverage_start": "2025-11-01", "coverage_end": "2027-02-28", "source_id": "backtest"},
            "capital_events": ev,
            "prior_carryovers": {"short": _m(carry[0]), "long": _m(carry[1]), "source_id": "backtest"},
            "income": {"noncapital_income": _m(noncap), "adjustments": "0", "qualified_dividends": _m(qd), "scope_supported": True, "source_id": "household"},
            "deduction": ded,
            "tax_computation": {"rate_schedule_applicable": True, "worksheet_applicable": True, "source_id": "backtest"},
            "niit": {"applicability": "applies", "magi": _m(magi_extra_nii), "investment_income": _m(nii), "source_id": "backtest"},
            "credits": {"nonrefundable_eligible": "0", "source_id": "backtest"},
            "other_taxes": {"pre_credit": "0", "post_credit_excluding_niit": "0", "complete": True, "source_id": "backtest"}}


def household_tax(b, ev=None, extra_ordinary=0.0, extra_nii=0.0, carry=(0.0, 0.0), senior=False):
    """v2's federal regular tax, NIIT and state tax for household b with portfolio events ev.
    -> {federal, niit, state, state_status, issues} (floats) or {'status': 'not_run', 'reason'}"""
    got, why = engine()
    if got is None:
        return {"status": "not_run", "reason": why}
    e, cov, tss = got
    ev = ev or {}
    q = max(ev.get("q", 0.0), 0.0)
    o = ev.get("o", 0.0) + extra_ordinary
    st, lt = ev.get("st", 0.0), ev.get("lt", 0.0)
    tp = te.tax_params()
    std_ours = tp.std[b.fs] + tp.const[("additional_standard_deduction_married_filing_jointly" if b.fs in ("mfj", "mfs") else "additional_standard_deduction_single",
                                         "mfj" if b.fs in ("mfj", "mfs") else "single")] * b.n65
    itemized = b.deduction if b.deduction > std_ours + 0.5 else None
    noncap = b.ordinary + o + b.pref + q
    nii_base = b.nii + q + ev.get("o", 0.0) + extra_nii
    net_cap = st + lt - carry[0] - carry[1]
    nii = nii_base + max(0.0, net_cap)
    # pass 1 without Social Security: AGI before benefits; then v2's own taxable-benefits rule
    r1 = e.calculate_annual_federal_v1(_fed_facts(e, b.fs, noncap, b.pref + q, st, lt, carry, itemized, b.n65, 0.0, 0.0, senior))
    issues = list(r1.get("issues") or [])
    agi1 = Decimal(r1["calculation"]["adjusted_gross_income"])
    ssx = Decimal(0)
    if b.ss > 0:
        sres = tss(e.policy, filing_status=b.fs, benefits=Decimal(_m(b.ss)), agi_before=agi1, tax_exempt_interest=Decimal(_m(getattr(b, "tax_exempt", 0.0))),
                   mfs_lived_with_spouse=True if b.fs == "mfs" else None)   # as the fast model: a married couple filing separately lived together (base amount 0)
        if sres["taxable_benefits"] is None:
            return {"status": "needs_input", "reason": "; ".join(sres["issues"])}
        ssx = sres["taxable_benefits"]
    agi = float(agi1 + ssx)
    r = e.calculate_annual_federal_v1(_fed_facts(e, b.fs, noncap + float(ssx), b.pref + q, st, lt, carry, itemized, b.n65, agi, nii, senior))
    c = r["calculation"]
    if r.get("bounded_federal_tax") is None or c.get("regular_tax") is None:
        return {"status": "needs_input", "reason": "; ".join(r.get("issues") or ["federal result unresolved"])}
    cc = (r.get("capital") or {}).get("carryovers") or {}
    out = {"status": "ok", "federal": float(c["regular_tax"]), "niit": float(c.get("niit") or 0), "agi": agi, "taxable_ss": float(ssx),
           "taxable_income": float(c["taxable_income"]), "issues": issues,
           "carry_st": float(cc.get("short_term") or 0), "carry_lt": float(cc.get("long_term") or 0)}
    # state
    rule = cov.get(b.state) or {}
    sp = rule.get("starting_point")
    if not rule.get("has_individual_income_tax", True) or sp is None:
        out.update(state=0.0, state_status="no_income_tax")
        return out
    if sp == "own_tax_base":
        out.update(state=None, state_status="not_auditable: the state starts from its own income figure")
        return out
    if b.fs not in rule.get("filing_statuses_with_schedule", []):
        out.update(state=None, state_status=f"not_auditable: no {b.fs} schedule in the state data")
        return out
    start = float(c["taxable_income"]) if sp == "federal_taxable_income" else agi
    sub_ss, ss_out = ssx, "always"                                    #: the federally taxed Social Security is subtracted in every state
    if STATE_SS == "data":                                            #  (RE-161): where the project's data says so
        n_filers = 2 if b.fs == "mfj" else 1
        n_old = min(int(b.n65), n_filers)                            # the baseline knows how many filers are 65 or over, not their exact ages: each of them counts as 65
        ages = list(getattr(b, "ages", ()) or ()) or [65] * n_old + [0] * (n_filers - n_old)        #: the exact ages when the baseline holds them (the transition engine  does)
        sub_ss, ss_out = sss.decide(ss_info(e, b.state), b.fs, ssx, Decimal(_m(agi)), ages, benefits=Decimal(_m(b.ss)), provisional=agi1 + Decimal('0.5') * Decimal(_m(b.ss)),
                                    first_base=sres["base_amount"] if b.ss > 0 else None,
                                    benefits_by_person=([Decimal(_m(x)) for x in b.ss_people] if getattr(b, "ss_people", None) and len(b.ss_people) == len(ages) else None))      # M-071: Rhode Island by person
    out["state_ss_outcome"] = ss_out
    rx_amt = Decimal(0)                                                #: the state's exclusion of pension and retirement income
    streams = getattr(b, "ret_streams", None)
    pre_tax_draw = max(0.0, extra_ordinary - extra_nii)               #  (21 Nov 2026): tax-deferred money turned into spendable money (yearly draws, liquidation of IRA and 401(k) balances) is an `ira` stream of unknown owner
    if pre_tax_draw > 0:
        streams = {k: dict(d) for k, d in (streams or {}).items()}
        streams.setdefault("ira", {})["household"] = streams.get("ira", {}).get("household", 0.0) + pre_tax_draw
    if STATE_RX == "on" and streams:
        try:
            from annual_tax.state_tax.retirement_exclusion import retirement_exclusion          # the tax engine  beside this one; an older tax engine has no such module
        except ImportError:
            retirement_exclusion = None
            STATS.setdefault("state_rx_unavailable", 0)
            STATS["state_rx_unavailable"] += 1
        if retirement_exclusion is not None:
            rx = retirement_exclusion(b.state, b.fs, [{"age": a} for a in (getattr(b, "ages", ()) or ())],
                                      {k: {o: str(v) for o, v in d.items()} for k, d in streams.items()}, Decimal(_m(agi)), ss_gross=Decimal(_m(b.ss)), ss_subtracted=Decimal(str(sub_ss)), statements=tuple(getattr(b, "statements", ()) or ()))      # M-071: the pension statement of the client
            rx_amt = rx["amount"]
            out["state_retirement_exclusion"] = float(rx_amt)
    _note_ss(b, ss_out)
    sf = {"schema_version": "state_resident_facts_v1", "state": b.state, "filing_status": b.fs, "starting_income": _m(start), "federal_agi": _m(agi),
          "additions": "0", "subtractions": _m(max(0.0, min(float(sub_ss) + float(rx_amt) + float(getattr(b, "state_exempt", 0.0)), start))), "deduction_method": "standard", "itemized_deduction": "0",
          "personal_exemptions": 2 if b.fs == "mfj" else 1, "dependent_exemptions": int(b.dependents), "age65_or_blind_count": int(b.n65),
          "federal_income_tax_paid": _m(float(c["regular_tax"])), "allowed_nonrefundable_credits": "0", "full_year_resident": True,
          "eligibility_established": True, "adjustments_complete": True, "credits_complete": True, "source_id": "backtest"}
    if rx_amt > 0:
        sf["retirement_deduction_claimed"] = _m(float(rx_amt))
    if b.state == "UT":                                                #  (21 Nov 2026, M-069): Utah has no deduction; its relief is credits (the tax engine  special rule); an older tax engine refuses the keys: not_auditable
        ages_ut = list(getattr(b, "ages", ()) or ())
        mil = sum(((streams or {}).get("military_pension") or {}).values())
        sf["state_special_rules"] = True
        sf["utah_credit_facts"] = {"federal_deduction": _m(float(c.get("deduction") or 0.0)), "taxable_social_security": _m(float(ssx)), "retirement_credit_people": sum(1 for a in ages_ut if 2026 - int(a) <= 1952),
                                   "military_retirement": _m(mil), "tax_exempt_interest": _m(getattr(b, "tax_exempt", 0.0)), "state_tax_in_itemized": "0"}
    if AGE_SPLIT == "on" and int(b.n65):                              #  (RE-160): the calculator's own senior rules (AZ KY MT OH SC WV) work only when it is told the split
        sf.update(age65_count=int(b.n65), blind_count=0)
    if b.state == "MI":                                                #  (22 Nov 2026, M-070): Michigan has no standard deduction (the tax engine  special rule); an older tax engine refuses the key: not_auditable
        sf["state_special_rules"] = True
    try:
        s = e.calculate_state_resident_v1(sf)
    except ValueError as ex:
        if "claim it once" not in str(ex):
            out.update(state=None, state_status=f"not_auditable: {ex}")
            return out
        sf["personal_exemptions"] = 1                    # this state grants one allowance per return, covering both spouses
        s = e.calculate_state_resident_v1(sf)
    amt = s.get("income_tax_after_credits")
    if amt is None:
        out.update(state=None, state_status="not_auditable: " + ", ".join(str(i) for i in (s.get("issues") or ["refused"]))[:200])
    else:
        out.update(state=float(amt), state_status="ok")
    return out


# ---------------------------------------------------------------------- the provider (B52)
STATS = {}
_CACHE, _ALONE = {}, {}


def reset_stats():
    STATS.clear()
    STATS.update({"v2": 0, "fast_whole_year": 0, "year_fallbacks": {}, "state_fallbacks": {}, "state_ss": {}})


reset_stats()


def _hkey(b):
    return (b.fs, b.state, round(b.age, 2), round(b.ordinary, 2), round(b.pref, 2), round(b.nii, 2), round(b.deduction, 2), round(b.ss, 2),
            int(b.dependents), int(b.n65), tuple(sorted((k, o, round(v, 2)) for k, d in (getattr(b, "ret_streams", None) or {}).items() for o, v in d.items())), tuple(getattr(b, "ages", ()) or ()), tuple(getattr(b, "ss_people", ()) or ()), tuple(getattr(b, "statements", ()) or ()), round(float(getattr(b, "state_exempt", 0.0)), 2), round(float(getattr(b, "tax_exempt", 0.0)), 2))


def provider_tax(b, ev, early, extra_ordinary, extra_ordinary_nii, carry_in, fast):
    """v2's incremental tax in the back-test's format: dict total, federal, state, niit, penalty, carry_st, carry_lt,
    carryover, flag, source. `fast` = the transition engine model (same signature), used only where v2 cannot answer."""
    ev = ev or {}
    key = (_hkey(b),) + tuple(round(float(ev.get(k, 0.0)), 2) for k in ("q", "o", "st", "lt")) + tuple(
        round(float(x), 2) for x in (early, extra_ordinary, extra_ordinary_nii, carry_in[0], carry_in[1]))
    hit = _CACHE.get(key)
    if hit is not None:
        _count(hit, b)
        return dict(hit)
    hk = key[0]
    if hk not in _ALONE:
        _ALONE[hk] = household_tax(b, None, senior=True)
    alone = _ALONE[hk]
    with_ = household_tax(b, ev, extra_ordinary, extra_ordinary_nii, tuple(carry_in), senior=True) if alone.get("status") == "ok" else alone
    if alone.get("status") != "ok" or with_.get("status") != "ok":
        r = dict(fast(b, ev, early=early, extra_ordinary=extra_ordinary, extra_ordinary_nii=extra_ordinary_nii, carry_in=carry_in))
        r["source"] = {"federal": "fast", "state": "fast", "reason": str(with_.get("reason") or alone.get("reason") or "unknown")[:200]}
    else:
        fed, niit = with_["federal"] - alone["federal"], with_["niit"] - alone["niit"]
        pen = te.tax_params().early_rate * early
        flag = None
        if with_["state"] is not None and alone["state"] is not None:
            stt, s_src = with_["state"] - alone["state"], {"state": "v2"}
        else:
            f = fast(b, ev, early=early, extra_ordinary=extra_ordinary, extra_ordinary_nii=extra_ordinary_nii, carry_in=carry_in)
            stt, flag = f["state"], f.get("flag")
            why = (with_ if with_["state"] is None else alone)["state_status"]
            s_src = {"state": "fast", "state_reason": why.split(": ", 1)[-1][:120]}
        r = {"total": fed + niit + stt + pen, "federal": fed, "state": stt, "niit": niit, "penalty": pen,
             "carry_st": with_["carry_st"], "carry_lt": with_["carry_lt"], "carryover": with_["carry_st"] + with_["carry_lt"], "flag": flag,
             "source": dict(federal="v2", **s_src)}
    if len(_CACHE) > 200_000:
        _CACHE.clear()
    _CACHE[key] = r
    _count(r, b)
    return dict(r)


def _count(r, b):
    src = r["source"]
    if src["federal"] == "v2":
        STATS["v2"] += 1
        if src["state"] == "fast":
            STATS["state_fallbacks"][f"{b.state}/{b.fs}"] = src.get("state_reason")
    else:
        STATS["fast_whole_year"] += 1
        why = src.get("reason") or "unknown"
        STATS["year_fallbacks"][why] = STATS["year_fallbacks"].get(why, 0) + 1


def source_report(provider):
    """-> the tax_source block of a result (what computed this run's tax)"""
    if provider == "fast":
        return {"provider": "transition engine tax model (setting tax_provider = 'fast')", "commit": None,
                "note": "the team's tax engine v2 was not used for this run, by request"}
    got, why = engine()
    out = {"provider": "team tax engine v2 (branch tax-engine-v2-latest), Route B: the year's facts stated by the back-test",
           "commit": COMMIT, "calculations_by_v2": STATS["v2"], "calculations_by_fallback_model": STATS["fast_whole_year"],
           "whole_year_fallback_reasons": dict(STATS["year_fallbacks"]),
           "state_tax_by_fallback_model": dict(STATS["state_fallbacks"]),
           "from_elsewhere": ["the 10% additional tax on withdrawals before 59.5: a flat 10% of the early amount",
                              "state tax where v2 has no schedule for the state and filing status (listed in state_tax_by_fallback_model): the transition engine's state model"],
           "law": "2026 law in every simulated year, including the 2025 law's senior deduction (age 65+); today's household every year",
           "state_social_security": {"mode": STATE_SS,
                                    "rule_table_of_20_nov_2026_or_newer": (rule_table_present() if (STATE_SS == "data" and got is not None) else None),
                                    "age65_split_to_the_state_calculator": AGE_SPLIT,
                                    "rule": ("V3 (RE-161): subtracted only where the final tax table says the state exempts it; an income-limit or age rule applies as the table states it; a rule that needs a worksheet or a phase-out is flagged and nothing is subtracted"
                                             if STATE_SS == "data" else "V2: the federally taxed Social Security is subtracted in every state"),
                                    "calculations_by_state_and_outcome": {k: dict(v) for k, v in sorted(STATS["state_ss"].items())}}}
    if got is None:
        out.update(provider="transition engine tax model (FALLBACK: tax engine v2 not available)", commit=None, reason=why)
    return out


# ---------------------------------------------------------------------- diagnostic: the fallback model against v2
def incremental(b, ev, extra_ordinary=0.0, extra_nii=0.0, carry=(0.0, 0.0), senior=False):
    """v2's raw incremental tax by component (used by the diagnostic and tools/audit_tax_sweep.py)"""
    with_ = household_tax(b, ev, extra_ordinary, extra_nii, carry, senior)
    if with_.get("status") != "ok":
        return with_
    alone = household_tax(b, None, senior=senior)
    if alone.get("status") != "ok":
        return alone
    out = {"status": "ok", "federal": with_["federal"] - alone["federal"], "niit": with_["niit"] - alone["niit"],
           "state_status": with_["state_status"], "carry_st": with_["carry_st"], "carry_lt": with_["carry_lt"]}
    out["state"] = (with_["state"] - alone["state"]) if None not in (with_["state"], alone["state"]) else None
    return out


def _cmp(label, ours, theirs):
    """one item -> row with the component differences (ours = the fallback model, v2 = the provider)"""
    row = {"item": label, "fallback_model": {k: round(ours[k], 2) for k in ("federal", "niit", "state")}}
    if theirs.get("status") != "ok":
        row.update(status=theirs.get("status"), reason=theirs.get("reason"))
        return row
    th = {"federal": round(theirs["federal"], 2), "niit": round(theirs["niit"], 2), "state": None if theirs["state"] is None else round(theirs["state"], 2)}
    row["v2"] = th
    d = {k: (None if th[k] is None else round(ours[k] - th[k], 2)) for k in th}
    row["difference"] = d
    row["state_status"] = theirs["state_status"]
    known = [abs(v) for v in d.values() if v is not None]
    row["status"] = "agree" if all(v <= TOL for v in known) else "differs"
    return row


def compare_fallback(book, sim_result, fast):
    """settings.tax_fallback_check: the fallback model against v2 on this run's tax years (like for like, without the
    senior deduction, which the fallback model leaves out). Shows how far the fallback could be where it is used."""
    got, why = engine()
    if got is None:
        return {"status": "not_run", "reason": why, "commit": COMMIT}
    b = book.baseline
    rows = []
    for y in sim_result.tax_detail.get("years", []):
        e = {k: y["events"].get(k, 0.0) for k in ("q", "o", "st", "lt")}
        carry = tuple(y["events"].get("carry_in", (0.0, 0.0)))
        rows.append(_cmp(f"year ending month {y['month'] + 1}", fast(b, e, carry_in=carry), incremental(b, e, carry=carry)))
    ok = [r for r in rows if r.get("status") in ("agree", "differs")]
    by_comp = {}
    for k in ("federal", "niit", "state"):
        d = [r["difference"][k] for r in ok if r["difference"][k] is not None]
        by_comp[k] = {"checked": len(d), "agree": sum(abs(x) <= TOL for x in d), "differs": sum(abs(x) > TOL for x in d), "not_checked": len(rows) - len(d)}
    return {"status": "ok", "commit": COMMIT, "items": len(rows), "by_component": by_comp, "tolerance_per_component": TOL,
            "max_abs_difference": {k: max([abs(r["difference"][k]) for r in ok if r["difference"][k] is not None], default=None) for k in ("federal", "niit", "state")},
            "rows": rows, "note": "diagnostic only: the run's tax came from v2; this shows the fallback model's distance from it"}
