"""Recapture tax on a modified series of substantially equal periodic payments.

26 U.S.C. 72(t)(4). A series of substantially equal periodic payments under
72(t)(2)(A)(iv) is exempt from the additional tax `early_distribution.py`
imposes. If the series is modified -- otherwise than by reason of death or
disability -- before the taxpayer has passed *both* the five-year period
beginning with the first payment *and* age 59 1/2, the tax that the exception
sheltered comes back in the year of modification, **plus interest for the
deferral period**.

This module computes the tax part and refuses the interest part, loudly.

What the supplied data establishes
----------------------------------
* The recapture exists and what triggers it (`L-B0032-V00020`,
  `sepp_recapture_rule`, 2025, `loop_verified:GOV`). The value text in the
  table is only the lead-in -- "You may have to pay a recapture tax if you
  modify" -- but its `condition` field carries the substance: "SEPP:
  modification (other than death or disability) before the date limitation
  triggers recapture tax". That is where the death and disability carve-outs
  come from; they are sourced, not assumed.
* A one-time switch to the required minimum distribution method does not incur
  the recapture tax, and the RMD method must be followed afterwards
  (`L-B0032-V00019`, `sepp_one_time_switch`, 2025).
* The three permitted methods (`L-B0032-V00018`): RMD, fixed amortization and
  fixed annuitization. Cited for context; this module does not test whether a
  series was in fact substantially equal.
* Age 59 1/2 as one leg of the date test (`L-B0401-V00003`, and
  `L-B0401-V00004` citing 26 U.S.C. 72(t)(2)(A)(i)).
* The rate the sheltered payments are recaptured at: 10% for an IRA
  (`L-B0410-V00001`) and 10% under 72(t)(1) for a qualified retirement plan
  (`L-B0401-V00002`). Both are read through `early_distribution`, so the
  recapture can never charge a rate the ordinary additional tax would not.

What it does not establish
--------------------------
* **The length of the period itself.** `L-B0032-V00020`'s condition says
  "before the date limitation" and stops. No supplied record anywhere states
  five years, sixty months or any other span. The five-year leg is therefore a
  *stated assumption* (ASSUMPTIONS SEPP-1), declared exactly as
  `early_distribution.reached_age_59_and_a_half` declares its six-month
  convention, and a caller who disagrees may state
  `five_year_period_elapsed` directly instead. The age leg is sourced; the
  five-year leg is not.
* **The interest on the recaptured tax.** 26 U.S.C. 72(t)(4)(A) imposes the
  deferred tax "plus interest for the deferral period". Nothing in the supplied
  tables computes it, so this module never does, and never presents the bare
  10% as the whole recapture: `recapture_interest` is `None`,
  `total_recapture_including_interest` is `None`, and
  `recapture_interest_not_computed` is on every result that charges anything.

  Near misses, named so nobody reaches for them:

  - `L-B0278-V00001`..`` carry the 2026 quarterly section 6621
    underpayment rates (7%, 6%, 7%, 7%) and `L-B0278-V00051` carries the rule
    text "the underpayment rate established under section 6621". But no
    supplied record connects section 6621 to the 72(t)(4) recapture, the
    deferral period runs back across the years the sheltered payments were
    made and the tables hold no underpayment rate for any year before 2026, and
    no compounding or daily-rate convention is stated anywhere. Three missing
    pieces, not one; a figure built from these rows would be an invention with
    a citation stapled to it.
  - `L-B0446-V00001`/``/`` are the SEPP interest rate rule -- the
    greater of 5% or 120% of the federal mid-term rate. **That is the rate used
    to CALCULATE the SEPP payment amounts under the fixed amortization and
    fixed annuitization methods. It is NOT the interest charged on the
    recapture.** They are not read by this module at all.

* **Whether the series was in fact modified, or why.** `modification_reason` is
  the caller's assertion. The engine records it and says it did not check it.

This is the recapture alone. It is not the ordinary 72(t) additional tax on the
modification-year distribution itself -- that is `early_distribution.py`, and a
year containing both owes both.
"""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Context, Decimal, DecimalException, Inexact, localcontext

