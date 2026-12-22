"""Additional tax on an early distribution, over caller-established bases.

The ledger already produces the amount this tax would apply to: every taxable
retirement or annuity record carries `additional_tax_base`. Nothing applied a
rate to it, so the liability was absent from every result rather than reported
as missing. This module applies the rate the supplied tables actually hold.

What the supplied data establishes
----------------------------------
* 10% on an early distribution from a traditional or Roth IRA that is included
  in gross income, unless an exception applies (`L-B0410-V00001`, IRS).
* 10% on a qualified retirement plan distribution included in gross income
  (`L-B0401-V00002`, 26 U.S.C. 72(t)(1)).
* 25% instead of 10% on a SIMPLE retirement account distribution received in
  the two-year period beginning when the individual first participated
  (`L-B0409-V00002`, 26 U.S.C. 72(t)(6)(A)).
* Age 59 1/2 is the age at which the additional tax stops applying
  (`L-B0401-V00003`, and `L-B0401-V00004` citing 26 U.S.C. 72(t)(2)(A)(i)).

What it does not establish
--------------------------
* **The other exceptions are not enumerated anywhere in the supplied tables.**
  Death, disability, substantially equal periodic payments, medical expenses,
  a first home, higher education, a qualified birth or adoption, a federal levy
  and the rest exist in law, and `L-B0410-V00001` says so in words, but no
  record states their conditions. The caller must therefore assert whether an
  exception applies and name it; the engine cannot determine it and does not
  pretend to. An unasserted exception is a missing fact, not a finding of none.
* **Non-qualified annuities.** 26 U.S.C. 72(q) imposes the analogous tax on a
  non-qualified annuity, and no record of it is present. The IRA record is
  expressly about IRAs and 72(t)(1) is expressly about qualified retirement
  plans; neither reaches a non-qualified annuity contract. Such a distribution
  is refused rather than charged under a rule that does not cover it.

This is the additional tax alone. It is not reduced by credits, it is not part
of regular income tax, and the amount it applies to is the caller's established
includible base, not the gross distribution.
"""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Context, Decimal, DecimalException, Inexact, localcontext

ZERO = Decimal(0)

# Age 59 1/2 as the supplied records print it, and the convention used to test
# it against a date of birth. See ASSUMPTIONS ED-2.
AGE_YEARS, AGE_MONTHS = 59, 6
AGE_FACTS = ('L-B0401-V00003', 'L-B0401-V00004')

IRA_RATE = 'L-B0410-V00001'
QUALIFIED_PLAN_RATE = 'L-B0401-V00002'
SIMPLE_TWO_YEAR_RATE = 'L-B0409-V00002'

# Which supplied rule reaches which kind of distribution. A kind mapped to None
# has a base in the ledger but no rule in the supplied data.
KIND_RATE_FACTS = {
    'ira_distribution': IRA_RATE,
    'roth_distribution': IRA_RATE,
    'simple_ira_distribution': IRA_RATE,
    'qualified_plan_distribution': QUALIFIED_PLAN_RATE,
    'annuity_withdrawal': None,
    'annuity_surrender': None,
}
KINDS = tuple(KIND_RATE_FACTS)
ANNUITY_KINDS = ('annuity_withdrawal', 'annuity_surrender')
ANNUITY_LAW_ID = 'ANN-FED-IRC72.Q'        # law_text_verbatim.csv, section 72(q)(1): "10 percent of the portion... includible in gross income"


def annuity_rate(policy):
    """The 72(q)(1) rate, parsed from the supplied verbatim statute text; None if the text is absent, changed or ambiguous."""
    import re
    rows = [r for r in policy.law_text if r.get('law_id') == ANNUITY_LAW_ID and '72(q)(1)' in r.get('subsection', '')]
    if len(rows) != 1:
        return None, None
    found = re.findall(r'(\d+(?:\.\d+)?) percent of the portion', rows[0].get('verbatim_text', ''))
    if len(set(found)) != 1:
        return None, rows[0]
    return Decimal(found[0]) / 100, rows[0]


class EarlyDistributionError(ValueError):
    """A record is structurally invalid, not merely incomplete."""


