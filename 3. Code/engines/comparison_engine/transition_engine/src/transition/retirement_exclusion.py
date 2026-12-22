"""The state's exclusion of pension and retirement income and the three Social Security worksheets (21 Nov 2026, D161): the FLOAT port of the annual tax engine 's
annual_tax/state_tax/retirement_exclusion.py and ss_worksheets.py (Decimal there; tests/test_state_retirement_exclusion.py compares the two on a grid when the tax engine is next to this one).

reference/state/state_retirement_rules_2026.json is a COPY of the tax engine's file (built there by tools/apply_retirement_rules.py from the final tax table; every figure a data row, the provenance of each is in the file).
Inputs: `ages` = the filers' ages (primary first), `streams` = the TAXABLE retirement income by kind and owner {"private_pension": {"primary": 12000.0},...} (owners primary | spouse | household),
`agi` = the federal AGI of the return, `ss_gross`, `ss_subtracted` = the benefits received and the part the state subtracted (some caps are shared with them).
`limit_divisor` is 1 in this engine (it works in nominal dollars against the statutory amounts).

Differences from the Decimal version (all named): float arithmetic; the transition baseline holds the income of the persona's `other_income` streams only (pensions with their sponsor type, annuities):
the income that the events create is typed by the caller (D166, M-071: `Events.ret_kinds`; RMD and distribution `ira`, conversion `roth_conversion`, owner primary | spouse | unassigned); the exit of a legacy annuity is not typed, so it gets no exclusion (leans against the client)."""
from __future__ import annotations

import json
import math
import os

_REF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "reference", "state")
FILE = os.path.join(_REF, "state_retirement_rules_2026.json")
_CACHE = {}


def rules():
    """{state: rule} or None when the file is absent (the caller then applies nothing and says so)"""
    if "r" not in _CACHE:
        _CACHE["r"] = None
        if os.path.exists(FILE):
            with open(FILE, encoding="utf-8") as f:
                _CACHE["r"] = json.load(f)["states"]
    return _CACHE["r"]


def _by_status(table, fs):
    if fs in table:
        return float(table[fs]), False
    return float(table["single"]), True


def _lim(x, fs):
    """an income-test figure: one number for every filing status, or a table by filing status"""
    if isinstance(x, dict):
        return _by_status(x, fs)
    return float(x), False


def _collect(rem, kinds, owners, elig, out):
    """the covered income of each owner for the stream keys `kinds` -> (cov, used, unass); `used` = [(key, owner)] to take out of `rem` after the layer"""
    cov, used, unass = {}, [], 0.0
    for k in kinds:
        for owner, amount in rem[k].items():
            if owner == "household":
                if elig:
                    cov["household"] = cov.get("household", 0.0) + amount
                    used.append((k, owner))
            elif owner == "unassigned":                                      # D166 (M-071): income of an event whose account owner is not known: the exclusion applies only when every filer qualifies
                if elig and len(elig) == len(owners):
                    cov["household"] = cov.get("household", 0.0) + amount
                    used.append((k, owner))
                    unass += amount
                elif elig:
                    out["assumptions"].append("retirement_event_owner_unknown_not_excluded")
            elif owner in elig:
                cov[owner] = cov.get(owner, 0.0) + amount
                used.append((k, owner))
    return cov, used, unass