# Reused rather than duplicated: one rate lookup and one age convention for
# both halves of 26 U.S.C. 72(t), so the recapture can never diverge from the
# additional tax it recaptures.
from .early_distribution import (
    AGE_FACTS, KIND_RATE_FACTS, _rate as rate_from_fact, reached_age_59_and_a_half)

ZERO = Decimal(0)
LAW_YEAR = 2026

RECAPTURE_RULE = 'L-B0032-V00020'        # sepp_recapture_rule
ONE_TIME_SWITCH_RULE = 'L-B0032-V00019'  # sepp_one_time_switch
SEPP_METHODS_RULE = 'L-B0032-V00018'     # sepp_methods
RULE_FACTS = (RECAPTURE_RULE, ONE_TIME_SWITCH_RULE, SEPP_METHODS_RULE)

# The five-year leg. The number is not in any supplied record; see the module
# docstring and ASSUMPTIONS SEPP-1.
FIVE_YEARS = 5

# Which `early_distribution` distribution kind a SEPP series of each plan kind
# would have produced, so the rate fact is the same one that tax would use.
# A kind mapping to None there has no supplied rule and is refused here too.
PLAN_KIND_DISTRIBUTION_KIND = {
    'ira': 'ira_distribution',
    'roth_ira': 'roth_distribution',
    'simple_ira': 'simple_ira_distribution',
    'qualified_plan': 'qualified_plan_distribution',
    'nonqualified_annuity': 'annuity_withdrawal',
}
PLAN_KINDS = tuple(PLAN_KIND_DISTRIBUTION_KIND)

MODIFICATION_REASONS = ('death', 'disability', 'one_time_switch_to_rmd_method', 'other')
# The reasons the supplied records take outside the recapture entirely.
SHELTERED_REASONS = {
    'death': 'modification_by_reason_of_death_asserted_by_caller_not_verified',
    'disability': 'modification_by_reason_of_disability_asserted_by_caller_not_verified',
    'one_time_switch_to_rmd_method':
        'one_time_switch_to_rmd_method_asserted_by_caller_rmd_method_afterwards_not_verified',
}

# Every field that carries money or a rate. A refusal clears all of them.
AMOUNT_FIELDS = ('sheltered_payments_total', 'rate', 'recapture_tax',
                 'recapture_interest', 'total_recapture_including_interest')

FIELDS = {'series_id', 'plan_kind', 'modification_reason', 'sheltered_payments',
          'sheltered_payments_total', 'first_payment_date', 'modification_date',
          'birth_date', 'reached_age_59_and_a_half', 'five_year_period_elapsed'}


class SeppRecaptureError(ValueError):
    """A supplied record is structurally invalid, not merely incomplete."""


# -- input validation ------------------------------------------------------
def _money(value, name):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Decimal) or not value.is_finite():
        raise SeppRecaptureError(name + ' must be a finite Decimal or unknown')
    if value < 0:
        # A SEPP payment is a distribution; a negative one is not a smaller
        # recapture, it is a record that means something the module cannot read.
        raise SeppRecaptureError(name + ' must be nonnegative')
    return value


def _flag(value, name):
    if value is not None and type(value) is not bool:
        raise SeppRecaptureError(name + ' must be a boolean or unknown')
    return value


def _date(value, name):
    if value is None:
        return None
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise SeppRecaptureError(name + ' must be an ISO date string or unknown')
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SeppRecaptureError(name + ' is not an ISO date') from exc


