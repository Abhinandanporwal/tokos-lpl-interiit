"""How each state treats Social Security (RE-159, extended in  by RE-161), read from the project's OWN data; nothing is typed in by hand.

Why: the tax engine's state calculator starts from federal AGI, and federal AGI contains the part of Social Security that is taxed federally (up to 85%).  Most states do not tax Social Security.
The calculator takes the state's own subtractions from the caller (`attested["subtractions"]`), and the adapter (tax_real.py) used to give it none, so a Social Security recipient in an exempting state
paid state tax on money the state does not tax ( and).   subtracts the federally taxed part where the data says the state exempts it.

Two sources, both the project's, and the answer must be unambiguous:
  1. the final tax table, `inputs/TAX_DATA_FINAL/tax/ENGINE/current_values.csv`: the recommended rows with param `social_security_treatment` and one of the exact CODE values below (topic ST-06);
  2. the tax engine's state record (`state_rules.rules[state].provisions`): a provision with code `social_security_treatment` and the description `fully_exempt` (Illinois, Kansas, Louisiana).
A state with no such statement in either source gets NOTHING subtracted and a note (action `not_in_data`): the engine does not guess.  Two statements that contradict each other give action `conflict`: nothing subtracted.
States with no individual income tax give `no_tax` (nothing to subtract).

 (RE-161, 20 Nov 2026) adds the rules the table now states for ten more states, in four more codes:
  social_security_taxed_as_federal                          action taxed_as_federal: nothing to subtract, the state taxes what the federal return taxes (Montana)
  social_security_exempt_if_federal_agi_at_or_below_limit   action subtract_if_agi_at_or_below_limit: all or nothing against the rows of param `social_security_exemption_agi_at_or_below`, by filing status (New Mexico)
  social_security_exempt_if_all_filers_at_or_above_age      action subtract_if_all_filers_at_or_above_age: full subtraction when every filer is at or above the age of param `social_security_exemption_minimum_age` (Colorado)
  social_security_conditional_not_modelled                  action conditional_not_modelled: the rule needs a phase-out or a worksheet that is not modelled; nothing subtracted, flagged (Connecticut, Minnesota)
`decide` is a pure function (no engine, no file): the back-test adapter carries a byte for byte copy of this module and both must give the same answer."""
import csv
import functools
import pathlib
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

ROOT = pathlib.Path(__file__).resolve().parent.parent
TABLE = ROOT / "inputs" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv"
PARAM = "social_security_treatment"
AGI_LIMIT_PARAM = "social_security_exemption_agi_at_or_below"
AGE_PARAM = "social_security_exemption_minimum_age"
#  (21 Nov 2026): the figures of the three worksheet states, all data rows (formulas: the official instructions read on 21 Nov 2026, see the functions below)
WS_PARAMS = {"CT": ("social_security_full_exemption_agi_below",), "MN": ("social_security_subtraction_phaseout_start", "ss_worksheet_base_amount", "ss_alternate_max_subtraction"),
             "CO": ("social_security_exemption_agi_at_or_below_age_55_to_64", "social_security_subtraction_limit_under65"),
             "VT": ("social_security_exemption_full_agi_below", "social_security_exemption_zero_agi_at", "social_security_exemption_phaseout_width")}
ALL_WS_PARAMS = frozenset(p for ps in WS_PARAMS.values() for p in ps)
# M-069: Rhode Island's Social Security limits are rows of the shared param `threshold` (the pension rows carry the same figures): picked by row id, checked by state, parameter, filing status and tax year
RI_SS_ROWS = {"E007697": "hoh", "E007699": "mfj", "E007701": "mfs", "E007704": "single"}
# the exact code values the table uses (a free-text row, a quotation of a form line, is never read as a rule)
SUBTRACT_CODES = frozenset({"social_security_exempt_from_state_tax", "subtract_federally_taxed_social_security", "federally_taxed_portion_subtracted", "exempt_in_2025"})
NO_TAX_CODES = frozenset({"no_state_individual_income_tax"})
TAXED_AS_FEDERAL_CODE = "social_security_taxed_as_federal"
AGI_LIMIT_CODE = "social_security_exempt_if_federal_agi_at_or_below_limit"
AGE_CODE = "social_security_exempt_if_all_filers_at_or_above_age"
NOT_MODELLED_CODE = "social_security_conditional_not_modelled"
CONDITIONAL_CODES = frozenset({TAXED_AS_FEDERAL_CODE, AGI_LIMIT_CODE, AGE_CODE, NOT_MODELLED_CODE})
ALL_CODES = SUBTRACT_CODES | NO_TAX_CODES | CONDITIONAL_CODES
ACTION_OF_CODE = {TAXED_AS_FEDERAL_CODE: "taxed_as_federal", AGI_LIMIT_CODE: "subtract_if_agi_at_or_below_limit", AGE_CODE: "subtract_if_all_filers_at_or_above_age", NOT_MODELLED_CODE: "conditional_not_modelled"}
ENGINE_CODE = "social_security_treatment"
ENGINE_EXEMPT = "fully_exempt"
ZERO = Decimal(0)


