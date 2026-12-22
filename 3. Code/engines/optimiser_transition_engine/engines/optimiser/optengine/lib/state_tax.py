"""One state + local income-tax calculator for all 51 jurisdictions, shared by M4 (scalar) and M6 (NumPy arrays).

Rules are data, not code: reference/state_rules/rules/<ST>.json, compiled by tools/build_state_rules.py from
TAX_DATA_STANDARD and official state sources (user decision, 13 Nov 2026). Nothing here names a state.

Inputs are dollars for one tax year (scalars or equal-length arrays). Federal amounts (taxable Social Security,
AGI, deduction, income tax) come from the federal calculation, because most states start from federal AGI.

Simplifications (written into every result through `NOT_MODELLED_STATE`):
  * retirement income is not split between spouses: the household exclusion is the sum of each eligible person's
    cap, limited to the household's covered income;
  * itemised deductions, state AMT, most credits other than personal/age/retirement credits, and part-year rules
    are not modelled; income-tested amounts use federal AGI as the income test.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ._paths import STATE_RULES_DIR as RULES_DIR   # noqa: E402  optengine: package data (copied from v4.3 reference/)
FS_MAP = {"single": "single", "mfs": "single", "hoh": "hoh", "mfj": "mfj", "qss": "mfj",
          "married_joint": "mfj", "married_separate": "single", "head_of_household": "hoh", "qualifying_surviving_spouse": "mfj"}
NOT_MODELLED_STATE = ["state itemised deductions", "state AMT", "state credits other than personal/age/retirement",
                      "split of retirement income between spouses (household-level exclusion)"]
INF = 1e18


def load_rule(state: str, rd, rules_dir: str | None = None) -> dict:   # optengine: no module cache; read via rd
    p = Path(rules_dir or RULES_DIR) / f"{state}.json"
    if not p.exists():
        raise FileNotFoundError(f"no compiled state rule for {state}: run tools/build_state_rules.py")
    return json.loads(rd.text(p))


def _fs(fs: str) -> str:
    if fs not in FS_MAP:
        raise ValueError(f"unknown filing status {fs!r}")
    return FS_MAP[fs]


def _by_fs(d: dict | None, fs: str, default=0.0):
    """Value for a filing status from a {'single','mfj'[, 'hoh']} dict; hoh falls back to single."""
    if d is None:
        return default
    if fs in d and d[fs] is not None:
        return d[fs]
    if fs == "hoh" and d.get("single") is not None:
        return d["single"]
    return default


def bracket_tax(x, brackets: list):
    x = np.asarray(x, dtype=float)
    if not brackets:
        return np.zeros_like(x)
    lo = np.array([b[0] for b in brackets], dtype=float)
    rt = np.array([b[1] for b in brackets], dtype=float)
    hi = np.concatenate([lo[1:], [np.inf]])
    return np.sum(np.clip(x[..., None] - lo, 0.0, hi - lo) * rt, axis=-1)


def marginal_rate_at(x, brackets: list):
    x = np.asarray(x, dtype=float)
    if not brackets:
        return np.zeros_like(x)
    lo = np.array([b[0] for b in brackets], dtype=float)
    rt = np.array([b[1] for b in brackets], dtype=float)
    idx = np.clip(np.searchsorted(lo, x, side="right") - 1, 0, len(rt) - 1)
    return rt[idx]


def _phase(amount, agi, start, end):
    """Linear phase-out of `amount` between AGI `start` and `end` (cliff when end ~ start)."""
    if start is None:
        return amount
    span = max(end - start, 1e-6) if end is not None else 1e-6
    return amount * np.clip((end - agi) / span, 0.0, 1.0) if end is not None else amount


def local_default_rate(state: str, base: str, local_rows: pd.DataFrame) -> tuple[float, str]:   #: rows passed in
    """Median resident rate of the state's local jurisdictions in local_facts.csv (population weights are not in the
    data, so the median is used and flagged). Returns (rate, note)."""
    lf = local_rows
    x = lf[lf.jurisdiction.str.upper().str.startswith(f"{state}:") & (lf.value_std != "")]
    pat = {"wages": r"municipal_income_tax_rate$|^resident_rate$|local_income_tax_rate|city_income_tax_rate_resident",
           "state_taxable": r"^county_income_tax_rate$|^resident_rate$|local_income_tax_rate",
           "state_tax": r"school_district_surtax_rate"}[base]
    y = x[x.param.str.contains(pat, regex=True)]
    if y.empty:
        return 0.0, f"{state}: mandatory local tax but no rate data in local_facts.csv; 0 used (flagged)"
    y = y.assign(yr=pd.to_numeric(y.tax_year, errors="coerce"))
    y = y[y.yr == y.yr.max()]
    v = pd.to_numeric(y.value_std, errors="coerce").dropna()
    v = v[(v >= 0) & (v < 0.2)]
    if v.empty:
        return 0.0, f"{state}: local rates unusable; 0 used (flagged)"
    return float(v.median()), (f"{state}: no local jurisdiction named; median of {len(v)} {y.param.iloc[0]} values "
                               f"({int(y.yr.max())}) = {v.median():.4f} applied to {base} (unweighted: population weights not in data)")


def state_tax(rule: dict, fs: str, *, ages=(65.0, None), wages=0.0, interest=0.0, nonqual_div=0.0, qual_div=0.0,
              net_st=0.0, net_lt=0.0, loss_ded=0.0, muni_in=0.0, muni_out=0.0, ira=0.0, pension=0.0, ss_gross=0.0,
              ss_fed_taxable=0.0, fed_agi=None, fed_deduction=0.0, fed_tax=0.0, n_dep=0, local_rate=0.0) -> dict:
    """State and local income tax. Returns arrays: state_tax, local_tax, state_taxable, plus parts for audit."""
    fs = _fs(fs)
    A = lambda v: np.asarray(v, dtype=float)
    wages, interest, nonqual_div, qual_div = A(wages), A(interest), A(nonqual_div), A(qual_div)
    net_st, net_lt, loss_ded, ira, pension = A(net_st), A(net_lt), A(loss_ded), A(ira), A(pension)
    ss_gross, ss_fed_taxable, muni_in, muni_out = A(ss_gross), A(ss_fed_taxable), A(muni_in), A(muni_out)
    shape = np.broadcast(wages, interest, ira, ss_gross, net_lt, pension).shape
    zero = np.zeros(shape)
    agi = A(fed_agi) if fed_agi is not None else (wages + interest + nonqual_div + qual_div + net_st + net_lt - loss_ded
                                                  + ira + pension + ss_fed_taxable)
    people = [a for a in ages if a is not None]
    if not rule.get("income_tax", True):
        cg = rule.get("cg", {})
        st = zero
        if cg.get("mode") == "separate_tax":
            g = np.maximum(net_lt, 0.0) - cg["over"]
            st = np.maximum(g, 0) * cg["rate"] + np.maximum(g - cg.get("over2", INF), 0) * (cg.get("rate2", cg["rate"]) - cg["rate"])
        parts = {k: zero.copy() for k in ("ss_subtracted", "retirement_subtracted", "cg_subtracted", "deductions", "credits")}
        return {"state_tax": st + zero, "local_tax": zero.copy(), "state_taxable": zero.copy(), "parts": parts}

    # ---- Social Security: share of federally taxable benefits that stays taxable
    ss = rule["ss"]
    mode = ss["mode"]
    old_enough = all(a >= ss.get("min_age", 0) for a in people) if people else True
    if mode == "exempt":
        ss_st = zero if old_enough else ss_fed_taxable + zero      # optional min_age (MO: 62)
    elif mode == "federal":
        ss_st = ss_fed_taxable + zero
    elif mode == "agi_test":
        below = agi < _by_fs(ss["agi_below"], fs, INF)
        above = (np.minimum(ss_fed_taxable, ss.get("pct_taxable_above", 1.0) * ss_gross)
                 if ss.get("above") == "pct_taxable_above" else ss_fed_taxable)
        ss_st = np.where(below & old_enough, 0.0, above)
    elif mode == "agi_phase":
        over = np.maximum(agi - _by_fs(ss["agi_below"], fs, INF), 0.0)
        keep = np.clip(1.0 - ss["step_pct"] * np.ceil(over / ss["step"]), 0.0, 1.0)
        ss_st = ss_fed_taxable * (1.0 - keep)
    elif mode == "agi_band":
        lo, hi = _by_fs(ss["full_below"], fs, INF), _by_fs(ss["none_from"], fs, INF)
        exempt_share = np.clip((hi - agi) / max(hi - lo, 1.0), 0.0, 1.0)
        ss_st = ss_fed_taxable * (1.0 - exempt_share)
    elif mode == "age_test":
        prim = people[0] if people else 0
        if prim >= ss["full_age"]:
            ss_st = zero
        elif prim >= ss["young_age"]:
            full = agi <= _by_fs(ss["agi_below_young"], fs, -1)
            ss_st = np.where(full, 0.0, np.maximum(ss_fed_taxable - ss["young_cap"], 0.0))
        else:
            ss_st = ss_fed_taxable + zero
    elif mode == "credit":
        ss_st = ss_fed_taxable + zero
    else:
        raise ValueError(f"{rule['state']}: unknown ss mode {mode}")
    ss_subtracted = ss_fed_taxable - ss_st

    # ---- capital gains (net of federal netting)
    cg = rule["cg"]
    gains = net_st + net_lt - loss_ded
    lt_pos = np.maximum(net_lt, 0.0)
    cg_sub = zero
    lt_separate = zero
    if cg["mode"] == "exclude_pct":
        cg_sub = cg["pct"] * np.minimum(lt_pos, np.maximum(gains, 0.0))
    elif cg["mode"] == "exempt":
        cg_sub = np.maximum(gains, 0.0)
    elif cg["mode"] == "flat_deduction":
        cg_sub = np.minimum(cg["amount"], np.maximum(gains, 0.0))
    elif cg["mode"] in ("own_rate", "stacked_rates", "lt_rate_cap"):
        lt_separate = np.minimum(lt_pos, np.maximum(gains, 0.0))
    elif cg["mode"] not in ("ordinary", "separate_tax"):
        raise ValueError(f"{rule['state']}: unknown cg mode {cg['mode']}")

    # ---- retirement income exclusion
    ret = rule["retirement"]
    covered = zero.copy()
    full_exempt = zero.copy()
    min_age_ok = all(a >= ret.get("min_age", 0) for a in people) if people else True
    for kind, amt in (("pension", pension), ("ira", ira)):
        m = ret.get(kind, "taxable")
        if m == "exempt" and min_age_ok:
            full_exempt = full_exempt + amt
        elif m == "exclusion":
            covered = covered + amt * (ret.get("pct", {}).get(kind, 1.0))
    if "investment" in ret.get("covers", []):
        covered = covered + np.maximum(interest + nonqual_div + qual_div + np.maximum(gains, 0.0) - cg_sub, 0.0)
    pool = zero.copy()
    if ret.get("pct"):
        pool = covered.copy()
        if ret.get("agi_phase"):
            s, e = _by_fs(ret["agi_phase"]["start"], fs), _by_fs(ret["agi_phase"]["end"], fs)
            pool = pool * np.clip((e - agi) / max(e - s, 1.0), 0.0, 1.0)
    elif ret.get("income_bands"):
        eligible = any(a >= ret["tiers"][0]["min_age"] for a in people) if ret.get("tiers") else True
        cap = zero.copy()
        prev = -INF
        for band in ret["income_bands"]:
            inb = (agi > prev) & (agi <= band["income_upto"])
            if "cap" in band:
                cap = np.where(inb, _by_fs(band["cap"], fs), cap)
            else:
                cap = np.where(inb, covered * _by_fs(band["pct"], fs), cap)
            prev = band["income_upto"]
        pool = cap if eligible else zero
    else:
        for a in people:
            per = 0.0
            for tier in ret.get("tiers", []):
                if a >= tier["min_age"]:
                    per = tier["per_person"]
            pool = pool + per
        if ret.get("per_return_cap"):
            pool = np.minimum(pool, _by_fs(ret["per_return_cap"], fs, INF))
    if ret.get("shares_cap_with_ss"):
        pool = np.maximum(pool - (ss_gross if ret.get("cap_reduced_by_gross_ss") else ss_subtracted), 0.0)
    if ret.get("agi_limit"):
        pool = np.where(agi < _by_fs(ret["agi_limit"], fs, INF), pool, 0.0)
    ret_sub = np.minimum(pool, covered) + full_exempt

    # ---- state income before deductions
    muni = rule["muni"]
    gross = (wages + interest + nonqual_div + qual_div + gains + ira + pension + ss_st
             + (muni_in if muni.get("in_state_taxable") else 0.0) + (muni_out if muni.get("out_state_taxable") else 0.0))
    base = np.maximum(gross - cg_sub - ret_sub, 0.0)

    # ---- deductions
    if rule["std"] == "federal":
        ded = A(fed_deduction) + zero
    else:
        std = rule["std"]
        ded = _by_fs(std, fs) + zero
        ph = std.get("phase") if isinstance(std, dict) else None
        if ph and "max" in ph:
            mx, mn = _by_fs(ph["max"], fs), _by_fs(ph["min"], fs)
            s, e = _by_fs(ph["agi_start"], fs), _by_fs(ph["agi_end"], fs)
            ded = mn + (mx - mn) * np.clip((e - agi) / max(e - s, 1.0), 0.0, 1.0)
        elif ph and ph.get("to_zero"):
            ded = _phase(ded, agi, _by_fs(ph["start"], fs), _by_fs(ph["end"], fs))
    pers = rule["personal"]
    n_people = max(len(people), 1)
    if pers.get("by_agi"):
        per = zero.copy()
        prev = -INF
        for upto, amt in pers["by_agi"]:
            per = np.where((agi > prev) & (agi <= upto), amt, per)
            prev = upto
        pers_amt = per * n_people + per * n_dep
    else:
        pers_amt = _by_fs(pers, fs) + pers.get("dependent", 0) * n_dep + zero
    if pers.get("phaseout"):
        pers_amt = _phase(pers_amt, agi, _by_fs(pers["phaseout"]["start"], fs), _by_fs(pers["phaseout"]["end"], fs))
    a65 = rule["age65"]
    n65 = sum(1 for a in people if a >= 65)
    per65 = a65.get("per_person_single", a65["per_person"]) if fs != "mfj" else a65["per_person"]
    amt65 = per65 * n65 + zero
    if a65.get("agi_max"):
        amt65 = np.where(agi <= _by_fs(a65["agi_max"], fs, INF) if isinstance(a65["agi_max"], dict) else agi <= a65["agi_max"], amt65, 0.0)
    if a65.get("extra_if_agi_below"):
        amt65 = amt65 + np.where(agi < a65["extra_if_agi_below"]["agi"], a65["extra_if_agi_below"]["amount"] * n65, 0.0)
    if a65.get("reduced_by_retirement"):
        amt65 = np.maximum(amt65 - np.minimum(pool, covered), 0.0)
    if a65.get("age_deduction"):
        afagi = agi - ss_fed_taxable if a65["reduced_by_agi"].get("agi_excludes_ss") else agi
        amt65 = amt65 + np.maximum(a65["age_deduction"] * n65 - np.maximum(afagi - _by_fs(a65["reduced_by_agi"]["start"], fs), 0.0), 0.0)
    fed_ded = zero
    ftd = rule.get("fed_tax_deduction")
    if ftd:
        if ftd.get("pct_by_agi"):
            pct = zero.copy()
            prev = -INF
            for upto, p in ftd["pct_by_agi"]:
                pct = np.where((agi > prev) & (agi <= upto), p, pct)
                prev = upto
        else:
            pct = ftd.get("pct", 1.0)
        cap = _by_fs(ftd.get("cap"), fs, None)
        cap = INF if cap is None else cap
        if ftd.get("phase"):
            cap = _phase(cap, agi, _by_fs(ftd["phase"]["start"], fs), _by_fs(ftd["phase"]["end"], fs))
        fed_ded = np.minimum(np.asarray(fed_tax, dtype=float) * pct, cap)
    deductions = ded + fed_ded
    if pers["kind"] == "deduction":
        deductions = deductions + pers_amt
    if a65["kind"] == "deduction":
        deductions = deductions + amt65
    taxable = np.maximum(base - deductions, 0.0)
    ordinary_taxable = np.maximum(taxable - lt_separate, 0.0)
    lt_taxable = taxable - ordinary_taxable

    # ---- tax
    brk = rule["brackets"][fs]
    tax = bracket_tax(ordinary_taxable, brk)
    if rule.get("bracket_cliff"):          # fixed amount once taxable income exceeds a threshold (OH 2026: $332 above $26,050)
        tax = tax + np.where(ordinary_taxable > rule["bracket_cliff"]["over"], rule["bracket_cliff"]["amount"], 0.0)
    if cg["mode"] == "own_rate":
        tax = tax + lt_taxable * cg.get("lt_rate", 0.0)
        if cg.get("st_rate"):
            tax = tax + np.maximum(net_st, 0.0) * (cg["st_rate"] - marginal_rate_at(ordinary_taxable, brk))
    elif cg["mode"] == "stacked_rates":
        room = np.maximum(_by_fs(cg["lt_low_top"], fs) - ordinary_taxable, 0.0)
        low = np.minimum(lt_taxable, room)
        tax = tax + low * cg["lt_rate_low"] + (lt_taxable - low) * cg["lt_rate_high"]
    elif cg["mode"] == "lt_rate_cap":
        tax = tax + np.minimum(bracket_tax(ordinary_taxable + lt_taxable, brk) - bracket_tax(ordinary_taxable, brk),
                               cg["cap"] * lt_taxable)
    credits = zero.copy()
    if pers["kind"] == "credit":
        credits = credits + pers_amt
    if a65["kind"] == "credit":
        credits = credits + amt65 + (np.where(agi < a65.get("agi_max", INF) if not isinstance(a65.get("agi_max"), dict) else True,
                                              a65.get("per_return", 0.0) if n65 else 0.0, 0.0))
    if rule.get("age60_credit"):
        credits = credits + rule["age60_credit"] * sum(1 for a in people if a >= 60)
    rc = rule.get("retirement_credit")
    if rc:
        r_inc = ira + pension
        c = zero.copy()
        prev = -INF
        for upto, amt in rc["table"]:
            c = np.where((r_inc > prev) & (r_inc <= upto), amt, c)
            prev = upto
        credits = credits + np.where(agi < rc["agi_max"], c, 0.0)
    for cr in rule.get("credits", []):
        if cr["kind"] == "pct_of_federal_std":
            credits = credits + np.maximum(cr["pct"] * A(fed_deduction) - cr["phase_rate"] * np.maximum(taxable - _by_fs(cr["start"], fs), 0.0), 0.0)
    if mode == "credit":
        credits = credits + np.maximum(ss["rate"] * ss_fed_taxable - ss["phase_rate"] * np.maximum(agi - _by_fs(ss["start"], fs), 0.0), 0.0)
    tax = np.maximum(tax - credits, 0.0)
    for s in rule.get("surtax", []):
        over = _by_fs(s["over"], fs, INF)
        if s["base"] == "taxable":
            tax = tax + s["rate"] * np.maximum(taxable - over, 0.0)
        elif s["base"] == "cg":
            tax = tax + np.where(agi > over, s["rate"] * np.maximum(gains - cg_sub, 0.0), 0.0)
        elif s["base"] == "investment":
            nii = interest + nonqual_div + qual_div + np.maximum(gains, 0.0)
            tax = tax + s["rate"] * np.maximum(nii - over, 0.0)
    loc = rule.get("local", {})
    lbase = {"state_taxable": taxable, "wages": wages + zero, "state_tax": tax}.get(loc.get("base", "wages"), zero)
    local = local_rate * lbase
    return {"state_tax": tax, "local_tax": local, "state_taxable": taxable,
            "parts": {"ss_subtracted": ss_subtracted, "retirement_subtracted": ret_sub, "cg_subtracted": cg_sub,
                      "deductions": deductions, "credits": credits}}