def _exact(operation, what):
    """Run `operation` under this module's own 40-digit exact context.

    Never the caller's ambient context. The default carries 28 digits and no
    trap, so a wide sum would be rounded under it after every part had been
    computed exactly -- the silent rounding this module says it does not do.
    A sibling module had precisely that bug in its batch total.
    """
    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            return operation()
    except DecimalException as exc:
        raise SeppRecaptureError(
            what + ' exceeds the exact arithmetic this calculation supports; '
            'no rounded result is produced') from exc


def sheltered_payments_total(payments, stated_total):
    """One exact total from a list of per-year payments or a stated total.

    Both routes are allowed, never together: two figures for the same quantity
    is a disagreement waiting to be resolved by argument order.
    """
    if payments is not None and stated_total is not None:
        raise SeppRecaptureError('supply sheltered_payments or sheltered_payments_total, '
                                 'not both')
    if payments is None:
        return _money(stated_total, 'sheltered_payments_total')
    if not isinstance(payments, (list, tuple)):
        raise SeppRecaptureError('sheltered_payments must be a list')
    amounts = [_money(value, 'sheltered_payments entry') for value in payments]
    if any(amount is None for amount in amounts):
        # A list with a hole in it is not a total. Reported, not silently
        # summed over the parts that happen to be known.
        return None
    return _exact(lambda: sum(amounts, ZERO), 'the sheltered payment total')


# -- the two legs of the date test -----------------------------------------
def five_year_period_elapsed(first_payment_date: date, modification_date: date) -> bool:
    """Whether the five-year period beginning with the first payment had closed.

    **The length is not in the supplied data.** `L-B0032-V00020`'s condition
    says only "before the date limitation"; no supplied record states five
    years, sixty months, or anything else. Five years is applied here from
    26 U.S.C. 72(t)(4)(A)(ii) and declared as an assumption, in the same way
    `reached_age_59_and_a_half` declares its six-month convention.

    The convention: the period closes on the fifth anniversary of the first
    payment date, so a modification on or after that anniversary is outside it.
    Where the anniversary month is shorter than the day of the month of the
    first payment (29 February), it falls on that month's last day.
    See ASSUMPTIONS SEPP-1.
    """
    year, month = first_payment_date.year + FIVE_YEARS, first_payment_date.month
    day = min(first_payment_date.day, calendar.monthrange(year, month)[1])
    return modification_date >= date(year, month, day)


def _five_year_test(record, modification):
    """Return (elapsed, basis, gap). An unknown period is never read as closed."""
    stated = _flag(record.get('five_year_period_elapsed'), 'five_year_period_elapsed')
    if stated is not None:
        return stated, 'caller_stated', None
    first = _date(record.get('first_payment_date'), 'first_payment_date')
    if first is None or modification is None:
        return None, None, 'five_year_period_status_unknown'
    if modification < first:
        raise SeppRecaptureError('modification_date precedes first_payment_date')
    return five_year_period_elapsed(first, modification), 'derived_from_first_payment_date', None


def _age_test(record, modification):
    """Return (reached, basis, gap). An unknown age is never read as reached."""
    stated = _flag(record.get('reached_age_59_and_a_half'), 'reached_age_59_and_a_half')
    if stated is not None:
        return stated, 'caller_stated', None
    birth = _date(record.get('birth_date'), 'birth_date')
    if birth is None or modification is None:
        return None, None, 'age_at_modification_unknown'
    if modification < birth:
        raise SeppRecaptureError('modification_date precedes birth_date')
    return reached_age_59_and_a_half(birth, modification), 'derived_from_birth_date', None


# -- policy access ---------------------------------------------------------
def _rule(policy, fact_id):
    """A supplied rule row and the year it was recorded for, if carried forward."""
    rows = policy.find(fact_id=fact_id)
    if len(rows) != 1:
        return None, None
    row = rows[0]
    year = row.get('tax_year', '')
    back = int(year) if year.isdigit() and int(year) != LAW_YEAR else None
    return row, back


