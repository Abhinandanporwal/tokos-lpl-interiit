"""State income tax from the TAX TEAM's 2026 state parameters (reference/state/, provenance in reference/state/SOURCE.md): D116 (Q49), ported 17 Nov 2026 (D135).

A float port of the arithmetic of the team's resident calculator, for the solver (the team's code is exact Decimal and refuses when a parameter is missing; this engine uses a labelled default and a flag):

    state base          = per the jurisdiction's own STARTING POINT (topic ST-13 of the final tax package, carried in the file):
                          federal_agi (31 states): federal AGI less the Social Security assumed exempt;
                          federal_agi_then_federal_standard_or_itemized_deduction (MT): the same AGI, then the state's deduction line;
                          federal_taxable_income (CO, IA, ND, SC): the FEDERAL TAXABLE INCOME (which already holds the federal deduction); CO, IA and ND record
                          the federal amount under a state name, so it is NOT subtracted twice (`already_included_in_starting_point`); SC subtracts its own allowance;
                          own_tax_base (AL, AR, MA, MS, NJ, PA): the state builds its income on its own form lines; approximated by federal AGI and FLAGGED
    standard deduction  = the state's own fixed amount for the filing status ('none' for 8 states); a missing amount is NOT zero: mfs and hoh use the single column
                          and qss the mfj column (flagged); a state with no amount at all returns None and the caller keeps the OLD model for it (flagged)
    age 65 / blind      = per person aged 65 or over, on whichever side the state grants it: the exemption side (IL, IN, KS, MS, OK, VA, WI) or, since 17 Nov 2026,
                          the DEDUCTION side by filing status (`age65_or_blind_by_status`: DC, DE, ID, MN, MO, NE, OR, VT; a status with no figure gets none, flagged)
    exemptions          = 'amount': subtracted from the base; 'credit': subtracted from the tax; per filing status (already the total for the filing unit), dependents, and
                          the age-65 / blind amount per person aged 65 or over; Illinois: an AGI cliff removes the whole allowance
    tax                 = the graduated schedule of the filing status on (state base - deduction - exemption amount), less the credits, floored at zero
senior rules         = (18 Nov 2026, D158) AZ MT NM OH SC WV KY have an age-65 / blindness rule that does not fit the one-slot model above (AZ separate age and blind amounts, MT an age-only
                          subtraction, NM income-banded amounts by federal AGI, OH and KY credits, SC an amount reduced by the retirement deduction claimed, WV an amount capped by income).
                          reference/state/state_senior_rules_2026.json is a COPY of the annual tax engine's file (every figure a final-data row; tests/test_senior_state_rules.py fails if they differ)
Not modelled, always flagged by the caller: blindness (except where a senior rule takes it), local income tax, state AMT and surtaxes, special capital-gain rates, a federal income tax deduction (the file allows it in no state)."""
import json
import math
import os

_REF = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "state")
# 17 Nov 2026 (D135): the tax engine's updated dataset (all 42 taxing states, official 2026 schedules for WV, ND, VT, the 2025 mfs / hoh / qss cells the final
# package holds, age and blindness additions). The 15 Nov file is kept beside it for the audit trail and is the fallback when the new one is absent.
DATA = next((p for p in (os.path.join(_REF, "state_income_tax_2026_21nov.json"), os.path.join(_REF, "state_income_tax_2026_17nov.json"), os.path.join(_REF, "state_income_tax_2026_final.json"),
                         os.path.join(_REF, "state_income_tax_2026.json")) if os.path.exists(p)), os.path.join(_REF, "state_income_tax_2026.json"))
FALLBACK_FS = {"mfs": "single", "hoh": "single", "qss": "mfj"}
INF = float("inf")
SENIOR_FILE = os.path.join(_REF, "state_senior_rules_2026.json")


def _f(x):
    return None if x is None else float(x)


