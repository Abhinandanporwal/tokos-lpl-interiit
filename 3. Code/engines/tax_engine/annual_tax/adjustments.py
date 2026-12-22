"""Three pure calculators with full 2026 data behind them (added 19 Nov 2026, D-031). Every figure is a row of the final data (via `itemized_deduction.figure`: the 2026 row first, else the latest earlier year, flagged).

  student_loan_interest_deduction   above-the-line, up to 2,500 (row E012168), phased out between the modified-AGI start and end of the filing-status column (single column also for head of household and surviving spouse;
                                    a married-separate filer may not claim it): deduction = min(2,500, interest paid) x (end - MAGI) / (end - start) inside the range, nothing at or above the end.
  itemized_overall_limitation       the 2/37 reduction of itemized deductions for the 37% bracket (rate row E011245 = 0.054, taxable-income threshold rows E011246..E011250): reduction = rate x min(itemized deductions,
                                    taxable income over the threshold), taxable income taken after the itemized deduction and before the QBI deduction (flagged).
  early_distribution_tax            the additional 10% (rows E013739..E013741, tier 3) on a taxable distribution taken before age 59.5 (row E033480, tier 4), with NO exception applied: the persona holds no exception facts
                                    (disability, SEPP, first home...), so the result is the tax WITHOUT any exception and says so.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import itemized_deduction as _data

D = Decimal
ZERO = D(0)
_data.PARAMS = tuple(dict.fromkeys(_data.PARAMS + ('student_loan_interest_max_deduction', 'student_loan_interest_phaseout_start_modified_agi', 'student_loan_interest_phaseout_end_modified_agi',
                                                   'overall_itemized_deduction_reduction_rate', 'overall_itemized_deduction_taxable_income_threshold', 'early_distribution_rate_all', 'early_distribution_age_all')))
_data._CACHE.pop('rows', None)                                   # the row cache is rebuilt with the added parameters
STATUS = {'single': 'single', 'married_joint': 'mfj', 'married_separate': 'mfs', 'head_of_household': 'hoh', 'qualifying_surviving_spouse': 'qss', 'mfj': 'mfj', 'mfs': 'mfs', 'hoh': 'hoh', 'qss': 'qss'}


def _need(param: str, filing: str) -> dict[str, Any]:
    f = _data.figure(param, filing)
    if f is None:
        raise ValueError('%s is missing from the final data for %s' % (param, filing))
    return f


def _money(name: str, value: Any, *, signed: bool = False) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or (not signed and value < 0):
        raise ValueError(name + ' must be a finite' + ('' if signed else ' nonnegative') + ' Decimal')
    return value


def student_loan_interest_deduction(filing_status: str, magi: Decimal, interest_paid: Decimal) -> dict[str, Any]:
    f = STATUS[filing_status]
    _money('magi', magi, signed=True)
    _money('interest_paid', interest_paid)
    if f == 'mfs':
        return {'amount': ZERO, 'flags': ['student_loan_interest_not_allowed_married_separate'], 'rows': []}
    col = 'mfj' if f == 'mfj' else 'single'                         # the data's columns are "joint" and "all other returns"
    mx, start, end = (_need(p, col) for p in ('student_loan_interest_max_deduction', 'student_loan_interest_phaseout_start_modified_agi', 'student_loan_interest_phaseout_end_modified_agi'))
    base = min(mx['value'], interest_paid)
    if magi <= start['value']:
        amount = base
    elif magi >= end['value']:
        amount = ZERO
    else:
        amount = base * (end['value'] - magi) / (end['value'] - start['value'])
    flags = [x for x in ('student_loan_interest_max_deduction is the tax year %s figure' % mx['tax_year'] if not mx['is_2026_law'] else None,) if x]
    return {'amount': amount, 'flags': flags, 'rows': [mx['row_id'], start['row_id'], end['row_id']], 'base_before_phaseout': base, 'phaseout_start': start['value'], 'phaseout_end': end['value']}


def itemized_overall_limitation(filing_status: str, itemized: Decimal, taxable_income: Decimal) -> dict[str, Any]:
    f = STATUS[filing_status]
    _money('itemized', itemized)
    _money('taxable_income', taxable_income, signed=True)
    rate, threshold = _need('overall_itemized_deduction_reduction_rate', f), _need('overall_itemized_deduction_taxable_income_threshold', f)
    over = max(ZERO, taxable_income - threshold['value'])
    reduction = rate['value'] * min(itemized, over)
    return {'reduction': reduction, 'limited_amount': itemized - reduction, 'rate': rate['value'], 'threshold': threshold['value'], 'rows': [rate['row_id'], threshold['row_id']],
            'flags': ['overall_limitation_uses_taxable_income_after_the_itemized_deduction_before_qbi'] if reduction > 0 else []}


def early_distribution_tax(age: Decimal, taxable_distribution: Decimal) -> dict[str, Any]:
    _money('age', age)
    _money('taxable_distribution', taxable_distribution)
    rate, limit = _need('early_distribution_rate_all', 'single'), _need('early_distribution_age_all', 'single')
    applies = age < limit['value'] and taxable_distribution > 0
    flags = ['no_exception_applied:the_persona_holds_no_exception_facts (disability, SEPP, first home, medical, QCD...)'] if applies else []
    if not limit['is_2026_law'] or rate['tier'] != '1':
        flags.append('early_distribution_rate_tier_%s_age_row_tier_%s' % (rate['tier'], limit['tier']))
    return {'amount': rate['value'] * taxable_distribution if applies else ZERO, 'applies': applies, 'rate': rate['value'], 'age_limit': limit['value'], 'rows': [rate['row_id'], limit['row_id']], 'flags': flags}