def _refuse(out, status, *issues, fields=()):
    """Name the gap and clear every amount and every citation.

    A refusal that leaves a number behind is worse than no answer: the number
    is what a downstream reader copies.
    """
    out['status'] = status
    out['issues'].extend(issues)
    out['needs_input_fields'].extend(fields)
    for key in AMOUNT_FIELDS:
        out[key] = None
    out['rate_fact_id'] = None
    out['trace'] = []
    return out


# -- the calculation -------------------------------------------------------
def sepp_recapture_tax(policy, record, *, tax_year=LAW_YEAR):
    """The 72(t)(4) recapture for one modified series, or the gap that blocks it.

    The recapture increases the tax for the year of modification, so
    `tax_year` must be that year; a `modification_date` in a different year is
    a contradiction between two supplied facts and raises.
    """
    if not isinstance(record, dict):
        raise SeppRecaptureError('record must be an object')
    if set(record) - FIELDS:
        raise SeppRecaptureError('record has unsupported fields: '
                                 + ', '.join(sorted(set(record) - FIELDS)))
    if type(tax_year) is not int or not 1 <= tax_year <= 9999:
        raise SeppRecaptureError('tax_year must be a calendar year')
    series_id = record.get('series_id')
    if not isinstance(series_id, str) or not series_id.strip():
        raise SeppRecaptureError('record requires a nonempty series_id')

    plan_kind = record.get('plan_kind')
    reason = record.get('modification_reason')
    if reason is not None and reason not in MODIFICATION_REASONS:
        raise SeppRecaptureError('modification_reason must be one of '
                                 + ', '.join(MODIFICATION_REASONS))

    out = {'schema_version': 'sepp_recapture_tax_v1', 'status': 'needs_input',
           'series_id': series_id, 'plan_kind': plan_kind, 'tax_year': tax_year,
           'modification_reason': reason, 'issues': [], 'needs_input_fields': [],
           'sheltered_payments_total': None, 'rate': None, 'rate_fact_id': None,
           'recapture_tax': None, 'recapture_interest': None,
           'total_recapture_including_interest': None,
           'five_year_basis': None, 'age_basis': None,
           'trace': [], 'policy_fallback_facts': [], 'assumptions': [],
           'scope': 'The 26 U.S.C. 72(t)(4) recapture tax on a modified series of '
                    'substantially equal periodic payments, exclusive of the interest for '
                    'the deferral period that the same subsection requires. Excludes the '
                    'ordinary 72(t) additional tax on the modification-year distribution '
                    'itself, regular income tax, nonrefundable credits, 26 U.S.C. 72(q) on '
                    'non-qualified annuities, and any state additional or recapture tax.'}

    # Validated even where the branch taken never reads them: a caller who put
    # a wrong type in a field should learn it, not have it quietly ignored.
    modification = _date(record.get('modification_date'), 'modification_date')
    _date(record.get('first_payment_date'), 'first_payment_date')
    _date(record.get('birth_date'), 'birth_date')
    _flag(record.get('five_year_period_elapsed'), 'five_year_period_elapsed')
    _flag(record.get('reached_age_59_and_a_half'), 'reached_age_59_and_a_half')
    total = sheltered_payments_total(record.get('sheltered_payments'),
                                     record.get('sheltered_payments_total'))
    if modification is not None and modification.year != tax_year:
        raise SeppRecaptureError('modification_date falls outside tax_year; the recapture '
                                 'increases the tax for the year of modification')

    if plan_kind not in PLAN_KINDS:
        return _refuse(out, 'unsupported', 'plan_kind_unsupported')
    if PLAN_KIND_DISTRIBUTION_KIND[plan_kind] == 'annuity_withdrawal':
        # 26 U.S.C. 72(q) is not in the supplied tables, so neither the
        # additional tax nor its recapture reaches a non-qualified annuity.
        return _refuse(out, 'unsupported', 'annuity_sepp_recapture_rule_unavailable')
    if plan_kind == 'simple_ira':
        # 72(t)(6)(A) substitutes 25% for 10% inside the two-year period. A
        # series spans years, so the rate would differ payment by payment, and
        # no supplied record lets the module decide which payments fell inside.
        # One blended rate chosen here would be a guess in either direction.
        return _refuse(out, 'unsupported', 'simple_ira_two_year_rate_not_resolvable_per_payment')

    if reason is None:
        return _refuse(out, 'needs_input', 'modification_reason_unknown',
                       fields=('modification_reason',))

    if reason == 'other':
        elapsed, five_year_basis, five_year_gap = _five_year_test(record, modification)
        reached, age_basis, age_gap = _age_test(record, modification)
        out['five_year_basis'], out['age_basis'] = five_year_basis, age_basis
        gaps, fields = [], []
        if five_year_gap:
            gaps.append(five_year_gap)
            fields.extend(('first_payment_date', 'modification_date',
                           'five_year_period_elapsed'))
        if age_gap:
            gaps.append(age_gap)
            fields.extend(('birth_date', 'modification_date',
                           'reached_age_59_and_a_half'))
        if gaps:
            # Never inferred. An unknown leg read as satisfied erases a real
            # recapture; read as unsatisfied it invents one.
            return _refuse(out, 'needs_input', *gaps, fields=sorted(set(fields)))
        recaptures = not (elapsed and reached)
        if recaptures and total is None:
            return _refuse(out, 'needs_input', 'sheltered_payments_missing',
                           fields=('sheltered_payments', 'sheltered_payments_total'))
    else:
        recaptures = False

    rate_fact = KIND_RATE_FACTS[PLAN_KIND_DISTRIBUTION_KIND[plan_kind]]
    rate, row = rate_from_fact(policy, rate_fact)
    if rate is None:
        return _refuse(out, 'unsupported', 'recapture_rate_unavailable')
    out['rate_fact_id'] = rate_fact
    out['trace'].append(policy.reference(row))
    for fact_id in RULE_FACTS + AGE_FACTS:
        rule_row, back = _rule(policy, fact_id)
        if rule_row is None:
            return _refuse(out, 'unsupported', 'sepp_recapture_rule_unavailable')
        out['trace'].append(policy.reference(rule_row))
        if back is not None:
            out['policy_fallback_facts'].append({
                'parameter': rule_row.get('param'), 'fact_id': fact_id,
                'source_year': back, 'law_year': LAW_YEAR,
                'status': 'prior_value_not_verified_for_target_year'})
    out['sheltered_payments_total'] = total

    if not recaptures:
        out.update({'rate': ZERO, 'recapture_tax': ZERO, 'recapture_interest': ZERO,
                    'total_recapture_including_interest': ZERO})
        if reason == 'other':
            # The one outcome the date test fully determines. The age leg is
            # sourced; the five-year leg rests on SEPP-1 unless the caller
            # stated it, which is why the assumption travels with the result.
            out['status'] = 'complete'
            out['issues'].append(
                'no_recapture_modification_after_both_five_year_period_and_age_59_and_a_half')
        else:
            out['status'] = 'provisional'
            out['issues'].append(SHELTERED_REASONS[reason])
        _declare(out, reason == 'other' and out['five_year_basis'] != 'caller_stated')
        return out

    amount = _exact(lambda: total * rate, 'the recaptured tax')
    out.update({'status': 'provisional', 'rate': rate, 'recapture_tax': amount,
                'recapture_interest': None,
                'total_recapture_including_interest': None})
    # The loudest line in the module. 72(t)(4)(A) imposes the deferred tax
    # "plus interest for the deferral period"; a recapture reported without it
    # is understated, and nothing in the supplied tables computes it.
    out['issues'].append('recapture_interest_not_computed')
    out['issues'].append('total_recapture_incomplete_without_interest')
    out['issues'].append(
        'caller_established_sheltered_payments_and_modification_facts_not_independently_verified')
    _declare(out, out['five_year_basis'] != 'caller_stated')
    return out


