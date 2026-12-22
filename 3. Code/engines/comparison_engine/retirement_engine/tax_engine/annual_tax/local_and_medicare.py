"""Local income tax and the Medicare income-related surcharge for the ANNUAL engine (added 19 Nov 2026, D-031). A Decimal port of the transition engine's `localtax.py` and `irmaa.py`; the data files are copies of its
frozen final-data files (`state_tax/data/local_tax_2026.csv` from LOC-01, `irmaa_2026.csv` from HLT-01, every row with its row ids); tests/test_local_and_medicare.py compares the two engines when both are present.

ONE OWNER PER YEAR (DOUBLE_COUNT_RULES.md): the local tax of the SWITCH year belongs to the transition engine, so `calculate_year_complete` does not add it in `switch_year` mode; the annual engine owns every other year.
The Medicare surcharge is a PREMIUM, not an income tax: it is reported as `medicare_surcharge_usd`, never inside the income tax total. Year Y's surcharge is set by the modified AGI of year Y-2 (the persona's `tax_inputs.magi_two_years_ago`),
billed per person on Medicare (aged 65 or more); the 2026 bands stand in for every year (flagged); MAGI is the stated figure (tax-exempt interest is not added unless the persona's MAGI already holds it).

LOCAL TAX (the locality is the persona's `household.local_jurisdiction`): charged for Indiana counties (flat rate on the Indiana base), Maryland counties with one flat rate, New York City (the schedule; its middle bracket's rate is not in the data, so the tax inside it is
interpolated and flagged) and Yonkers (a surcharge on the New York State tax); a locality whose tax is on earned income only is not charged and says so; a locality that taxes investment income without a rule here is not modelled and says so.
"""
from __future__ import annotations

import csv
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

D = Decimal
ZERO = D(0)
DATA = Path(__file__).resolve().parent / 'state_tax' / 'data'
CHARGED_STATES = {'IN', 'MD', 'NY'}
EARNED_ONLY_STATES = {'OH', 'PA', 'KY', 'DE', 'MO', 'AL', 'CO'}
INVESTMENT_NOT_MODELLED_STATES = {'MI', 'OR', 'IA'}
ALIASES = {'NYC': 'NEWYORKCITY', 'NEWYORK': 'NEWYORKCITY', 'NEWYORKCITY': 'NEWYORKCITY'}
_CACHE: dict[str, Any] = {}


def _norm(text: str) -> str:
    s = re.sub(r'[^A-Za-z0-9]', '', str(text)).upper()
    for w in ('COUNTY', 'CITYOF'):
        s = s.replace(w, '')
    return ALIASES.get(s, s)


def _local() -> dict[str, Any]:
    if 'local' not in _CACHE:
        flat, nyc, surcharge, ids = {}, {}, {}, set()
        with open(DATA / 'local_tax_2026.csv', encoding='utf-8', newline='') as handle:
            for r in csv.DictReader(handle):
                loc, kind = r['locality'], r['kind']
                ids.add(loc)
                if kind == 'county_flat':
                    flat[loc] = D(r['rate'])
                elif kind == 'surcharge':
                    surcharge[loc] = D(r['rate'])
                elif kind == 'nyc':
                    nyc.setdefault(r['filing_status'], []).append((D(r['lower']), D(r['upper']) if r['upper'] else None, D(r['rate']) if r['rate'] else None, D(r['base_tax'] or 0)))
        for v in nyc.values():
            v.sort(key=lambda x: x[0])
        by_norm = {}
        for i in ids:
            st, _, name = i.partition(':')
            by_norm[(st, _norm(name))] = i
        _CACHE['local'] = {'flat': flat, 'nyc': nyc, 'surcharge': surcharge, 'by_norm': by_norm}
    return _CACHE['local']


def resolve(locality: Any, household_state: str | None) -> tuple[str | None, str | None]:
    """-> (id in the data | None, state of the locality | None). Accepts 'IN:Adams' or the persona style 'US-IN-ADAMS', 'US-NY-NYC'."""
    if not locality or not isinstance(locality, str):
        return None, None
    t = locality.strip()
    m = re.fullmatch(r'US-([A-Za-z]{2})-(.+)', t)
    if m:
        st, name = m.group(1).upper(), m.group(2)
    elif ':' in t:
        st, name = t.split(':', 1)[0].upper(), t.split(':', 1)[1]
    else:
        st, name = (household_state or '').upper(), t
    return _local()['by_norm'].get((st, _norm(name))), st