class StateRules:
    def __init__(self, path=DATA):
        with open(path, encoding="utf-8") as f:
            states = json.load(f)["states"]
        self.rules = {k: self._compile(r) for k, r in states.items()}
        self.last_base = None
        self.senior = {}
        if os.path.exists(SENIOR_FILE):
            with open(SENIOR_FILE, encoding="utf-8") as f:
                self.senior = json.load(f)["states"]
        self.special = {}                                                  # D164 (21 Nov 2026): Alabama and Utah, used only when the caller passes special_ctx
        special_file = os.path.join(_REF, "state_special_rules_2026.json")
        if os.path.exists(special_file):
            with open(special_file, encoding="utf-8") as f:
                self.special = json.load(f)["states"]

    @staticmethod
    def _compile(r):
        c = {"taxed": bool(r.get("has_individual_income_tax")), "bands": {}, "std_model": None, "std": {}, "ex_model": "none", "personal": None, "dependent": 0.0, "dep_credit": 0.0, "age65": None, "phaseout": None,
             "per_return": False, "start": r.get("starting_point"), "std_included": False, "std_age": None}
        if not c["taxed"]:
            return c
        for fs, bands in (r.get("brackets") or {}).items():
            if not bands:
                continue                                                   # the file has no schedule for this filing status: the caller falls back (flagged)
            c["bands"][fs] = [(float(lo), INF if hi is None else float(hi), float(rate)) for lo, hi, rate in bands]
        sd = r.get("standard_deduction") or {}
        c["std_model"] = sd.get("model")
        c["std"] = {fs: _f(v) for fs, v in (sd.get("amounts") or {}).items()}
        c["std_included"] = bool(sd.get("already_included_in_starting_point"))
        by_status = sd.get("age65_or_blind_by_status")
        if isinstance(by_status, dict):                                    # the deduction-side addition per age / blindness box, by filing status (None = none published)
            c["std_age"] = {fs: _f(v) for fs, v in by_status.items()}
        elif sd.get("additional_age65_or_blind") is not None:
            c["std_age"] = {fs: float(sd["additional_age65_or_blind"]) for fs in ("single", "mfj", "mfs", "hoh", "qss")}
        ex = r.get("exemptions") or {}
        c["ex_model"] = ex.get("model", "none")
        if ex.get("personal") is not None:
            c["personal"] = {fs: _f(v) for fs, v in ex["personal"].items()}
        c["dependent"] = _f(ex.get("dependent")) or 0.0
        c["dep_credit"] = _f(ex.get("dependent_credit")) or 0.0
        a = ex.get("age65_or_blind")
        if isinstance(a, dict):
            c["age65"] = {fs: _f(v) for fs, v in a.items()}
        elif a is not None:
            c["age65"] = {fs: float(a) for fs in ("single", "mfj", "mfs", "hoh", "qss")}
        c["per_return"] = bool(ex.get("per_return"))
        po = ex.get("phaseout")
        if po and po.get("type") == "agi_cliff":
            c["phaseout"] = {"floor": float(po.get("floor") or 0.0), "thr": {fs: _f(v) for fs, v in (po.get("thresholds") or {}).items()}}
        return c

    @staticmethod
    def _prog(bands, base):
        t = 0.0
        for lo, hi, rate in bands:
            top = min(base, hi)
            if top > lo:
                t += rate * (top - lo)
        return t

    def _senior(self, rule, fs, agi, base_income_agi, n65, n_blind, income_less_exemptions, retirement_claimed=0.0):
        """(base reduction, credit, flags) of the seven states' own age-65 / blindness rule (float port of the annual tax engine's `_senior_effect`; a claim it cannot value is flagged and valued at zero, never refused)"""
        kind, flags = rule["kind"], []
        if kind == "none_by_law":                                           # CT NC NY (21 Nov 2026, tax engine): the income tax has no age-65 or blindness allowance: nothing to add, nothing to flag
            return 0.0, 0.0, flags
        v = lambda x: float(x["value"])
        if kind == "banded_by_federal_agi":                                     # New Mexico: one deduction per person aged 65 or older OR blind, by federal AGI band and filing-status column
            table = rule["bands"].get(fs)
            if table is None:
                return 0.0, 0.0, ["state_senior_rule_filing_status_unavailable"]
            amount = 0.0
            for band in table:
                up = band["federal_agi_not_over"]
                if up is None or agi <= float(up):
                    amount = float(band["amount_per_person"])
                    break
            return amount * (n65 + n_blind), 0.0, flags
        if kind == "separate_amounts":                                          # Arizona
            return n65 * v(rule["age65_amount"]) + n_blind * v(rule["blind_amount"]), 0.0, flags
        if rule.get("blindness") == "no_amount_in_data" and n_blind:
            flags.append("state_blindness_allowance_not_in_the_data")
        if kind == "age_amount":                                                # Montana
            return n65 * v(rule["age65_amount"]), 0.0, flags
        if kind == "age_amount_reduced_by_retirement_deduction":                # South Carolina: the retirement deduction is not modelled, so the full amount stands in for both (the two together never exceed it)
            flags.append("state_sc_age_deduction_full_amount_stands_for_the_retirement_deduction")
            return n65 * v(rule["age65_amount"]), 0.0, flags
        if kind == "age_amount_capped_by_income":                               # West Virginia (the cap is the tax year 2024 figure)
            flags.append("state_wv_senior_deduction_cap_is_tax_year_2024")
            return min(n65 * v(rule["age65_amount"]), agi), 0.0, flags
        if kind == "credit_per_person":                                         # Kentucky (undated page); Arkansas (D162, 21 Nov 2026: the 2025 figure)
            if rule["credit"].get("tax_year") == "undated":
                flags.append("state_ky_senior_credit_from_an_undated_page")
            else:
                flags.append("state_senior_credit_per_person_is_the_tax_year_%s_figure" % rule["credit"]["tax_year"])
            if rule.get("unless_retirement_claimed") and retirement_claimed > 0:                # Arkansas: no extra credit when the retirement income exemption is claimed
                flags.append("state_senior_credit_not_given_with_a_retirement_exemption")
                return 0.0, 0.0, flags
            return 0.0, n65 * v(rule["credit"]), flags
        if kind == "credit_per_return_with_limit":                              # Ohio: one credit per return while income less exemptions is within the limit
            flags.append("state_oh_senior_credit_income_is_the_state_base")
            return 0.0, (v(rule["credit"]) if n65 and income_less_exemptions <= v(rule["magi_limit"]) else 0.0), flags
        return 0.0, 0.0, ["state_senior_rule_kind_unsupported"]

    def tax(self, state, fs, agi, n_dependents=0, n65=0, fed_ti=None, n_blind=0, retirement_claimed=0.0, special_ctx=None):
        """-> (tax, [flags]) or (None, [flags]) when this state's parameters cannot support a number (the caller then keeps the old model for it).

        `agi` is the state AGI (federal AGI less the Social Security assumed exempt). `fed_ti` is the federal taxable income less the same Social Security:
        CO, IA, ND and SC start from it; without it those states use `agi` less the federal-style deduction (flagged)."""
        self.last_base = None
        c = self.rules.get(state)
        if c is None:
            return None, ["state_parameters_missing:%s" % state]
        if not c["taxed"]:
            return 0.0, (["state_special_investor_tax_not_modelled:%s" % state] if state in ("WA", "NH") else [])
        flags = []
        if c["start"] == "own_tax_base":
            flags.append("state_own_tax_base_approximated_by_federal_agi:%s (this state builds its income on its own form lines; not modelled)" % state)
        use = fs if c["bands"].get(fs) else FALLBACK_FS.get(fs, "single")
        bands = c["bands"].get(use)
        if not bands:
            return None, ["state_schedule_unavailable:%s" % state]
        if use != fs:
            flags.append("state_parameters_fallback_filing_status:%s %s->%s (the team's file gives this state's schedule for single and mfj only)" % (state, fs, use))
        spec = self.special.get(state) if special_ctx is not None else None                       # D164: Alabama (chart, federal tax deduction) and Utah (credits)
        if spec is not None:
            return _special_tax(self, spec, c, state, use, bands, flags, agi, n_dependents, special_ctx)
        base_income = agi
        if c["start"] == "federal_taxable_income":
            if fed_ti is not None:
                base_income = fed_ti
            else:
                flags.append("state_starts_from_federal_taxable_income_but_only_agi_given:%s" % state)
        sen = self.senior.get(state) if (n65 or n_blind) else None
        std = 0.0
        if c["std_model"] == "fixed" and not (c["std_included"] and c["start"] == "federal_taxable_income" and fed_ti is not None):
            amt = c["std"].get(use)
            if amt is None and FALLBACK_FS.get(use):                          # a schedule for this filing status but no deduction amount: the same fallback column as the schedule
                amt = c["std"].get(FALLBACK_FS[use])
                if amt is not None:
                    flags.append("state_parameters_fallback_filing_status:%s deduction %s->%s" % (state, use, FALLBACK_FS[use]))
            if amt is None:
                return None, ["state_standard_deduction_unavailable:%s (no 2026 amount in the team's file; the federal-taxable-income model is used instead)" % state]
            std = amt
        elif c["std_model"] not in (None, "none", "fixed"):
            return None, ["state_standard_deduction_model_unsupported:%s:%s" % (state, c["std_model"])]
        if n65 and c["std_age"] is not None and c["std_model"] == "fixed" and not c["std_included"]:
            add = c["std_age"].get(use)
            if add is None:
                flags.append("state_age65_allowance_not_in_the_data_for_this_filing_status:%s %s" % (state, use))
            else:
                std += add * n65
        allow = credit = 0.0
        if c["ex_model"] in ("amount", "credit"):
            if c["personal"] is not None:
                p = c["personal"].get(use)
                if p is None and FALLBACK_FS.get(use):
                    p = c["personal"].get(FALLBACK_FS[use])
                    if p is not None:
                        flags.append("state_parameters_fallback_filing_status:%s exemption %s->%s" % (state, use, FALLBACK_FS[use]))
                if p is None:
                    return None, ["state_personal_exemption_unavailable:%s" % state]
                allow += p
            allow += c["dependent"] * n_dependents
            credit += c["dep_credit"] * n_dependents
            if n65 and c["age65"] is not None:
                a = c["age65"].get(use)
                if a is not None:
                    allow += a * n65
            elif n65 and c["age65"] is None and c["std_age"] is None and sen is None:
                flags.append("state_age65_allowance_not_in_the_data:%s" % state)
            if c["phaseout"] is not None:
                thr = c["phaseout"]["thr"].get(use)
                if thr is not None and agi > thr:
                    allow = min(allow, c["phaseout"]["floor"])
        elif n65 and c["std_age"] is None and sen is None:
            flags.append("state_age65_allowance_not_in_the_data:%s" % state)
        if c["ex_model"] == "credit":
            credit += allow
            allow = 0.0
        senior_base = 0.0
        if sen is not None:
            senior_base, senior_credit, sflags = self._senior(sen, use, agi, agi, n65, n_blind, max(0.0, agi - (0.0 if c["ex_model"] == "credit" else allow)), retirement_claimed)
            credit += senior_credit
            flags += sflags
        base = max(0.0, base_income - std - allow - senior_base)
        self.last_base = base                                                   # D150: the base the schedule was applied to (the local tax of Indiana, Maryland and New York City uses it)
        return max(0.0, self._prog(bands, base) - credit), flags