def _declare(out, five_year_derived):
    """Attach the standing assumptions this result actually relied on."""
    if five_year_derived:
        out['assumptions'].append({
            'code': 'five_year_period_length_not_in_supplied_data',
            'message': 'L-B0032-V00020 states only that modification "before the date '
                       'limitation" triggers the recapture; no supplied record states the '
                       'length of the period. Five years from the date of the first payment '
                       'is applied from 26 U.S.C. 72(t)(4)(A)(ii) and declared, not sourced. '
                       'The age 59 1/2 leg is sourced (L-B0401-V00003, L-B0401-V00004). '
                       'A caller who disagrees may state five_year_period_elapsed directly.'})
    if out['recapture_tax'] is not None and out['recapture_tax'] > ZERO:
        out['assumptions'].append({
            'code': 'recapture_interest_not_in_supplied_data',
            'message': '26 U.S.C. 72(t)(4)(A) imposes the deferred tax plus interest for the '
                       'deferral period. No supplied record computes it: the 2026 quarterly '
                       'section 6621 underpayment rates (L-B0278-V00001..V00004) are not tied '
                       'to this provision, no rate exists for any year before 2026 although '
                       'the deferral period runs back across them, and no compounding '
                       'convention is stated. recapture_tax is the 10% alone; '
                       'total_recapture_including_interest is null, and the true liability is '
                       'higher by an amount this engine cannot establish. The SEPP interest '
                       'rate records L-B0446-V00001/2/3 are the rate used to compute the SEPP '
                       'payments, not the interest on this recapture.'})
    if out['modification_reason'] in SHELTERED_REASONS:
        out['assumptions'].append({
            'code': 'modification_reason_asserted_not_verified',
            'message': 'The carve-outs are sourced -- death and disability from '
                       'L-B0032-V00020\'s condition, the one-time switch to the RMD method '
                       'from L-B0032-V00019 -- but whether this modification was one of them, '
                       'and whether the RMD method was in fact followed afterwards and the '
                       'switch was the only one, are the caller\'s assertions. The engine '
                       'records them and does not check them.'})