def retirement_exclusion(state, fs, ages, streams, agi, ss_gross=0.0, ss_subtracted=0.0, ruleset=None, limit_divisor=1.0, statements=()):
    """-> {"amount": float, "layers": [(id, excluded)], "assumptions": [code,...], "status": str | None, "not_modelled": str | None}"""
    rs = ruleset if ruleset is not None else rules()
    out = {"amount": 0.0, "layers": [], "assumptions": [], "status": None, "not_modelled": None}
    if rs is None:
        out["assumptions"].append("retirement_rules_file_missing")
        return out
    rule = rs.get(state)
    if rule is None:
        out["assumptions"].append("retirement_rules_missing_for_state")
        return out
    out["status"], out["not_modelled"] = rule["status"], rule.get("not_modelled")
    if rule.get("not_modelled"):
        out["assumptions"].append("retirement_exclusion_partly_not_modelled")
    if rule.get("note") and rule["status"] == "none":
        out["assumptions"].append("retirement_no_exclusion_modelled")
    div = float(limit_divisor)
    owners = {}
    if ages:
        owners["primary"] = ages[0]
    if len(ages) > 1:
        owners["spouse"] = ages[1]
    rem = {}
    for kind, by_owner in (streams or {}).items():
        for owner, amount in by_owner.items():
            if float(amount) > 0:
                rem.setdefault(kind, {})[owner] = float(amount)
    household_used = False
    for lay in rule["layers"]:
        kinds = [k for k in rem if k.partition(":")[0] in lay["covers"]]                 # M-072: a stream key may end in ":" + a client statement, e.g. "government_pension:service_without_social_security"
        if not kinds:
            out["layers"].append((lay["id"], 0.0))
            continue
        lo, hi = lay.get("min_age"), lay.get("max_age")
        elig = {o: a for o, a in owners.items() if a is not None and (lo is None or a >= lo) and (hi is None or a < hi)}
        cov, used, unass = _collect(rem, kinds, owners, elig, out)
        total = sum(cov.values())
        if total <= 0:
            out["layers"].append((lay["id"], 0.0))
            continue
        need = lay.get("needs_statement")                                   # D164: a layer that rests on a fact about the client that the persona does not hold applies only when the caller states it
        if need:
            stated = need in set(statements or ())                         # the whole return (D164 caller statement) or, since M-072 (D168), one stream that carries the statement in its key
            kept = [k for k in kinds if k.partition(":")[2] == need or (not k.partition(":")[2] and stated)]
            if not kept:
                out["layers"].append((lay["id"], 0.0))
                out["assumptions"].append("retirement_layer_needs_client_statement")
                continue
            if len(kept) < len(kinds):                                      # D168 (M-072): only the streams that carry the statement; the cap of a person is applied once to what remains
                kinds = kept
                cov, used, unass = _collect(rem, kinds, owners, elig, {"assumptions": []})
                total = sum(cov.values())
                if total <= 0:
                    out["layers"].append((lay["id"], 0.0))
                    continue
        factor, cut = 1.0, 0.0
        t = lay.get("agi")
        if t:
            mode = t["mode"]
            if mode in ("cliff_below", "cliff_at_or_below"):
                lim, fb = _by_status(t["limit"], fs)
                lim /= div
                if fb:
                    out["assumptions"].append("retirement_status_uses_single_column")
                if not (agi < lim if mode == "cliff_below" else agi <= lim):
                    factor = 0.0
            elif mode == "reduce_dollar_for_dollar":
                start, fb = _by_status(t["start"], fs)
                cut = max(0.0, agi - start / div)
            elif mode == "bands":
                factor = float(t["above"])
                for band in t["bands"]:
                    if agi <= float(band["upto"]) / div:
                        factor = float(band["factor"])
                        break
            elif mode == "linear_share":                                        # D164, Vermont: all below the lower AGI, nothing from the upper AGI, between them (upper - AGI) / width rounded to two decimals
                lo, _f1 = _lim(t["full_below"], fs)
                hi, _f2 = _lim(t["zero_at"], fs)
                lo, hi = lo / div, hi / div
                if agi < lo or (t.get("full_inclusive") and agi <= lo):
                    factor = 1.0
                elif agi >= hi:
                    factor = 0.0
                else:
                    factor = min(1.0, math.floor((hi - agi) / (float(t["width"]) / div) * 100.0 + 0.5) / 100.0)
            elif mode == "step_reduction":                                      # D164, Minnesota: 10 percent less for each step (rounded up) of AGI above the start
                start, _f1 = _lim(t["start"], fs)
                start /= div
                if agi > start:
                    factor = max(0.0, 1.0 - float(t["rate"]) * math.ceil(round((agi - start) / (float(t["step"]) / div), 9)))
            else:
                raise ValueError("unknown income test %r" % mode)
        if factor == 0:
            out["layers"].append((lay["id"], 0.0))
            continue
        am, pct = lay["amount"], float(lay.get("pct", 1))
        shared = ss_gross if lay.get("reduced_by_ss") == "gross" else (ss_subtracted if lay.get("reduced_by_ss") == "subtracted" else 0.0)
        if lay.get("reduced_by_layers"):                                   # D165, Michigan Worksheet 3.3: the combined cap is reduced by what earlier layers (military) excluded
            shared += sum(x for i, x in out["layers"] if i in lay["reduced_by_layers"])
        if am["kind"] == "unlimited":
            ex = total * factor * pct
        elif am["kind"] == "per_person":
            cap = max(0.0, float(am["value"]) / div * factor - cut)
            if "household" in cov:
                household_used = True
                ex = min(max(0.0, cap * len(elig) - shared), total)
                if unass > 0:                                                # M-071 (advisor review): income of an UNASSIGNED owner uses only what is left of the eligible persons' own caps: a named owner never uses another person's cap
                    named = {o: a for o, a in cov.items() if o != "household"}
                    left = sum(max(0.0, cap - named.get(o, 0.0)) for o in elig)
                    hh_used = min(cov["household"] - unass, left)
                    ex = min(ex, sum(min(cap, a) for a in named.values()) + hh_used + min(unass, left - hh_used))
            elif shared:
                ex = min(max(0.0, cap * len(cov) - shared), total)
            else:
                ex = sum(min(cap, a) for a in cov.values())
            ex *= pct
        elif am["kind"] == "per_return":
            cap, fb = _by_status(am["by_status"], fs)
            if fb:
                out["assumptions"].append("retirement_status_uses_single_column")
            cap = max(0.0, cap / div * (1.0 if lay.get("factor_after_cap") else factor) - cut - shared)
            ex = min(cap, total) * pct
            if lay.get("factor_after_cap"):                                     # D164: the share applies to the lesser of the income and the cap (Minnesota line 9, Vermont line 12)
                ex *= factor
            if lay.get("alternative_to_ss"):                                    # D164, Vermont: ONE exemption is elected, so only what exceeds the Social Security exemption already taken is added
                ex = max(0.0, ex - ss_subtracted)
        else:
            raise ValueError("unknown amount kind %r" % am["kind"])
        ex = min(ex, total)
        if ex > 0:
            for k, owner in used:
                rem[k][owner] = max(0.0, rem[k][owner] - ex * (rem[k][owner] / total))
        out["layers"].append((lay["id"], ex))
        out["amount"] += ex
    if household_used:
        out["assumptions"].append("retirement_owner_unknown_pooled")
    return out