def use_table(path):
    """point the module at another copy of the final table: the back-test engine finds the tax engine's own copy (this file is a byte for byte copy there)"""
    global TABLE
    TABLE = pathlib.Path(path)
    _table.cache_clear()


@functools.lru_cache(maxsize=1)
def _table():
    """([treatment rows by state], {(state, param): {filing status: Decimal}}) from the recommended rows of the table"""
    rows, params = {}, {}
    with open(TABLE, encoding="utf-8-sig", newline="") as f:
        for x in csv.DictReader(f):
            if x["recommended"] != "1" or len(x["jurisdiction"]) != 2:
                continue
            if x["param"] == PARAM and x["value"] in ALL_CODES:
                rows.setdefault(x["jurisdiction"], []).append(x)
            elif x["row_id"] in RI_SS_ROWS and (x["jurisdiction"], x["param"], x["filing_status"], x["tax_year"]) == ("RI", "threshold", RI_SS_ROWS[x["row_id"]], "2025"):
                params.setdefault(("RI", "ri_ss_limit"), {}).setdefault(x["filing_status"], []).append(Decimal(x["value"]))
            elif x["param"] in (AGI_LIMIT_PARAM, AGE_PARAM) or (x["param"] in ALL_WS_PARAMS and x["param"] in WS_PARAMS.get(x["jurisdiction"], ())):
                params.setdefault((x["jurisdiction"], x["param"]), {}).setdefault(x["filing_status"], []).append(Decimal(x["value"]))
    return rows, params


def data_rows():
    """{state: [row,...]}: the recommended rows of the table with the param `social_security_treatment` and a code value."""
    return _table()[0]


def _param(state, name):
    """{filing status: Decimal} of a numeric param, or None when a status has two different recommended values (never guessed)"""
    got = _table()[1].get((state, name), {})
    out = {}
    for fs, vals in got.items():
        if len(set(vals)) != 1:
            return None
        out[fs] = vals[0]
    return out


# ----: Connecticut, Minnesota and Colorado ages 55 to 64.  The functions below are a copy of annual_tax/state_tax/ss_worksheets.py of the tax engine  (a test compares them).
ONE = Decimal(1)


def _d(x):
    return x if isinstance(x, Decimal) else Decimal(str(x))


def _pick(table, filing, div=ONE):
    if not table:
        return None
    v = table.get(filing)
    return None if v is None else _d(v) / div


def connecticut(entry, filing, benefits, taxable, agi, provisional, first_base, limit_divisor=1):
    """Line 41: all of the federally taxed benefits when the AGI is below the limit; otherwise taxable less 25 percent of the lesser of the benefits and (provisional income less the first base)."""
    taxable = _d(taxable)
    if taxable <= 0:
        return ZERO, 'nothing_taxed_federally'
    limit = _pick(entry.get('limits'), filing, _d(limit_divisor))
    if limit is None or agi is None:
        return ZERO, 'limit_missing'
    if _d(agi) < limit:
        return taxable, 'subtracted'
    if benefits is None or provisional is None or first_base is None:
        return ZERO, 'worksheet_inputs_missing'
    a, b = _d(benefits), _d(provisional) - _d(first_base)          # lines A and B of the worksheet (B: line 9 of the federal worksheet, or line 7 for a separate filer who lived with the spouse; the base is 0 then)
    if a <= 0 or b <= 0:
        return ZERO, 'partial'
    d = min(a, b) * _d(entry.get('rate', '0.25'))
    f = max(ZERO, taxable - d)
    return f, 'partial'


