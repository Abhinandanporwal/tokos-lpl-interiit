"""Bounded federal tax stages over already-established return facts.

No input schema, legal eligibility or complete return is inferred here.
The caller must establish every completeness and applicability assertion.
"""
from decimal import Context, Decimal, Inexact, ROUND_HALF_EVEN, localcontext

from .core import Component
from .federal import bracket_tax, capital_gain_tax_with_collectibles, ordinary_schedule, preferential_tax
from .federal_taxes.niit import niit_from_bundle


def calculate_federal_bounded(*, policy, filing_status, adjusted_gross_income,
                              preferential_income, income_complete,
                              income_scope_supported, deduction_method,
                              deduction_eligible, itemized_deduction,
                              rate_schedule_applicable, niit_applicability,
                              niit_magi, net_investment_income,
                              pre_credit_other_tax, allowed_nonrefundable_credits,
                              post_credit_other_tax, components_complete,
                              standard_deduction_override=None, qbi_deduction=Decimal(0),
                              senior_deduction=Decimal(0), collectibles_gain=Decimal(0)):
    """Calculate an unrounded bounded liability from explicit, established facts.

    AGI includes the established capital-loss deduction and all adjustments.
    Preferential income excludes special-rate items; the caller must establish
    eligibility and that the ordinary/QDCG rate schedule gives the applicable
    result, including any required tax-table method and rounding. The standard
    option is the basic amount only; a detailed standard amount must be
    established separately. Itemized amounts and credit/tax aggregates
    are already eligible, limited and appropriately ordered by the caller.
    Pre-credit tax can include applicable AMT; post-credit tax excludes NIIT.
    Refundable credits, payments and refund/balance due are outside scope.
    The caller, not this helper, verifies completeness and legal applicability.
    """
    fields = {'adjusted_gross_income': adjusted_gross_income,
              'preferential_income': preferential_income,
              'itemized_deduction': itemized_deduction, 'niit_magi': niit_magi,
              'net_investment_income': net_investment_income,
              'pre_credit_other_tax': pre_credit_other_tax,
              'allowed_nonrefundable_credits': allowed_nonrefundable_credits,
              'post_credit_other_tax': post_credit_other_tax,
              'standard_deduction_override': standard_deduction_override,
              'qbi_deduction': qbi_deduction, 'senior_deduction': senior_deduction, 'collectibles_gain': collectibles_gain}
    for name, value in fields.items():
        if value is None:
            continue
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(name + ' must be a finite Decimal or unknown')
        if name not in ('adjusted_gross_income', 'niit_magi') and value < 0:
            raise ValueError(name + ' must be nonnegative')
    flags = {'income_complete': income_complete, 'income_scope_supported': income_scope_supported,
             'deduction_eligible': deduction_eligible,
             'rate_schedule_applicable': rate_schedule_applicable,
             'components_complete': components_complete}
    if any(value is not None and type(value) is not bool for value in flags.values()):
        raise ValueError('completeness and eligibility flags must be booleans or unknown')
    if deduction_method not in (None, 'basic_standard', 'standard_detailed', 'itemized'):
        raise ValueError('unknown deduction method')
    if niit_applicability not in ('unknown', 'applies', 'not_applicable'):
        raise ValueError('invalid NIIT applicability')

    bundle = policy.selected_federal_bundle
    result = {'status': 'needs_input', 'issues': [], 'law_year': bundle.law_year,
              'policy_id': bundle.identity, 'scope': 'Bounded, unrounded arithmetic on caller-established facts; not a filed return.',
              'adjusted_gross_income': adjusted_gross_income, 'deduction': None,
              'taxable_income': None, 'ordinary_taxable_income': None,
              'preferential_taxable_income': None, 'regular_tax': None,
              'niit_magi': niit_magi, 'niit': None, 'nonrefundable_credits_used': None,
              'federal_total': None}
    unsupported = False
    for name, value in flags.items():
        if value is None:
            result['issues'].append(name + '_unknown')
        elif value is False:
            result['issues'].append(name + '_not_established')
            unsupported = True
    if filing_status not in ('single', 'mfj', 'mfs', 'hoh', 'qss'):
        result['issues'].append('filing_status_unresolved')
    for name in ('adjusted_gross_income', 'preferential_income', 'pre_credit_other_tax',
                 'allowed_nonrefundable_credits', 'post_credit_other_tax', 'qbi_deduction', 'senior_deduction'):
        if fields[name] is None:
            result['issues'].append(name + '_missing')
    if deduction_method is None:
        result['issues'].append('deduction_method_missing')
    elif deduction_method == 'itemized' and itemized_deduction is None:
        result['issues'].append('itemized_deduction_missing')
    elif deduction_method == 'standard_detailed' and standard_deduction_override is None:
        result['issues'].append('standard_deduction_details_missing')
    if niit_applicability == 'unknown':
        result['issues'].append('niit_applicability_unknown')
    elif niit_applicability == 'applies' and (niit_magi is None or net_investment_income is None):
        result['issues'].append('niit_bases_missing')

    with localcontext(Context(prec=40, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.traps[Inexact] = True
        if niit_applicability == 'not_applicable':
            result['niit'] = Decimal(0)
        elif niit_applicability == 'applies' and niit_magi is not None and net_investment_income is not None and filing_status in ('single', 'mfj', 'mfs', 'hoh', 'qss'):
            result['niit'] = niit_from_bundle(niit_magi, net_investment_income, filing_status, bundle)

        if (income_complete is True and income_scope_supported is True
                and deduction_eligible is True and rate_schedule_applicable is True
                and filing_status in ('single', 'mfj', 'mfs', 'hoh', 'qss')
                and adjusted_gross_income is not None and preferential_income is not None and qbi_deduction is not None
                and senior_deduction is not None
                and (deduction_method == 'basic_standard' or
                     deduction_method == 'standard_detailed' and standard_deduction_override is not None or
                     deduction_method == 'itemized' and itemized_deduction is not None)):
            if deduction_method == 'basic_standard':
                deduction = bundle.require('standard_deduction_basic', 'FED', filing_status, 'usd').value
            elif deduction_method == 'standard_detailed':
                deduction = standard_deduction_override
            else:
                deduction = itemized_deduction
            taxable = max(Decimal(0), adjusted_gross_income - deduction - qbi_deduction - senior_deduction)
            preferential = min(taxable, preferential_income)
            ordinary = taxable - preferential
            schedule = ordinary_schedule(policy, filing_status, Component())
            ordinary_tax = bracket_tax(ordinary, schedule)
            if collectibles_gain is not None and collectibles_gain > 0:
                # 28% rate (collectibles) gain present: 26 U.S.C. 1(h)(1)(A)-(F) (18 Nov 2026). Without it this branch is skipped and the old arithmetic runs unchanged.
                low = bundle.require('ltcg_zero_upper', 'FED', filing_status, 'usd').value
                high = bundle.require('ltcg_fifteen_upper', 'FED', filing_status, 'usd').value
                rates = [bundle.require('ltcg_rate_' + label, 'FED', 'all', 'fraction').value for label in ('zero', 'fifteen', 'twenty')]
                cap_rate = bundle.require('collectibles_max_rate', 'FED', 'all', 'fraction').value
                detail = capital_gain_tax_with_collectibles(taxable, preferential_income, collectibles_gain, schedule, low, high, *rates, cap_rate)
                regular = detail['tax']
                result['collectibles'] = {k: detail[k] for k in ('collectibles_gain_used', 'collectibles_at_cap_rate_amount', 'sum_of_parts', 'regular_tax_on_all_income')}
                result['collectibles']['assumption'] = 'collectibles_rule_from_statute_structure'
                preferential = detail['adjusted_net_gain']
                ordinary = taxable - preferential - detail['collectibles_gain_used']
            elif preferential:
                low = bundle.require('ltcg_zero_upper', 'FED', filing_status, 'usd').value
                high = bundle.require('ltcg_fifteen_upper', 'FED', filing_status, 'usd').value
                rates = [bundle.require('ltcg_rate_' + label, 'FED', 'all', 'fraction').value
                         for label in ('zero', 'fifteen', 'twenty')]
                preferred_tax = preferential_tax(ordinary, preferential, low, high, *rates)['tax']
                regular = min(ordinary_tax + preferred_tax, bracket_tax(taxable, schedule))
            else:
                regular = ordinary_tax
            result.update({'deduction': deduction, 'taxable_income': taxable,
                           'ordinary_taxable_income': ordinary,
                           'preferential_taxable_income': preferential, 'regular_tax': regular})
        if not result['issues'] and result['regular_tax'] is not None and result['niit'] is not None:
            before_credits = result['regular_tax'] + pre_credit_other_tax
            used = min(before_credits, allowed_nonrefundable_credits)
            result['nonrefundable_credits_used'] = used
            result['federal_total'] = before_credits - used + result['niit'] + post_credit_other_tax
            result['status'] = 'complete'
        elif unsupported:
            result['status'] = 'unsupported'
    return result
