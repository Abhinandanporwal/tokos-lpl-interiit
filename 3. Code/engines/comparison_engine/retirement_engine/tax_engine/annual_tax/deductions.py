"""Standard-deduction arithmetic over established household eligibility facts.

References: IRS Publication 501 (2025), Tables 6-8, and Rev. Proc. 2025-32
section 4.14 (2026). Earned income and age/blind eligibility are caller facts.
"""
from decimal import Context, Decimal, Inexact, localcontext


def standard_deduction(*, policy, filing_status, dependent, earned_income,
                       eligible_age_blind_count, spouse_itemizes, eligibility_established):
    """Return a provisional standard deduction; no itemized or senior election.

    ``dependent`` states whether taxpayer or spouse, if filing jointly, may be
    claimed on another return. ``eligible_age_blind_count`` is the number of
    legally eligible taxpayer/spouse conditions already established at year
    end; the function does not infer ages, blindness or spouse eligibility.
    """
    if filing_status not in ('single', 'mfj', 'mfs', 'hoh', 'qss'):
        raise ValueError('unsupported filing status')
    for name, value in (('dependent', dependent), ('spouse_itemizes', spouse_itemizes),
                        ('eligibility_established', eligibility_established)):
        if value is not None and type(value) is not bool:
            raise ValueError(name + ' must be a boolean or unknown')
    if earned_income is not None and (not isinstance(earned_income, Decimal) or not earned_income.is_finite()):
        raise ValueError('earned_income must be a finite Decimal or unknown')
    max_count = 4 if filing_status in ('mfj', 'mfs') else 2
    if eligible_age_blind_count is not None and (
            type(eligible_age_blind_count) is not int or not 0 <= eligible_age_blind_count <= max_count):
        raise ValueError('eligible age/blind condition count is invalid')
    issues = []
    if eligibility_established is not True:
        issues.append('deduction_eligibility_unresolved')
    if dependent is None:
        issues.append('dependent_status_unknown')
    if dependent is True and earned_income is None:
        issues.append('dependent_earned_income_unknown')
    if eligible_age_blind_count is None:
        issues.append('age_blind_eligibility_unknown')
    if filing_status == 'mfs' and spouse_itemizes is None:
        issues.append('spouse_itemization_unknown')
    result = {'status': 'needs_input', 'issues': issues, 'law_year': policy.law_year,
              'policy_id': policy.identity, 'basic': None, 'additional': None, 'deduction': None,
              'scope': 'Unrounded standard deduction on caller-established eligibility; excludes enhanced senior and itemized deductions.'}
    if issues:
        return result
    with localcontext(Context(prec=40)) as ctx:
        ctx.traps[Inexact] = True
        if filing_status == 'mfs' and spouse_itemizes:
            basic = additional = Decimal(0)
        else:
            base = policy.require('standard_deduction_basic', 'FED', filing_status, 'usd').value
            if dependent:
                floor = policy.require('dependent_standard_deduction_floor', 'FED', 'all', 'usd').value
                addition = policy.require('dependent_standard_deduction_earned_income_addition', 'FED', 'all', 'usd').value
                if floor < 0 or addition < 0:
                    raise ValueError('invalid dependent standard deduction policy values')
                basic = min(base, max(floor, max(Decimal(0), earned_income) + addition))
            else:
                basic = base
            name = ('standard_deduction_additional_aged_blind_unmarried_not_surviving'
                    if filing_status in ('single', 'hoh') else 'standard_deduction_additional_aged_blind_other')
            extra = policy.require(name, 'FED', 'all', 'usd').value
            if base < 0 or extra < 0:
                raise ValueError('invalid standard deduction policy values')
            additional = extra * eligible_age_blind_count
        result.update({'status': 'provisional', 'basic': basic, 'additional': additional,
                       'deduction': basic + additional,
                       'issues': ['caller_eligibility_not_independently_verified']})
    return result


def standard_deduction_v1(facts, policy):
    """Validate an explicit public record before calculating a scoped result."""
    from .annual_federal_v1 import _money
    from .policy_catalog import fallback_facts

    names = {'schema_version', 'selected_policy_id', 'filing_status', 'dependent',
             'earned_income', 'eligible_age_blind_count', 'spouse_itemizes',
             'eligibility_established', 'source_id'}
    if not isinstance(facts, dict) or set(facts) != names or facts['schema_version'] != 'standard_deduction_facts_v1':
        raise ValueError('invalid standard deduction facts v1 record')
    if facts['selected_policy_id'] != policy.identity:
        raise ValueError('selected policy identity does not match active law bundle')
    source = facts['source_id']
    if source is not None and (not isinstance(source, str) or not source.strip() or source != source.strip()):
        raise ValueError('source_id must be a nonempty unpadded string or unknown')
    values = {key: facts[key] for key in names - {'schema_version', 'selected_policy_id', 'source_id'}}
    values['earned_income'] = _money(values['earned_income'], 'earned_income')
    if source is None:
        values['eligibility_established'] = None
    result = standard_deduction(policy=policy, **values)
    result['policy_fallback_facts'] = fallback_facts(policy)
    if source is None:
        result['issues'].append('source_id_missing')
    result['source_id'] = source
    return result
