"""Enhanced deduction for seniors (IRC 151(d)(5)(C), Pub. L. 119-21 section 70103), from the supplied tables only.

Every number is read from TAX_DATA_STANDARD by pinned fact ID, so a changed table row is visible here:

    L-B0404-V00005  6,000 per qualified individual (GOV)
    L-B0406-V00001  reduced by 6 percent of modified AGI over the threshold (GOV)
    L-B0404-V00001  threshold 75,000, not a joint return (single)         (GOV)
    L-B0404-V00002  threshold 75,000, head of household                   (GOV)
    L-B0404-V00003  threshold 150,000, joint return                       (GOV)
    L-B0666-V00001  married individuals qualify only on a joint return    (rule text)
    L-B0015-V00006  the qualified person's SSN must be on the return       (rule text; the persona's has_valid_ssn)
    T-parameters-36 last taxable year 2028 (statute: taxable years before 1 Jan 2029)

Conventions decided here, each recorded in ASSUMPTIONS.md:
  * The reduction applies to EACH qualified person's 6,000 (statute text L-B0015-V00004: "reduces the per-person $6,000"). The
    team-reported note T-parameters-318 says two seniors on a joint return are phased out at 350,000; per person it is 250,000.
  * A surviving spouse has no row; the non-joint threshold is used (a surviving spouse does not file a joint return).
  * Modified AGI is AGI; the section 911/931/933 add-back (L-B0015-V00010) is not represented, so a caller with such exclusions
    must not use this result as final.
  * The engine applies 2026 law to every event year, so the 2028 sunset is recorded as an issue, never enforced.
  * Age 65 or over at year end means born on or before 1 January of (year - 64) (age is reached the day before the birthday).
"""
from __future__ import annotations

from decimal import Context, Decimal, Inexact, localcontext

ZERO = Decimal(0)
FACTS = {'amount': 'L-B0404-V00005', 'rate': 'L-B0406-V00001',
         'single': 'L-B0404-V00001', 'hoh': 'L-B0404-V00002', 'mfj': 'L-B0404-V00003',
         'married_rule': 'L-B0666-V00001', 'last_year': 'T-parameters-36-senior_deduction_sunset_after'}
STATUSES = ('single', 'mfj', 'mfs', 'hoh', 'qss')


def _row(policy, fact_id):
    rows = policy.find(fact_id=fact_id)
    return rows[0] if len(rows) == 1 else None


def qualifies_by_age(date_of_birth, tax_year):
    """True when the person is 65 or older on the last day of the tax year.

    A person attains an age on the day BEFORE the birthday, so someone born on 1 January 1962 is 65 on 31 December 2026:
    born on or before 1 January of (year - 64). This matches L-B0437-V00001 ("born before January 2, 1961" for 2025)."""
    from datetime import date
    return date_of_birth <= date(tax_year - 64, 1, 1)


def senior_deduction(policy, *, filing_status, qualified_count, magi, eligibility_established, event_year=None):
    """Return {'status','deduction','issues','trace','assumptions'}. A deduction is never guessed: unresolved input gives None."""
    if filing_status not in STATUSES:
        raise ValueError('unsupported filing status')
    if type(qualified_count) is not int or qualified_count < 0 or qualified_count > (2 if filing_status == 'mfj' else 1):
        raise ValueError('qualified_count must be 0..2 on a joint return and 0..1 otherwise')
    result = {'status': 'needs_input', 'deduction': None, 'issues': [], 'trace': [], 'assumptions': []}
    if eligibility_established is not True:
        result['issues'].append('senior_deduction_eligibility_unresolved')
        return result
    if qualified_count == 0:
        return {**result, 'status': 'complete', 'deduction': ZERO}
    if filing_status == 'mfs':
        rule = _row(policy, FACTS['married_rule'])
        if rule is not None:
            result['trace'].append(policy.reference(rule))
        return {**result, 'status': 'complete', 'deduction': ZERO, 'issues': ['senior_deduction_not_allowed_married_filing_separately']}
    if magi is None:
        result['issues'].append('senior_deduction_magi_unknown')
        return result
    threshold_key = 'mfj' if filing_status == 'mfj' else 'hoh' if filing_status == 'hoh' else 'single'
    rows = {name: _row(policy, FACTS[name]) for name in ('amount', 'rate', threshold_key)}
    if any(row is None for row in rows.values()):
        result['issues'].append('senior_deduction_rows_unavailable')
        return result
    amount = policy.number(rows['amount'], 'usd')
    rate = policy.number(rows['rate'], 'fraction')
    threshold = policy.number(rows[threshold_key], 'usd')
    result['trace'].extend(policy.reference(row) for row in rows.values())
    with localcontext(Context(prec=40)) as ctx:
        ctx.traps[Inexact] = True
        per_person = max(ZERO, amount - rate * max(ZERO, magi - threshold))
        deduction = per_person * qualified_count
    if filing_status == 'qss':
        result['assumptions'].append({'code': 'senior_threshold_surviving_spouse_non_joint',
                                      'message': 'The tables give no surviving-spouse row; the non-joint threshold is used (no joint return is filed).'})
    result['assumptions'].append({'code': 'senior_magi_equals_agi',
                                  'message': 'Modified AGI is taken as AGI; the section 911/931/933 add-back is not represented.'})
    last = _row(policy, FACTS['last_year'])
    if event_year is not None and last is not None and event_year > int(Decimal(last['value_std'])):
        result['issues'].append('senior_deduction_sunset_ignored_for_event_year')
        result['trace'].append(policy.reference(last))
    return {**result, 'status': 'complete', 'deduction': deduction}
