"""Illinois full-year resident income tax on caller-established components.

Illinois Department of Revenue: https://tax.illinois.gov/questionsandanswers/answer.851.html
and https://tax.illinois.gov/forms/incometax/currentyear/individual/il-1040-x-instr.html.
This is not a complete IL-1040, and excludes other states and non-income taxes.
"""
from decimal import Context, Decimal, Inexact, localcontext


def calculate_illinois_resident(*, policy, filing_status, federal_agi, additions,
                                 subtractions, eligible_exemptions, additional_allowance,
                                 allowed_nonrefundable_credits, full_year_resident,
                                 eligibility_established, adjustments_complete, credits_complete):
    """Return a provisional resident income-tax diagnostic or explicit gaps.

    Caller establishes Illinois-specific additions, subtractions, eligible
    exemption count, additional allowance and credits, including allocation,
    eligibility and source coverage. No federal deduction is substituted for
    Illinois exemptions. No other taxes or refund/payment are included.
    """
    fields = {'federal_agi': federal_agi, 'additions': additions, 'subtractions': subtractions,
              'additional_allowance': additional_allowance,
              'allowed_nonrefundable_credits': allowed_nonrefundable_credits}
    for name, value in fields.items():
        if value is None:
            continue
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(name + ' must be a finite Decimal or unknown')
        if name != 'federal_agi' and value < 0:
            raise ValueError(name + ' must be nonnegative')
    if eligible_exemptions is not None and (type(eligible_exemptions) is not int or eligible_exemptions < 0):
        raise ValueError('eligible_exemptions must be a nonnegative integer or unknown')
    flags = {'full_year_resident': full_year_resident, 'eligibility_established': eligibility_established,
             'adjustments_complete': adjustments_complete, 'credits_complete': credits_complete}
    if any(value is not None and type(value) is not bool for value in flags.values()):
        raise ValueError('residency and completeness flags must be booleans or unknown')
    if filing_status not in ('single', 'mfj', 'mfs', 'hoh', 'qss'):
        raise ValueError('unsupported federal filing status')
    result = {'status': 'needs_input', 'issues': [], 'law_year': policy.law_year,
              'policy_id': policy.identity, 'jurisdiction': 'IL', 'base_income': None,
              'exemption_allowance': None, 'taxable_income': None, 'income_tax_before_credits': None,
              'income_tax_after_credits': None,
              'scope': 'Unrounded Illinois full-year resident income tax only; excludes other taxes and other states.'}
    for name, value in fields.items():
        if value is None:
            result['issues'].append(name + '_missing')
    if eligible_exemptions is None:
        result['issues'].append('eligible_exemptions_missing')
    for name, value in flags.items():
        if value is not True:
            result['issues'].append(name + '_unresolved')
    if result['issues']:
        if full_year_resident is False:
            result['status'] = 'unsupported'
        return result
    rate = policy.require('illinois_income_tax_rate', 'IL', 'all', 'fraction').value
    exemption = policy.require('illinois_personal_exemption', 'IL', 'all', 'usd').value
    agi_limit = policy.require('illinois_exemption_agi_limit', 'IL', filing_status, 'usd').value
    if not Decimal(0) <= rate <= Decimal(1) or exemption < 0 or agi_limit < 0:
        raise ValueError('invalid Illinois policy parameters')
    with localcontext(Context(prec=40)) as ctx:
        ctx.traps[Inexact] = True
        zero = Decimal(0)
        base = max(zero, federal_agi + additions - subtractions)
        allowance = (zero if federal_agi > agi_limit else
                     exemption * eligible_exemptions + additional_allowance)
        taxable = max(zero, base - allowance)
        before = taxable * rate
        after = max(zero, before - allowed_nonrefundable_credits)
    result.update({'status': 'provisional', 'base_income': base, 'exemption_allowance': allowance,
                   'taxable_income': taxable, 'income_tax_before_credits': before,
                   'income_tax_after_credits': after,
                   'issues': ['caller_established_facts_and_filing_rules_not_independently_verified']})
    return result


def calculate_illinois_resident_v1(facts, policy):
    """Validate a versioned public record with exact money and source metadata."""
    from ..annual_federal_v1 import _money
    from ..policy_catalog import fallback_facts

    names = {'schema_version', 'selected_policy_id', 'filing_status', 'federal_agi',
             'additions', 'subtractions', 'eligible_exemptions', 'additional_allowance',
             'allowed_nonrefundable_credits', 'full_year_resident', 'eligibility_established',
             'adjustments_complete', 'credits_complete', 'source_id'}
    if not isinstance(facts, dict) or set(facts) != names or facts['schema_version'] != 'illinois_resident_facts_v1':
        raise ValueError('invalid Illinois resident facts v1 record')
    if facts['selected_policy_id'] != policy.identity:
        raise ValueError('selected policy identity does not match active law bundle')
    source = facts['source_id']
    if source is not None and (not isinstance(source, str) or not source.strip() or source != source.strip()):
        raise ValueError('source_id must be a nonempty unpadded string or unknown')
    values = {key: facts[key] for key in names - {'schema_version', 'selected_policy_id', 'source_id'}}
    for key in ('federal_agi', 'additions', 'subtractions', 'additional_allowance', 'allowed_nonrefundable_credits'):
        values[key] = _money(values[key], key, nonnegative=key != 'federal_agi')
    if source is None:
        values['eligibility_established'] = None
    result = calculate_illinois_resident(policy=policy, **values)
    result['policy_fallback_facts'] = fallback_facts(policy)
    if source is None:
        result['issues'].append('source_id_missing')
    result['source_id'] = source
    return result
