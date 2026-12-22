"""Itemized deductions from their components, with the 2026 SALT cap and its phase-down (added 18 Nov 2026, D-026). A pure calculator: figures in, deduction and a full account out. NOT wired into the converter (see the end).

Law figures are read from the FINAL data (TAX_DATA_FINAL/tax/ENGINE/current_values.csv): per parameter and filing status the 2026 row when there is one, else the latest earlier year (flagged "not 2026 law"), the lowest evidence tier first.
  salt_cap                 2026: 40,400 (married separate 20,200)            sec. 164(b)(7)
  salt_phasedown_threshold 2026: 505,000 (married separate 252,500) of modified AGI
  salt_phasedown_rate      30%;   salt_floor 10,000 (married separate 5,000): the phase-down never takes the cap below it
  medical_agi_floor_pct    7.5% of AGI (tax year 2025 row: flagged)
  charitable_floor_pct_agi 0.5% of AGI (2026, new sec. 170(b)(1)(I))
  mortgage_debt_limit_post_dec2017  750,000 (married separate 375,000), tax year 2025 row: flagged
The components are the persona's own (`tax_inputs.itemized_components`: mortgage interest, charitable gifts, medical expenses; `wealth.annual_property_tax`); the STATE INCOME TAX is an input (the caller takes it from the state
calculator of the same return). Per component:
  SALT      = min(cap after the phase-down, state income tax + property tax)       (the sales-tax option is not offered)
  medical   = max(0, expenses - 7.5% x AGI)
  charity   = max(0, gifts - 0.5% x AGI)            (the 60%-of-AGI limit on cash gifts is not applied: its row is undated; a gift above it is not expected here)
  mortgage  = interest x min(1, debt limit / mortgage balance)       (all debt treated as taken out after 15 Dec 2017: the lower limit; disclosed)
Not covered (disclosed in the result): the overall limitation of itemized deductions for the 37% bracket (the data has its rows: overall_itemized_deduction_reduction_rate and..._taxable_income_threshold, 2026; it needs taxable income, so a client with AGI over 500,000 is flagged and may be overstated), investment interest, casualty losses, gambling losses.

NOT WIRED: using it needs (1) the state income tax of the same return, which itself depends on the deduction (a fixed-point the converter does not iterate yet), and (2) the choice between the standard and the itemized amount,
which the caller makes through the `deduction` attestation. The function is ready for both: `itemized_deduction(...)` returns the amount and the account.
"""
from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
from typing import Any

D = Decimal
ZERO = D(0)
ROOT = Path(__file__).resolve().parents[1]
CURRENT_VALUES = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
FILING_KEY = {'single': 'single', 'married_joint': 'mfj', 'married_separate': 'mfs', 'head_of_household': 'hoh', 'qualifying_surviving_spouse': 'qss', 'mfj': 'mfj', 'mfs': 'mfs', 'hoh': 'hoh', 'qss': 'qss'}
PARAMS = ('salt_cap', 'salt_phasedown_threshold', 'salt_phasedown_rate', 'salt_floor', 'medical_agi_floor_pct', 'charitable_floor_pct_agi', 'mortgage_debt_limit_post_dec2017')
_CACHE: dict[str, Any] = {}


def _rows() -> dict[str, list[dict[str, str]]]:
    if 'rows' not in _CACHE:
        found: dict[str, list[dict[str, str]]] = {p: [] for p in PARAMS}
        if CURRENT_VALUES.exists():
            with open(CURRENT_VALUES, encoding='utf-8', newline='') as handle:
                for row in csv.DictReader(handle):
                    if row['jurisdiction'] == 'FED' and row['param'] in found and row['recommended'] == '1' and row['evidence_only'] != '1':
                        found[row['param']].append(row)
        _CACHE['rows'] = found
    return _CACHE['rows']


def figure(param: str, filing: str) -> dict[str, Any] | None:
    """The figure for a filing status: the status's own row, else a row valid for all; the 2026 row first, else the latest earlier year, then the lowest tier. None when there is no row."""
    key = FILING_KEY[filing]
    year_rank = lambda r: (0 if r['tax_year'] == '2026' else 1, -int(r['tax_year']) if r['tax_year'].isdigit() else 0, int(r['tier']))
    own = [r for r in _rows()[param] if r['filing_status'] == key]
    general = [r for r in _rows()[param] if r['filing_status'] in ('all', 'not_applicable', 'other')]
    pool = own or general
    if not pool:
        return None
    r = sorted(pool, key=year_rank)[0]
    return {'value': D(r['value']), 'row_id': r['row_id'], 'tax_year': r['tax_year'], 'tier': r['tier'], 'is_2026_law': r['tax_year'] == '2026'}