# ---- Alabama and Utah (D164, 21 Nov 2026, M-069): the FLOAT port of annual_tax/state_tax/special.py of the tax engine; reference/state/state_special_rules_2026.json is a COPY of its file ------------------------------------------
def _al_chart(spec, use, agi):
    """the Alabama standard deduction (Form 40 page 9), by the Alabama AGI rounded to whole dollars; None for a filing status the chart has no column for"""
    col = spec["standard_deduction"]["by_status"].get(use)
    if col is None:
        return None
    mx, floor, per = float(col["maximum"]["value"]), float(col["floor"]["value"]), float(col["reduction_per_step"]["value"])
    flat, step = float(col["flat_up_to_agi"]["value"]), float(col["agi_step"]["value"])
    a = math.floor(agi + 0.5)
    if a <= flat:
        return mx
    return max(floor, mx - per * math.ceil(round((a - flat) / step, 9)))


def _al_dependent(spec, agi):
    a = math.floor(agi + 0.5)
    for band in spec["dependent_exemption_by_state_agi"]:
        if band["agi_not_over"] is None or a <= float(band["agi_not_over"]):
            return float(band["amount"])
    return 0.0


def _ut_credits(spec, use, agi, ctx, n_dependents):
    """-> (taxpayer credit, other credit, which, qualified-exempt flag)"""
    c = spec["taxpayer_credit"]
    base = c["phaseout_base"].get(use)
    if base is None:
        return None
    line15 = max(0.0, float(ctx["federal_deduction"]) + float(c["dependent_exemption"]["value"]) * n_dependents)
    taxpayer = max(0.0, line15 * float(c["rate"]["value"]) - max(0.0, agi - float(base["value"])) * float(c["phaseout_rate"]["value"]))
    sc, rc = spec["social_security_credit"], spec["retirement_credit"]
    ss = 0.0
    thr = sc["income_threshold"].get(use)
    if float(ctx.get("ss_taxable", 0.0)) > 0 and thr is not None:
        ss = max(0.0, float(ctx["ss_taxable"]) * float(sc["rate"]["value"]) - max(0.0, agi + float(ctx.get("tax_exempt_interest", 0.0)) - float(thr["value"])) * float(sc["reduction_rate"]["value"]))
    mil = float(ctx.get("military", 0.0)) * float(spec["military_retirement_credit"]["rate"]["value"])
    cut = int(rc["birth_year_not_after"]["value"])
    n_ret = sum(1 for a in (ctx.get("ages") or []) if a is not None and int(ctx.get("tax_year", 2026)) - int(a) <= cut)
    ret = 0.0
    rthr = rc["income_threshold"].get(use)
    if n_ret > 0 and rthr is not None:
        ret = max(0.0, float(rc["maximum_per_person"]["value"]) * n_ret - max(0.0, agi + float(ctx.get("tax_exempt_interest", 0.0)) - float(rthr["value"])) * float(rc["reduction_rate"]["value"]))
    if ret > ss + mil:
        other, which = ret, "retirement_credit"
    elif ss + mil > 0:
        other, which = ss + mil, "social_security_and_military_credits"
    else:
        other, which = 0.0, "none"
    ex = spec["qualified_exempt_standard_deduction"].get(use)
    exempt = ex is not None and float(ctx["federal_agi"]) <= float(ex["value"]) + float(ctx.get("senior_deduction", 0.0))
    return taxpayer, other, which, exempt