def add_kinds(streams, kinds):
    """D166 (M-071): a COPY of `streams` {kind: {owner: amount}} with the typed income of events added; `kinds` = {kind: amount | {owner: amount}}; a bare amount has no known owner ('unassigned')"""
    out = {k: dict(d) for k, d in (streams or {}).items()}
    for kind, v in (kinds or {}).items():
        for owner, amt in (v if isinstance(v, dict) else {"unassigned": v}).items():
            if amt and amt > 0:
                out.setdefault(kind, {})[owner] = out.get(kind, {}).get(owner, 0.0) + amt
    return out


# ---- the three Social Security worksheets (float port of annual_tax/state_tax/ss_worksheets.py) -------------------------------------------------------------------------------------------------------------------
def _pick(table, fs, div=1.0):
    if not table:
        return None
    v = table.get(fs)
    return None if v is None else float(v) / div


def connecticut(entry, fs, benefits, taxable, agi, provisional, first_base, limit_divisor=1.0):
    if taxable <= 0:
        return 0.0, "nothing_taxed_federally"
    limit = _pick(entry.get("limits"), fs, float(limit_divisor))
    if limit is None or agi is None:
        return 0.0, "limit_missing"
    if agi < limit:
        return taxable, "subtracted"
    if benefits is None or provisional is None or first_base is None:
        return 0.0, "worksheet_inputs_missing"
    a, b = benefits, provisional - first_base
    if a <= 0 or b <= 0:
        return 0.0, "partial"
    d = min(a, b) * float(entry.get("rate", 0.25))
    return max(0.0, taxable - d), "partial"