def _rate(policy, fact_id):
    """The rate a supplied record states, with the record itself for the trace."""
    rows = policy.find(fact_id=fact_id)
    if len(rows) != 1:
        return None, None
    row = rows[0]
    if row['unit_std'] != 'fraction' or row.get('unit_flag') or not row.get('value_std'):
        return None, row
    value = Decimal(row['value_std'])
    if not value.is_finite() or not ZERO <= value <= 1:
        return None, row
    return value, row


def _money(value, name):
    if value is None:
        return None
    if not isinstance(value, Decimal) or not value.is_finite():
        raise EarlyDistributionError(name + ' must be a finite Decimal or unknown')
    if value < 0:
        raise EarlyDistributionError(name + ' must be nonnegative')
    return value


def _flag(value, name):
    if value is not None and type(value) is not bool:
        raise EarlyDistributionError(name + ' must be a boolean or unknown')
    return value


def _date(value, name):
    if value is None:
        return None
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise EarlyDistributionError(name + ' must be an ISO date string or unknown')
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise EarlyDistributionError(name + ' is not an ISO date') from exc


def reached_age_59_and_a_half(birth_date: date, distribution_date: date) -> bool:
    """Whether the individual had reached 59 1/2 on the distribution date.

    The supplied records print the age as "59 1/2" in words and state no date
    convention, so one is applied here and declared: the age is reached six
    calendar months after the fifty-ninth birthday, and where that month is
    shorter than the birth day of the month, on its last day.
    """
    year, month = birth_date.year + AGE_YEARS, birth_date.month + AGE_MONTHS
    if month > 12:
        year, month = year + 1, month - 12
    day = min(birth_date.day, calendar.monthrange(year, month)[1])
    return distribution_date >= date(year, month, day)


def _age_test(record):
    """Return (reached, basis, issue). An unknown age is never read as young."""
    stated = _flag(record.get('reached_age_59_and_a_half'), 'reached_age_59_and_a_half')
    if stated is not None:
        return stated, 'caller_stated', None
    birth = _date(record.get('birth_date'), 'birth_date')
    when = _date(record.get('distribution_date'), 'distribution_date')
    if birth is None or when is None:
        return None, None, 'age_at_distribution_unknown'
    if when < birth:
        raise EarlyDistributionError('distribution_date precedes birth_date')
    return reached_age_59_and_a_half(birth, when), 'derived_from_birth_date', None


def _annuity_record(policy, record, out):
    """Section 72(q)(1): 10% of the includible part of a non-qualified annuity distribution, unless an exception applies.

    The 10% rate is in the supplied tables (verbatim statute text). The age exception (distributions on or after age 59 1/2, 72(q)(2)(A)) is applied
    on the USER'S decision, using the same age test as the IRA rule; the supplied tables state the age for IRAs and plans, not for annuities. Other
    exceptions (death, disability,...) are not in the tables: the caller may assert one with a code. Order: asserted exception -> zero; age 59 1/2
    reached -> zero; caller states no exception -> charge; age known and under 59 1/2 -> charge, with a note that other exceptions were not checked;
    age unknown and nothing stated -> needs_input.
    """
    base = _money(record.get('additional_tax_base'), 'additional_tax_base')
    out['base'] = base
    exception = _flag(record.get('exception_applies'), 'exception_applies')
    code = record.get('exception_code')
    if code is not None and (not isinstance(code, str) or not code.strip()):
        raise EarlyDistributionError('exception_code must be a nonempty string or unknown')
    reached, basis, age_issue = _age_test(record)
    out['age_basis'] = basis
    if base is None:
        out['issues'].append('additional_tax_base_missing')
    if exception is True and (code is None or not code.strip()):
        out['issues'].append('exception_code_missing')
    if exception is None and reached is None:
        out['issues'].append('annuity_age_or_exception_statement_required')
    if out['issues']:
        return out
    rate, row = annuity_rate(policy)
    if rate is None:
        out['status'] = 'unsupported'
        out['issues'].append('annuity_additional_tax_rate_unavailable')
        return out
    out['rate_fact_id'] = ANNUITY_LAW_ID
    out['trace'].append({'law_id': ANNUITY_LAW_ID, 'subsection': '72(q)(1)', 'text': row['verbatim_text']})
    if exception is True:
        out.update({'status': 'provisional', 'rate': ZERO, 'additional_tax': ZERO, 'exception_code': code})
        out['issues'].append('exception_asserted_by_caller_not_verified_against_supplied_rules')
        return out
    if reached is True:
        out.update({'status': 'complete', 'rate': ZERO, 'additional_tax': ZERO})
        out['issues'].append('no_additional_tax_age_59_and_a_half_reached')
        return out
    out.update({'status': 'provisional', 'rate': rate, 'additional_tax': base * rate})
    out['issues'].append('caller_established_base_and_exception_facts_not_independently_verified')
    if exception is None:
        out['issues'].append('annuity_exceptions_other_than_age_not_checked')
    return out