def minnesota(entry, filing, taxable, agi, provisional, limit_divisor=1):
    """Schedule M1M line 14: all of the taxable benefits below the AGI threshold; otherwise the greater of the simplified method (steps 1-8, 29) and the alternative method (steps 9-28)."""
    taxable = _d(taxable)
    if taxable <= 0:
        return ZERO, 'nothing_taxed_federally'
    div = _d(limit_divisor)
    thr = _pick(entry.get('thresholds'), filing, div)
    if thr is None or agi is None:
        return ZERO, 'limit_missing'
    agi = _d(agi)
    if agi < thr:
        return taxable, 'subtracted'
    c = entry['constants']
    divisor = _d(c['divisor_married_separate'] if filing == 'mfs' else c['divisor']) / div
    steps = ((agi - thr) / divisor).to_integral_value(rounding=ROUND_CEILING)        # step 4: round up to a whole number
    steps = min(steps, _d(c['max_steps']))
    share = steps * _d(c['step_rate'])                                               # step 5
    simplified = max(ZERO, taxable - share * taxable)                                # steps 7, 8 and 29 (step 26, the Tier 1 railroad amount, taken as 0)
    alternative = ZERO
    base, top = _pick(entry.get('alternative_base'), filing, div), _pick(entry.get('alternative_max'), filing, div)
    if base is not None and top is not None and provisional is not None:
        s21 = max(ZERO, _d(provisional) - base)                                      # steps 19 to 21 (the student loan interest add-back of step 18 is taken as 0)
        s24 = max(ZERO, top - _d(c['alternative_rate']) * s21)                       # steps 22 to 24
        alternative = min(s24, taxable)                                              # steps 25 to 28
    best = max(simplified, alternative)
    return best, ('subtracted' if best >= taxable else 'partial')


def colorado(entry, filing, taxable, agi, ages, limit_divisor=1):
    """All filers 65 or older: all of the federally taxed benefits. All filers 55 to 64: all of it when the AGI is at or below the limit, else up to the cap (the cap is the one the pension subtraction shares)."""
    taxable = _d(taxable)
    if taxable <= 0:
        return ZERO, 'nothing_taxed_federally'
    if not ages:
        return ZERO, 'age_unknown'
    full_age, low_age = entry['minimum_age'], entry['conditional_minimum_age']
    if all(a >= full_age for a in ages):
        return taxable, 'subtracted'
    if all(low_age <= a < full_age for a in ages):
        div = _d(limit_divisor)
        limit = _pick(entry.get('age_55_64_limits'), filing, div)
        if limit is None or agi is None:
            return ZERO, 'limit_missing'
        if _d(agi) <= limit:
            return taxable, 'subtracted'
        cap = _d(entry['cap_above_limit']) / div * len(ages)
        return min(taxable, cap), 'partial'
    return ZERO, 'age_condition_not_met'