def sepp_recapture_tax_v1(facts, policy):
    """Validate a versioned public record and return the diagnostic."""
    names = {'schema_version', 'tax_year', 'return_scope_id', 'series'}
    if (not isinstance(facts, dict) or set(facts) != names
            or facts['schema_version'] != 'sepp_recapture_facts_v1'):
        raise SeppRecaptureError('invalid sepp recapture facts v1 record')
    if type(facts['tax_year']) is not int or not 1 <= facts['tax_year'] <= 9999:
        raise SeppRecaptureError('tax_year must be a calendar year')
    scope = facts['return_scope_id']
    if not isinstance(scope, str) or not scope.strip():
        raise SeppRecaptureError('return_scope_id must be a nonempty string')
    series = facts['series']
    if not isinstance(series, dict):
        raise SeppRecaptureError('series must be an object')
    if set(series) - FIELDS:
        raise SeppRecaptureError('series record has unsupported fields')

    def money(value, name):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
            raise SeppRecaptureError(name + ' must be an exact decimal string, integer, '
                                            'Decimal or null')
        try:
            return Decimal(value)
        except ArithmeticError as exc:
            raise SeppRecaptureError(name + ' is not a decimal') from exc

    series = dict(series)
    if series.get('sheltered_payments_total') is not None:
        series['sheltered_payments_total'] = money(series['sheltered_payments_total'],
                                                   'sheltered_payments_total')
    payments = series.get('sheltered_payments')
    if payments is not None:
        if not isinstance(payments, (list, tuple)):
            raise SeppRecaptureError('sheltered_payments must be a list')
        series['sheltered_payments'] = [money(value, 'sheltered_payments entry')
                                        for value in payments]
    result = sepp_recapture_tax(policy, series, tax_year=facts['tax_year'])
    result['return_scope_id'] = scope
    return result