def _special_tax(rules, spec, c, state, use, bands, flags, agi, n_dependents, ctx):
    """-> (tax, flags) for Alabama or Utah when the caller passed special_ctx; None, flags when a figure is missing (the caller keeps the old model, flagged)"""
    if spec["kind"] == "alabama":
        agi = agi + float(ctx.get("se_deduction", 0.0))                       # D165: Alabama does not allow the deduction for half the self-employment tax: it is added back
        std = _al_chart(spec, use, agi)
        if std is None:
            return None, flags + ["state_al_standard_deduction_chart_has_no_column_for_%s" % use]
        p = (c["personal"] or {}).get(use) if c["personal"] else None
        if p is None:
            return None, flags + ["state_personal_exemption_unavailable:%s" % state]
        fed = ctx.get("fed_tax")
        if fed is None:
            return None, flags + ["state_al_federal_income_tax_not_given"]
        allow = p + _al_dependent(spec, agi) * n_dependents
        base = max(0.0, agi - fed - std - allow)
        flags = flags + ["state_al_standard_deduction_chart_tax_year_2025_and_federal_income_tax_deduction_applied (the start is still the federal AGI; refundable credits are not netted; the transition baseline holds no federal credits)"]
        rules.last_base = base
        return max(0.0, rules._prog(bands, base)), flags
    if spec["kind"] == "utah":
        got = _ut_credits(spec, use, agi, ctx, n_dependents)
        if got is None:
            return None, flags + ["state_ut_taxpayer_credit_filing_status_unavailable"]
        taxpayer, other, which, exempt = got
        rules.last_base = agi
        flags = flags + ["state_ut_credits_tax_year_2025 (taxpayer tax credit %.2f; %s %.2f; the persona's federal tax-exempt interest and the federal senior deduction are applied)" % (taxpayer, which, other)]
        if exempt:
            return 0.0, flags + ["state_ut_qualified_exempt_taxpayer"]
        return max(0.0, rules._prog(bands, agi) - taxpayer - other), flags
    if spec["kind"] == "michigan":                                                      # D165 (22 Nov 2026): MI-1040 2025, no standard deduction; the exemption allowance per filer (two on a joint return) and dependent; the special exemption per blind filer
        allow = float(spec["exemption_per_person"]["value"]) * ((2 if use == "mfj" else 1) + n_dependents) + float(spec["special_exemption"]["value"]) * int(ctx.get("n_blind", 0))
        base = max(0.0, agi - allow)
        rules.last_base = base
        return max(0.0, rules._prog(bands, base)), flags + ["state_mi_no_standard_deduction_exemptions_per_filer_and_dependent_tax_year_2025 (the exemption of 2026 is 5,900 in secondary sources only; the city income taxes are not modelled)"]
    return None, flags + ["state_special_rule_kind_unsupported:%s" % spec["kind"]]