def additional_tax_on_record(policy, record):
    """Apply the supplied rate to one established base, or state the gap."""
    if not isinstance(record, dict):
        raise EarlyDistributionError('record must be an object')
    event_id = record.get('event_id')
    if not isinstance(event_id, str) or not event_id.strip():
        raise EarlyDistributionError('record requires a nonempty event_id')
    kind = record.get('kind')
    out = {'event_id': event_id, 'kind': kind, 'status': 'needs_input', 'issues': [],
           'base': None, 'rate': None, 'additional_tax': None, 'rate_fact_id': None,
           'age_basis': None, 'exception_code': None, 'trace': []}
    if kind not in KINDS:
        # Reported rather than raised, deliberately: one unrecognised kind in a
        # batch should not discard the records around it. The batch total goes
        # null while it is unresolved, so nothing can be understated by it.
        out['status'] = 'unsupported'
        out['issues'].append('distribution_kind_unsupported')
        return out
    rate_fact = KIND_RATE_FACTS[kind]
    if kind in ANNUITY_KINDS:
        return _annuity_record(policy, record, out)

    base = _money(record.get('additional_tax_base'), 'additional_tax_base')
    out['base'] = base
    reached, basis, age_issue = _age_test(record)
    out['age_basis'] = basis
    exception = _flag(record.get('exception_applies'), 'exception_applies')
    _flag(record.get('simple_within_two_years'), 'simple_within_two_years')
    code = record.get('exception_code')
    if code is not None and (not isinstance(code, str) or not code.strip()):
        raise EarlyDistributionError('exception_code must be a nonempty string or unknown')

    if base is None:
        out['issues'].append('additional_tax_base_missing')
    if age_issue:
        out['issues'].append(age_issue)
    if reached is False and exception is None:
        # The supplied data names no exception but its own text says they
        # exist. Silence is not a finding that none applies.
        out['issues'].append('exception_applicability_unresolved')
    if exception is True and (code is None or not code.strip()):
        out['issues'].append('exception_code_missing')
    if out['issues']:
        return out

    rate, row = _rate(policy, rate_fact)
    if rate is None:
        out['status'] = 'unsupported'
        out['issues'].append('additional_tax_rate_unavailable')
        return out
    out['rate_fact_id'] = rate_fact
    out['trace'].append(policy.reference(row))
    for fid in AGE_FACTS:
        out['trace'].extend(policy.reference(r) for r in policy.find(fact_id=fid))

    if reached:
        out.update({'status': 'complete', 'rate': ZERO, 'additional_tax': ZERO})
        out['issues'].append('no_additional_tax_age_59_and_a_half_reached')
        return out
    if exception:
        out.update({'status': 'provisional', 'rate': ZERO, 'additional_tax': ZERO,
                    'exception_code': code})
        out['issues'].append('exception_asserted_by_caller_not_verified_against_supplied_rules')
        return out

    if kind == 'simple_ira_distribution':
        within = _flag(record.get('simple_within_two_years'), 'simple_within_two_years')
        if within is None:
            out['issues'].append('simple_two_year_period_unresolved')
            return out
        if within:
            rate, row = _rate(policy, SIMPLE_TWO_YEAR_RATE)
            if rate is None:
                out['status'] = 'unsupported'
                out['issues'].append('simple_two_year_rate_unavailable')
                return out
            out['rate_fact_id'] = SIMPLE_TWO_YEAR_RATE
            out['trace'].append(policy.reference(row))

    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            amount = base * rate
    except DecimalException as exc:
        raise EarlyDistributionError('base exceeds the exact arithmetic this calculation '
                                     'supports; no rounded result is produced') from exc
    out.update({'status': 'provisional', 'rate': rate, 'additional_tax': amount})
    out['issues'].append('caller_established_base_and_exception_facts_not_independently_verified')
    return out


