"""State Social Security worksheets that need more than the federal taxable amount (tax engine, 21 Nov 2026): Connecticut, Minnesota, Colorado ages 55 to 64.

Pure Decimal functions; every figure comes from the `entry` of state_social_security_rules_2026.json (data rows), the formulas from the official instructions read on 21 Nov 2026:
  Connecticut  Form CT-1040 instructions (Rev. 12/25), Line 41 and the Social Security Benefit Adjustment Worksheet (page 23/24)
  Minnesota    Schedule M1M 2026 draft, line 14 and the Worksheet for line 14 (steps 1 to 30)
  Colorado     DR 0104 booklet 2025, Social Security subtraction (line 3) for taxpayers 55 to 64 and the cap shared with the pension subtraction (the cap sharing itself is in retirement_exclusion.py)
Inputs (all Decimal): `benefits` = the gross benefits received, `taxable` = the benefits the federal return taxed, `agi` = federal AGI (including the taxable benefits), `provisional` = the federal provisional income
(AGI before the benefits + tax-exempt interest + half the benefits, the figure of the federal worksheet), `first_base` = the first federal base amount used for the filer (25,000 / 32,000 / 0).
Each function returns (amount subtracted from the state base, outcome).  Outcomes: subtracted | partial | nothing_taxed_federally | limit_missing | age_unknown | age_condition_not_met | worksheet_inputs_missing.
Known simplifications (named, not hidden): Minnesota step 18 (the student loan interest add-back) and step 26 (Tier 1 railroad retirement in M1M line 19) are taken as zero; Connecticut's Line B for a married-separate filer who lived with the spouse is the
provisional income itself (federal base 0), which is what the formula below gives; Colorado with two filers of different age groups is not split (the benefits of each person are not known): nothing is subtracted and the outcome says so."""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

ZERO = Decimal(0)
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