def local_income_tax(locality: Any, state: str | None, filing: str, base: Decimal, state_tax: Decimal | None) -> tuple[Decimal, list[str]]:
    """-> (amount, flags). `base` = the state's tax base; `state_tax` = the state income tax (for the Yonkers surcharge). Never raises for an unknown locality: it charges nothing and says why."""
    for name, value in (('base', base),):
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(name + ' must be a finite Decimal')
    L = _local()
    loc_id, loc_state = resolve(locality, state)
    if not locality:
        if state in CHARGED_STATES:
            return ZERO, ['local_income_tax_not_charged:%s (no locality given; this state has local income taxes on this kind of income)' % state]
        return ZERO, []
    if loc_state and state and loc_state != state.upper():
        return ZERO, ['local_tax_not_charged:%s (the locality is in %s, the household\'s state is %s)' % (locality, loc_state, state)]
    if loc_id is None:
        st = loc_state or state
        if st in EARNED_ONLY_STATES:
            return ZERO, ['local_tax_not_charged:%s (a local tax on earned income only)' % locality]
        if st in INVESTMENT_NOT_MODELLED_STATES:
            return ZERO, ['local_tax_not_modelled:%s (this locality taxes investment income; no rule here)' % locality]
        if st in CHARGED_STATES:
            return ZERO, ['local_tax_not_in_the_data:%s (no rate for this locality in the final tax package; nothing charged)' % locality]
        return ZERO, ['locality_not_recognised:%s (nothing charged)' % locality]
    base = max(ZERO, base)
    if loc_id in L['flat']:
        return L['flat'][loc_id] * base, []
    if loc_id == 'NY:New York City':
        pieces = L['nyc'].get(filing)
        if not pieces or len(pieces) < 3:
            return ZERO, ['local_tax_not_charged:NY:New York City (no schedule for filing status %s in the data)' % filing]
        (lo1, up1, r1, _), (lo2, up2, _, base2), (lo3, _, r3, base3) = pieces[0], pieces[1], pieces[2]
        if base <= up1:
            return r1 * base, []
        if base >= lo3:
            return base3 + r3 * (base - lo3), []
        return base2 + (base3 - base2) * (base - lo2) / (lo3 - lo2), ['approx:New York City tax between %s and %s is interpolated (the data lacks the middle bracket\'s rate); the error is a few dollars' % (lo2, lo3)]
    if loc_id in L['surcharge']:
        return L['surcharge'][loc_id] * max(ZERO, state_tax or ZERO), []
    return ZERO, ['local_tax_not_modelled:%s' % loc_id]


# ------------------------------------------------------------------------------------------------ Medicare surcharge (IRMAA)
def _irmaa() -> dict[tuple[str, str], list[tuple[int, Decimal, bool, Decimal]]]:
    if 'irmaa' not in _CACHE:
        t: dict[tuple[str, str], list[tuple[int, Decimal, bool, Decimal]]] = {}
        with open(DATA / 'irmaa_2026.csv', encoding='utf-8', newline='') as handle:
            for r in csv.DictReader(handle):
                t.setdefault((r['coverage'], r['filing_status']), []).append((int(r['band']), D(r['lower']), bool(int(r['lower_inclusive'])), D(r['monthly_adjustment'])))
        for v in t.values():
            v.sort()
        _CACHE['irmaa'] = t
    return _CACHE['irmaa']


def _band(coverage: str, filing: str, lived_apart: bool, magi: Decimal) -> tuple[int, Decimal]:
    key = 'mfj' if filing == 'mfj' else ('mfs' if filing == 'mfs' and not lived_apart else 'single')
    got = (1, ZERO)
    for band, lower, inclusive, adj in _irmaa()[(coverage, key)]:
        if band == 1 or (magi >= lower if inclusive else magi > lower):
            got = (band, adj)
    return got


def medicare_surcharge(persons_on_medicare: int, filing: str, lived_apart: bool, magi_two_years_ago: Decimal | None) -> dict[str, Any]:
    """The extra annual Part B + Part D premium of the year: 12 x persons x (band adjustments at the MAGI of two years ago). -> a dict with `medicare_surcharge_usd` (None when the MAGI is unknown: never zero)."""
    out: dict[str, Any] = {'included_in_income_tax_total': False, 'persons_on_medicare': persons_on_medicare, 'magi_two_years_ago': None if magi_two_years_ago is None else str(magi_two_years_ago),
                           'source': 'irmaa_2026.csv (HLT-01, 2026 tables, tier 1); the tables of the billing year are not published: the 2026 ones are used'}
    if persons_on_medicare <= 0:
        out.update(medicare_surcharge_usd=ZERO, note='nobody on the return is on Medicare (65 or older)')
        return out
    if magi_two_years_ago is None:
        out.update(medicare_surcharge_usd=None, note='the MAGI of two years ago is unknown: the surcharge is not guessed')
        return out
    b, adj_b = _band('B', filing, lived_apart, magi_two_years_ago)
    d, adj_d = _band('D', filing, lived_apart, magi_two_years_ago)
    out.update(part_b_band=b, part_d_band=d, medicare_surcharge_usd=D(12) * persons_on_medicare * (adj_b + adj_d))
    return out