def salt_cap(filing: str, magi: Decimal) -> dict[str, Any]:
    """The SALT limit for the year after the phase-down: cap - 30% x (MAGI - threshold), never below the floor, never above the cap."""
    cap, threshold, rate, floor = (figure(p, filing) for p in ('salt_cap', 'salt_phasedown_threshold', 'salt_phasedown_rate', 'salt_floor'))
    if None in (cap, threshold, rate, floor):
        raise ValueError('a SALT figure is missing from the final data for ' + filing)
    reduction = max(ZERO, magi - threshold['value']) * rate['value']
    limit = max(floor['value'], cap['value'] - reduction) if reduction > 0 else cap['value']
    return {'limit': min(cap['value'], limit), 'cap': cap['value'], 'threshold': threshold['value'], 'rate': rate['value'], 'floor': floor['value'], 'reduction': reduction, 'rows': [x['row_id'] for x in (cap, threshold, rate, floor)]}


def itemized_deduction(*, filing_status: str, agi: Decimal, state_income_tax: Decimal, property_tax: Decimal, mortgage_interest: Decimal, mortgage_balance: Decimal | None,
                       charitable_gifts: Decimal, medical_expenses: Decimal, magi: Decimal | None = None) -> dict[str, Any]:
    """-> {'amount', 'components', 'flags', 'rows'}. All money inputs are nonnegative Decimals; `magi` defaults to the AGI."""
    for name, value in (('agi', agi), ('state_income_tax', state_income_tax), ('property_tax', property_tax), ('mortgage_interest', mortgage_interest), ('charitable_gifts', charitable_gifts), ('medical_expenses', medical_expenses)):
        if not isinstance(value, Decimal) or not value.is_finite() or (name != 'agi' and value < 0):
            raise ValueError(name + ' must be a finite nonnegative Decimal')
    salt = salt_cap(filing_status, magi if magi is not None else agi)
    med_floor, char_floor, debt = figure('medical_agi_floor_pct', filing_status), figure('charitable_floor_pct_agi', filing_status), figure('mortgage_debt_limit_post_dec2017', filing_status)
    if None in (med_floor, char_floor, debt):
        raise ValueError('a figure is missing from the final data for ' + filing_status)
    salt_part = min(salt['limit'], state_income_tax + property_tax)
    medical = max(ZERO, medical_expenses - med_floor['value'] * max(ZERO, agi))
    charity = max(ZERO, charitable_gifts - char_floor['value'] * max(ZERO, agi))
    share = D(1) if not mortgage_balance or mortgage_balance <= debt['value'] else debt['value'] / mortgage_balance
    mortgage = mortgage_interest * share
    flags = ['salt_sales_tax_option_not_offered', 'charity_60_percent_of_agi_limit_not_applied', 'mortgage_debt_treated_as_taken_out_after_15_dec_2017']
    if agi > D(500000):
        flags.append('overall_itemized_limitation_not_in_this_calculator (applied by calculate_year_with_itemized through adjustments.itemized_overall_limitation)')
    for name, f in (('medical_agi_floor_pct', med_floor), ('charitable_floor_pct_agi', char_floor), ('mortgage_debt_limit_post_dec2017', debt)):
        if not f['is_2026_law']:
            flags.append('%s is the tax year %s figure (row %s), not 2026 law' % (name, f['tax_year'], f['row_id']))
    return {'amount': salt_part + medical + charity + mortgage,
            'components': {'salt': salt_part, 'salt_limit_after_phasedown': salt['limit'], 'medical': medical, 'charity': charity, 'mortgage_interest': mortgage, 'mortgage_share_within_the_debt_limit': share},
            'flags': flags, 'rows': {'salt': salt['rows'], 'medical_floor': med_floor['row_id'], 'charity_floor': char_floor['row_id'], 'mortgage_debt_limit': debt['row_id']}}