_RULES = {}


def rules():
    if "r" not in _RULES:
        _RULES["r"] = StateRules()
    return _RULES["r"]


# ---- the state's own Social Security rule (D159, 21 Nov 2026) --------------------------------------------------------------------------------------------------------------------------------------------------
# reference/state/state_social_security_rules_2026.json is a COPY of the annual tax engine's file (built there by tools/apply_ss_rules.py from the final tax table; tests/test_state_social_security_rules.py fails if it differs
# from the engine's copy when that is next to this one).  The float port of the decision function of the retirement and back-test engines (retirement/state_social_security.py: `decide`).
SS_FILE = os.path.join(_REF, "state_social_security_rules_2026.json")
_SS = {}


def ss_rules():
    """{state: entry} of the compiled file, or None when the file is absent (the caller then keeps the old assumption, flagged)"""
    if "r" not in _SS:
        _SS["r"] = None
        if os.path.exists(SS_FILE):
            with open(SS_FILE, encoding="utf-8") as f:
                _SS["r"] = json.load(f)["states"]
    return _SS["r"]


def ss_subtraction(state, fs, taxable_ss, agi, n_filers, n65, benefits=None, provisional=None, first_base=None, ages=None, benefits_by_person=None):
    """-> (the part of the federally taxed Social Security that the state does not tax, outcome).
    outcome: subtracted | nothing_taxed_federally | no_tax | taxed_as_federal | agi_above_limit | limit_missing | age_condition_not_met | conditional_not_modelled | not_in_data | conflict | rules_file_missing.
    `agi` is the federal AGI of the year (it contains the taxable Social Security); `n_filers` = 1, or 2 on a joint return; `n65` = how many of them are 65 or older (each counts as 65: the baseline holds the count, not the ages)."""
    rules = ss_rules()
    if rules is None:
        return taxable_ss, "rules_file_missing"
    entry = rules.get(state)
    action = entry["action"] if entry else "not_in_data"
    full = (taxable_ss, "subtracted") if taxable_ss > 0 else (0.0, "nothing_taxed_federally")
    if action == "subtract":
        return full
    if action in ("no_tax", "taxed_as_federal", "conditional_not_modelled", "not_in_data", "conflict", "credit_in_state_calculator"):
        return 0.0, action
    if action == "subtract_if_agi_at_or_below_limit":
        limit = (entry.get("limits") or {}).get(fs)
        if limit is None:
            return 0.0, "limit_missing"
        return full if agi <= float(limit) else (0.0, "agi_above_limit")
    if action == "subtract_if_all_filers_at_or_above_age":
        if entry.get("minimum_age") is None:
            return 0.0, "limit_missing"
        return full if n65 >= n_filers else (0.0, "age_condition_not_met")
    if action in ("worksheet_ct", "worksheet_mn", "colorado_age_rule", "worksheet_vt", "ri_fra_cliff"):            # D161 (21 Nov 2026): the worksheets, float port of the tax engine  (retirement_exclusion.py)
        from . import retirement_exclusion as _rx
        if action == "worksheet_ct":
            return _rx.connecticut(entry, fs, benefits, taxable_ss, agi, provisional, first_base)
        if action == "worksheet_mn":
            return _rx.minnesota(entry, fs, taxable_ss, agi, provisional)
        if action == "worksheet_vt":                                                # D163 (21 Nov 2026): Vermont, Schedule IN-112
            return _rx.vermont(entry, fs, taxable_ss, agi)
        if action == "ri_fra_cliff":                                                # D164 (21 Nov 2026): Rhode Island, RI-1040 line 1s (full retirement age, federal AGI below the limit)
            return _rx.rhode_island(entry, fs, taxable_ss, agi, list(ages) if ages else [], benefits_by_person=benefits_by_person)
        return _rx.colorado(entry, fs, taxable_ss, agi, list(ages) if ages else [65] * n65 + [0] * max(0, n_filers - n65))
    raise ValueError("unknown Social Security action %r" % (action,))