def early_distribution_additional_tax(policy, records):
    """Total the additional tax over a year's distributions, or state the gaps.

    The total is available only when every record resolved. A record the engine
    cannot resolve leaves the total unknown rather than silently omitted, since
    omitting one understates the liability by exactly its amount.
    """
    if not isinstance(records, (list, tuple)):
        raise EarlyDistributionError('records must be a list')
    results = [additional_tax_on_record(policy, record) for record in records]
    seen = [r['event_id'] for r in results]
    if len(set(seen)) != len(seen):
        raise EarlyDistributionError('duplicate event_id in records')
    amounts = [r['additional_tax'] for r in results]
    resolved = all(amount is not None for amount in amounts)
    total = None
    if resolved:
        # Sum under this module's own context, not the caller's. The default
        # context carries 28 digits and no trap, so a total wider than that
        # would be rounded here after every record was computed exactly --
        # precisely the silent rounding the per-record path refuses.
        try:
            with localcontext(Context(prec=40)) as arithmetic:
                arithmetic.traps[Inexact] = True
                total = sum(amounts, ZERO)
        except DecimalException as exc:
            raise EarlyDistributionError('the total exceeds the exact arithmetic this calculation '
                                         'supports; no rounded result is produced') from exc
    statuses = {r['status'] for r in results}
    status = ('needs_input' if 'needs_input' in statuses else
              'unsupported' if 'unsupported' in statuses else
              'provisional' if 'provisional' in statuses else 'complete')
    return {'schema_version': 'early_distribution_additional_tax_v1', 'status': status,
            'records': results,
            'total_additional_tax': total,
            'unresolved_event_ids': [r['event_id'] for r in results if r['additional_tax'] is None],
            'assumptions': [{
                'code': 'exceptions_not_enumerated_in_supplied_data',
                'message': 'The supplied tables state the rate and the age 59 1/2 test but do not '
                           'enumerate the other statutory exceptions. Where a caller asserts one, '
                           'the assertion is recorded and the tax set to zero; it is not checked.'}],
            'scope': 'Additional tax on early distributions only. Excludes regular income tax, '
                     'nonrefundable credits, the non-qualified annuity tax under 26 U.S.C. 72(q), '
                     'state additional taxes, and any withholding or payments.'}


def early_distribution_additional_tax_v1(facts, policy):
    """Validate a versioned public record and return the diagnostic."""
    names = {'schema_version', 'tax_year', 'return_scope_id', 'distributions'}
    if (not isinstance(facts, dict) or set(facts) != names
            or facts['schema_version'] != 'early_distribution_facts_v1'):
        raise EarlyDistributionError('invalid early distribution facts v1 record')
    if type(facts['tax_year']) is not int or not 1 <= facts['tax_year'] <= 9999:
        raise EarlyDistributionError('tax_year must be a calendar year')
    scope = facts['return_scope_id']
    if not isinstance(scope, str) or not scope.strip():
        raise EarlyDistributionError('return_scope_id must be a nonempty string')
    allowed = {'event_id', 'kind', 'additional_tax_base', 'reached_age_59_and_a_half',
               'birth_date', 'distribution_date', 'exception_applies', 'exception_code',
               'simple_within_two_years'}
    if not isinstance(facts['distributions'], (list, tuple)):
        raise EarlyDistributionError('distributions must be a list')
    records = []
    for row in facts['distributions']:
        if not isinstance(row, dict) or not set(row) <= allowed:
            raise EarlyDistributionError('distribution record has unsupported fields')
        row = dict(row)
        value = row.get('additional_tax_base')
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
                raise EarlyDistributionError('additional_tax_base must be an exact decimal string')
            try:
                row['additional_tax_base'] = Decimal(value)
            except ArithmeticError as exc:
                raise EarlyDistributionError('additional_tax_base is not a decimal') from exc
        records.append(row)
    result = early_distribution_additional_tax(policy, records)
    result['tax_year'] = facts['tax_year']
    result['return_scope_id'] = scope
    return result
