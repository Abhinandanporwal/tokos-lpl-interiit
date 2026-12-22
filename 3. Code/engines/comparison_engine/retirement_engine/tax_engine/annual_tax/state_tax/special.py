"""State rules that need more than the general state record (tax engine, 21 Nov 2026, round M-069): Alabama and Utah.

The general calculator (`resident.py`) works from one record per state: a standard deduction (fixed amount), an exemption and a rate schedule. Two states cannot be written that way:
  Alabama  a standard deduction that slides with the Alabama AGI (Form 40 page 9 chart), a dependent exemption by Alabama AGI band (page 8) and the deduction of the federal income tax paid (line 12).
  Utah     no deduction and no exemption against income: the tax is 4.5 percent of the Utah taxable income, and the relief is CREDITS: the taxpayer tax credit (6 percent of the federal deduction plus 2,111 per dependent, phased out
           at 1.3 percent of the income above a base), the Social Security benefits credit and the retirement credit (the larger of them; they cannot be claimed together) and the military retirement credit.
Every figure is a row of the final tax table (tools/apply_special_state_rules.py writes `data/state_special_rules_2026.json` from the rows E034370 and following). Pure Decimal functions.
All amounts are the tax year 2025 figures of the official booklets (the 2026 booklets do not exist yet); the caller flags them as such through the notes returned here.
"""
from __future__ import annotations

import json
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path

ZERO = Decimal(0)
FILE = Path(__file__).resolve().parent / 'data' / 'state_special_rules_2026.json'
_CACHE: dict = {}


def special_rules() -> dict:
    """{state: rule} (empty when the file is absent)"""
    if 'r' not in _CACHE:
        _CACHE['r'] = json.loads(FILE.read_text(encoding='utf-8'))['states'] if FILE.exists() else {}
    return _CACHE['r']


def _d(x):
    return x if isinstance(x, Decimal) else Decimal(str(x))


def whole_dollars(x: Decimal) -> Decimal:
    """Alabama's chart and bands are read on a return in whole dollars"""
    return _d(x).to_integral_value(rounding=ROUND_HALF_UP)                  # not quantize: the calculator runs with the Inexact trap on, and quantize signals Inexact when it drops digits


def al_standard_deduction(rule: dict, filing: str, state_agi: Decimal, divisor=Decimal(1)):
    """-> (amount, gap or None).  The Form 40 chart: the maximum up to the flat AGI, then one reduction per AGI step (the AGI rounded to whole dollars), never below the floor."""
    col = rule['standard_deduction']['by_status'].get(filing)
    if col is None:
        return None, 'standard_deduction_chart_filing_status_unavailable'
    div = _d(divisor)
    mx, floor, per = _d(col['maximum']['value']) / div, _d(col['floor']['value']) / div, _d(col['reduction_per_step']['value']) / div
    flat, step = _d(col['flat_up_to_agi']['value']) / div, _d(col['agi_step']['value']) / div
    agi = whole_dollars(state_agi)
    if agi <= flat:
        return mx, None
    steps = ((agi - flat) / step).to_integral_value(rounding=ROUND_CEILING)
    return max(floor, mx - per * steps), None


def al_dependent_exemption(rule: dict, state_agi: Decimal, divisor=Decimal(1)) -> Decimal:
    """the amount PER DEPENDENT by Alabama AGI band (Form 40 page 8: 0 - 50,000: 1,000; 50,001 - 100,000: 500; over 100,000: 300)"""
    div = _d(divisor)
    agi = whole_dollars(state_agi)
    for band in rule['dependent_exemption_by_state_agi']:
        up = band['agi_not_over']
        if up is None or agi <= _d(up) / div:
            return _d(band['amount']) / div
    return ZERO