SS_FLAGS = {
    "taxed_as_federal": "state_social_security_taxed_as_federal:%s (the state taxes the benefits the federal return taxes; nothing subtracted)",
    "agi_above_limit": "state_social_security_not_exempt_above_the_agi_limit:%s (the exemption is all or nothing at the state's federal-AGI limit; nothing subtracted)",
    "limit_missing": "state_social_security_limit_missing:%s (nothing subtracted; the state tax may be overstated)",
    "age_condition_not_met": "state_social_security_exemption_needs_every_filer_65_or_older:%s (the rule for younger filers is not modelled; nothing subtracted; the state tax may be overstated)",
    "conditional_not_modelled": "state_social_security_rule_not_modelled:%s (a phase-out, worksheet or credit; nothing subtracted; the state tax may be overstated)",
    "not_in_data": "state_social_security_rule_not_in_tax_data:%s (nothing subtracted; the state tax may be overstated)",
    "conflict": "state_social_security_rule_conflict:%s (the tax data and the state record disagree; nothing subtracted)",
    "partial": "state_social_security_partly_subtracted_by_the_state_worksheet:%s (Connecticut, Minnesota or Colorado 55-64: the worksheet of the instructions, D161)",
    "worksheet_inputs_missing": "state_social_security_worksheet_inputs_missing:%s (nothing subtracted; the state tax may be overstated)",
    "age_unknown": "state_social_security_ages_unknown:%s (nothing subtracted; the state tax may be overstated)",
    "credit_in_state_calculator": "state_social_security_not_subtracted_the_state_gives_a_credit_instead:%s (Utah: the Social Security benefits credit or the retirement credit, applied by the state tax)",
    "rules_file_missing": "state_social_security_rules_file_missing:%s (reference/state/state_social_security_rules_2026.json: Social Security assumed exempt as before)",
}


def ss_flag(state, outcome):
    """the flag for an outcome that needs one (an exempting state, no tax, or no benefits taxed need none)"""
    return (SS_FLAGS[outcome] % state) if outcome in SS_FLAGS else None