def minnesota(entry, fs, taxable, agi, provisional, limit_divisor=1.0):
    if taxable <= 0:
        return 0.0, "nothing_taxed_federally"
    div = float(limit_divisor)
    thr = _pick(entry.get("thresholds"), fs, div)
    if thr is None or agi is None:
        return 0.0, "limit_missing"
    if agi < thr:
        return taxable, "subtracted"
    c = entry["constants"]
    divisor = float(c["divisor_married_separate"] if fs == "mfs" else c["divisor"]) / div
    steps = min(math.ceil(round((agi - thr) / divisor, 9)), float(c["max_steps"]))
    simplified = max(0.0, taxable - steps * float(c["step_rate"]) * taxable)
    alternative = 0.0
    base, top = _pick(entry.get("alternative_base"), fs, div), _pick(entry.get("alternative_max"), fs, div)
    if base is not None and top is not None and provisional is not None:
        s21 = max(0.0, provisional - base)
        alternative = min(max(0.0, top - float(c["alternative_rate"]) * s21), taxable)
    best = max(simplified, alternative)
    return best, ("subtracted" if best >= taxable else "partial")


def vermont(entry, fs, taxable, agi, limit_divisor=1.0):
    """Vermont (Schedule IN-112 worksheet, 2025 booklet): all of the taxable Social Security is exempt below the lower AGI amount, none from the upper amount, and in between the share (upper - AGI) / 10,000 rounded to two decimals."""
    if taxable <= 0:
        return 0.0, "nothing_taxed_federally"
    div = float(limit_divisor)
    lo, hi = _pick(entry.get("full_below"), fs, div), _pick(entry.get("zero_at"), fs, div)
    if lo is None or hi is None or agi is None:
        return 0.0, "limit_missing"
    if agi < lo:
        return taxable, "subtracted"
    if agi >= hi:
        return 0.0, "agi_above_limit"
    share = min(1.0, math.floor((hi - agi) / (float(entry["width"]) / div) * 100.0 + 0.5) / 100.0)
    return taxable * share, "partial"


def rhode_island(entry, fs, taxable, agi, ages, limit_divisor=1.0, benefits_by_person=None):
    """RI-1040 line 1s (D164): the taxable Social Security of each person at full retirement age while the federal AGI is LESS than the limit; on a joint return only those spouses count (the benefits are split equally)"""
    if taxable <= 0:
        return 0.0, "nothing_taxed_federally"
    if not ages:
        return 0.0, "age_unknown"
    fra = int(entry["full_retirement_age"])
    eligible = sum(1 for a in ages if a is not None and a >= fra)
    if eligible == 0:
        return 0.0, "age_condition_not_met"
    lim = _pick(entry.get("limits"), fs, float(limit_divisor))
    if lim is None or agi is None:
        return 0.0, "limit_missing"
    if agi >= lim:
        return 0.0, "agi_above_limit"
    if eligible == len(ages):
        return taxable, "subtracted"
    if benefits_by_person is not None and len(benefits_by_person) == len(ages) and sum(benefits_by_person) > 0:             # D166 (M-071): line 9 / line 8 of the worksheet, the benefits of the person at full retirement age over all benefits
        mine = sum(x for a, x in zip(ages, benefits_by_person) if a is not None and a >= fra)
        if mine <= 0:
            return 0.0, "age_condition_not_met"
        return taxable * mine / sum(benefits_by_person), "partial"
    return taxable * eligible / len(ages), "partial"


def colorado(entry, fs, taxable, agi, ages, limit_divisor=1.0):
    if taxable <= 0:
        return 0.0, "nothing_taxed_federally"
    if not ages:
        return 0.0, "age_unknown"
    full_age, low_age = entry["minimum_age"], entry["conditional_minimum_age"]
    if all(a >= full_age for a in ages):
        return taxable, "subtracted"
    if all(low_age <= a < full_age for a in ages):
        div = float(limit_divisor)
        limit = _pick(entry.get("age_55_64_limits"), fs, div)
        if limit is None or agi is None:
            return 0.0, "limit_missing"
        if agi <= limit:
            return taxable, "subtracted"
        return min(taxable, float(entry["cap_above_limit"]) / div * len(ages)), "partial"
    return 0.0, "age_condition_not_met"