def utah_taxpayer_credit(rule: dict, filing: str, utah_taxable_income: Decimal, federal_deduction: Decimal, dependents: int, state_tax_in_itemized: Decimal = ZERO, divisor=Decimal(1)):
    """TC-40 lines 11 to 20: 6 percent of (federal deduction + 2,111 per dependent - state income tax in the itemized deductions), less 1.3 percent of the Utah taxable income above the base amount; not below zero."""
    c, div = rule['taxpayer_credit'], _d(divisor)
    base = c['phaseout_base'].get(filing)
    if base is None:
        return None
    line15 = max(ZERO, _d(federal_deduction) + _d(c['dependent_exemption']['value']) / div * int(dependents) - _d(state_tax_in_itemized))
    initial = line15 * _d(c['rate']['value'])
    phase = max(ZERO, _d(utah_taxable_income) - _d(base['value']) / div) * _d(c['phaseout_rate']['value'])
    return max(ZERO, initial - phase)


def utah_other_credits(rule: dict, filing: str, utah_taxable_income: Decimal, taxable_social_security: Decimal, retirement_credit_people: int, military_retirement: Decimal,
                       tax_exempt_interest: Decimal = ZERO, divisor=Decimal(1)):
    """-> (credit, which, notes).  The retirement credit (code 18: up to 450 per person born on or before 31 Dec 1952, less 2.5 percent of the income above the threshold) cannot be taken together with the Social Security credit (AH) or the military credit (AJ):
    the taxpayer takes whichever is larger (the Social Security credit is 4.5 percent of the taxable benefits less 2.5 percent of the income above its threshold)."""
    div, notes = _d(divisor), []
    income = _d(utah_taxable_income) + _d(tax_exempt_interest)
    ss = ZERO
    sc = rule['social_security_credit']
    thr = sc['income_threshold'].get(filing)
    if _d(taxable_social_security) > 0 and thr is not None:
        ss = max(ZERO, _d(taxable_social_security) * _d(sc['rate']['value']) - max(ZERO, income - _d(thr['value']) / div) * _d(sc['reduction_rate']['value']))
    mil = _d(military_retirement) * _d(rule['military_retirement_credit']['rate']['value']) if _d(military_retirement) > 0 else ZERO
    ret = ZERO
    rc = rule['retirement_credit']
    rthr = rc['income_threshold'].get(filing)
    if retirement_credit_people > 0 and rthr is not None:
        ret = max(ZERO, _d(rc['maximum_per_person']['value']) / div * int(retirement_credit_people) - max(ZERO, income - _d(rthr['value']) / div) * _d(rc['reduction_rate']['value']))
    if ret > ss + mil:
        return ret, 'retirement_credit', notes
    if ss + mil > 0:
        return ss + mil, 'social_security_and_military_credits', notes
    return ZERO, 'none', notes


def michigan_allowance(rule: dict, filing: str, dependents: int, blind_count, aged_or_blind_count: int):
    """-> (exemption allowance, notes).  Michigan (MI-1040 line 9, 2025 booklet): one exemption allowance for each filer (two on a joint return) and each dependent, plus the special exemption for each blind (deaf, disabled) filer. Age 65 gives nothing in Michigan; when only the combined age-or-blind count is known the special exemption is NOT given and the result says so."""
    per = Decimal(rule['exemption_per_person']['value'])
    count = (2 if filing == 'mfj' else 1) + int(dependents)
    allowance = per * count
    notes = []
    if blind_count:
        allowance += Decimal(rule['special_exemption']['value']) * int(blind_count)
    elif blind_count is None and aged_or_blind_count:
        notes.append('michigan_special_exemption_not_given_blindness_unknown')
    return allowance, notes


def utah_exempt(rule: dict, filing: str, federal_agi: Decimal, divisor=Decimal(1), senior_deduction=ZERO) -> bool:
    """TC-40 line 21 worksheet: a filer whose federal AGI is not more than the standard deduction (without the age and blindness additions) PLUS the federal enhanced deduction for seniors (Schedule 1-A line 37, line 3 of the worksheet) owes nothing (M-071: the senior deduction was taken as zero before)"""
    v = rule['qualified_exempt_standard_deduction'].get(filing)
    return v is not None and _d(federal_agi) <= _d(v['value']) / _d(divisor) + _d(senior_deduction)