def vermont(entry, filing, taxable, agi, limit_divisor=1):
    """Schedule IN-112 worksheet: the whole taxable Social Security is exempt below the lower AGI amount, none from the upper amount, and in between the share (upper - AGI) / 10,000 rounded to two decimals."""
    taxable = _d(taxable)
    if taxable <= 0:
        return ZERO, 'nothing_taxed_federally'
    div = _d(limit_divisor)
    lo, hi = _pick(entry.get('full_below'), filing, div), _pick(entry.get('zero_at'), filing, div)
    if lo is None or hi is None or agi is None:
        return ZERO, 'limit_missing'
    agi = _d(agi)
    if agi < lo:
        return taxable, 'subtracted'
    if agi >= hi:
        return ZERO, 'agi_above_limit'
    share = min(ONE, ((hi - agi) / (_d(entry['width']) / div)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
    return taxable * share, 'partial'


def rhode_island(entry, filing, taxable, agi, ages, limit_divisor=1, benefits_by_person=None):
    """RI-1040 line 1s (M-069): the taxable Social Security of each person who has reached full retirement age is subtracted while the federal AGI is LESS than the limit of the filing status; on a joint return only the spouses at full retirement age count (the benefits are split equally: the split is not known)."""
    taxable = _d(taxable)
    if taxable <= 0:
        return ZERO, 'nothing_taxed_federally'
    if not ages:
        return ZERO, 'age_unknown'
    fra = int(entry['full_retirement_age'])
    eligible = sum(1 for a in ages if a is not None and a >= fra)
    if eligible == 0:
        return ZERO, 'age_condition_not_met'
    lim = _pick(entry.get('limits'), filing, _d(limit_divisor))
    if lim is None or agi is None:
        return ZERO, 'limit_missing'
    if _d(agi) >= lim:
        return ZERO, 'agi_above_limit'
    if eligible == len(ages):
        return taxable, 'subtracted'
    if benefits_by_person is not None and len(benefits_by_person) == len(ages) and sum(_d(x) for x in benefits_by_person) > 0:       # M-071: line 9 / line 8 of the worksheet, the benefits of the person at full retirement age over all benefits
        total = sum(_d(x) for x in benefits_by_person)
        mine = sum(_d(x) for a, x in zip(ages, benefits_by_person) if a is not None and a >= fra)
        if mine <= 0:
            return ZERO, 'age_condition_not_met'
        return taxable * mine / total, 'partial'
    return taxable * eligible / len(ages), 'partial'

SIDES = frozenset({'single', 'mfs', 'mfj', 'qss', 'hoh'})


def _worksheet(state, info):
    """turn the conditional entry of CT, MN and CO into the worksheet entry the functions read; leaves the entry alone when a figure is missing (nothing is guessed)"""
    if state == 'CT' and info['action'] == 'conditional_not_modelled':
        lim = _param(state, 'social_security_full_exemption_agi_below')
        if lim and set(lim) >= SIDES:
            info.update(action='worksheet_ct', limits=lim, rate=Decimal('0.25'))
    elif state == 'MN' and info['action'] == 'conditional_not_modelled':
        thr, base, top = (_param(state, p) for p in WS_PARAMS['MN'])
        if thr and base and top and all(set(x) >= SIDES for x in (thr, base, top)):
            info.update(action='worksheet_mn', thresholds=thr, alternative_base=base, alternative_max=top,
                        constants={'divisor': '4000', 'divisor_married_separate': '2000', 'max_steps': '10', 'step_rate': '0.10', 'alternative_rate': '0.20'})
    elif state == 'CO' and info['action'] == 'subtract_if_all_filers_at_or_above_age':
        lim, cap = _param(state, WS_PARAMS['CO'][0]), _param(state, WS_PARAMS['CO'][1])
        if lim and cap and set(cap) == {'all'} and set(lim) >= {'single', 'mfj'}:
            info.update(action='colorado_age_rule', conditional_minimum_age=55, age_55_64_limits=lim, cap_above_limit=cap['all'])
    elif state == 'VT' and info['action'] == 'conditional_not_modelled':
        full, zero, width = (_param(state, p) for p in WS_PARAMS['VT'])
        if full and zero and width and all(set(x) >= SIDES for x in (full, zero)) and set(width) == {'all'}:
            info.update(action='worksheet_vt', full_below=full, zero_at=zero, width=width['all'])
    elif state == 'RI' and info['action'] == 'not_in_data':                       # M-069: the full-retirement-age rule with a federal AGI limit; a qualifying widow(er) has the joint limit
        lim = _param(state, 'ri_ss_limit')
        if lim and set(lim) == {'single', 'mfj', 'mfs', 'hoh'}:
            lim = dict(lim, qss=lim['mfj'])
            info.update(action='ri_fra_cliff', limits=lim, full_retirement_age=67)
    elif state == 'UT' and info['action'] == 'conditional_not_modelled':          # M-069: the Social Security benefits credit is applied by the state calculator
        info.update(action='credit_in_state_calculator')


def treatment(state, provisions=()):
    """{"action": "subtract" | "no_tax" | "taxed_as_federal" | "subtract_if_agi_at_or_below_limit" | "subtract_if_all_filers_at_or_above_age" | "conditional_not_modelled" | "not_in_data" | "conflict",
    "source": str, "row_ids": [...], "data_codes": [...], "engine_description": str | None, "limits": {filing: Decimal} (AGI rule only), "minimum_age": int (age rule only)}.
    `provisions` = the state's provisions from the tax engine's state record (a list of dicts), or empty."""
    rows = data_rows().get(state, [])
    codes = sorted({r["value"] for r in rows})
    ids = sorted(r["row_id"] for r in rows)
    eng = [p for p in (provisions or ()) if isinstance(p, dict) and p.get("code") == ENGINE_CODE]
    eng_text = str(eng[0].get("description")) if eng else None
    eng_exempt = bool(eng) and all(str(p.get("description")) == ENGINE_EXEMPT for p in eng)
    info = {"action": "not_in_data", "source": "none", "row_ids": ids, "data_codes": codes, "engine_description": eng_text}
    if len(codes) > 1:
        info.update(action="conflict", source="the final tax table gives several different codes")
        return info
    if codes:
        code = codes[0]
        data_action = "subtract" if code in SUBTRACT_CODES else "no_tax" if code in NO_TAX_CODES else ACTION_OF_CODE[code]
        if data_action != "subtract" and eng_exempt:
            info.update(action="conflict", source="the tax table says %s, the tax engine's record says fully exempt" % ("no income tax" if data_action == "no_tax" else code))
            return info
        info.update(action=data_action, source="the final tax table" + (" and the tax engine's state record" if (eng_exempt and data_action == "subtract") else ""))
        if data_action == "subtract_if_agi_at_or_below_limit":
            info["limits"] = _param(state, AGI_LIMIT_PARAM)
        elif data_action == "subtract_if_all_filers_at_or_above_age":
            ages = _param(state, AGE_PARAM)
            vals = set(ages.values()) if ages else set()
            info["minimum_age"] = int(next(iter(vals))) if len(vals) == 1 else None
        _worksheet(state, info)
        return info
    if eng_exempt:
        info.update(action="subtract", source="the tax engine's state record")
    _worksheet(state, info)                                                     # M-069: a state with no code row can still have a rule built from rows (Rhode Island)
    return info


def decide(info, filing, taxable_benefits, federal_agi, ages, limit_divisor=Decimal(1), benefits=None, provisional=None, first_base=None, benefits_by_person=None):
    """(amount to subtract from the state base, outcome).  The caller must know the outcome: nothing is hidden.
    `taxable_benefits` = the Social Security the federal return taxed (Decimal); `federal_agi` = the year's federal AGI (Decimal, it includes the taxable Social Security); `ages` = every filer's age at the end of the year;
    `limit_divisor` = the price level when the amounts fixed by statute are held in nominal dollars against real-dollar income (RE-154), else 1.
    outcomes: subtracted | nothing_taxed_federally | no_tax | taxed_as_federal | agi_above_limit | limit_missing | age_condition_not_met | age_unknown | conditional_not_modelled | not_in_data | conflict."""
    action = info["action"]
    full = (taxable_benefits, "subtracted") if taxable_benefits > 0 else (ZERO, "nothing_taxed_federally")
    if action == "subtract":
        return full
    if action in ("no_tax", "taxed_as_federal", "conditional_not_modelled", "not_in_data", "conflict", "credit_in_state_calculator"):
        return ZERO, action
    if action == "subtract_if_agi_at_or_below_limit":
        limit = (info.get("limits") or {}).get(filing)
        if limit is None or federal_agi is None:
            return ZERO, "limit_missing"
        limit = (limit / limit_divisor).quantize(Decimal("0.01"))
        return full if federal_agi <= limit else (ZERO, "agi_above_limit")
    if action == "subtract_if_all_filers_at_or_above_age":
        minimum = info.get("minimum_age")
        if minimum is None or not ages:
            return ZERO, "age_unknown"
        return full if all(a >= minimum for a in ages) else (ZERO, "age_condition_not_met")
    if action == "worksheet_ct":                                  #: `benefits` = gross benefits, `provisional` = provisional income, `first_base` = the first federal base amount of the filer
        return connecticut(info, filing, benefits, taxable_benefits, federal_agi, provisional, first_base, limit_divisor)
    if action == "worksheet_mn":
        return minnesota(info, filing, taxable_benefits, federal_agi, provisional, limit_divisor)
    if action == "colorado_age_rule":
        return colorado(info, filing, taxable_benefits, federal_agi, ages, limit_divisor)
    if action == "worksheet_vt":
        return vermont(info, filing, taxable_benefits, federal_agi, limit_divisor)
    if action == "ri_fra_cliff":                                  # M-069 
        return rhode_island(info, filing, taxable_benefits, federal_agi, ages, limit_divisor, benefits_by_person)
    raise ValueError("unknown Social Security action %r" % (action,))
