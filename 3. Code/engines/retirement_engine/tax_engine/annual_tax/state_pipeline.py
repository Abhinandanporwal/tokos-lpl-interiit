"""Residence-state income tax inside the annual persona + CI + events pipeline.

The state calculator (`state_tax.resident`) takes established facts; this module builds them from what the pipeline already holds, using each state's
OWN rule instead of constants:

  starting figure   the rule's `starting_point`, which topic ST-13 of the frozen tax package states per jurisdiction. Federal AGI for the 31 states that
                    start there and for Montana (which then deducts the federal standard or itemized amount on its own line); the federal taxable income
                    the pipeline already computed for Colorado, Iowa, North Dakota and South Carolina, which start there. The six jurisdictions that build
                    income on their own form lines (`own_tax_base`: Alabama, Arkansas, Massachusetts, Mississippi, New Jersey, Pennsylvania) are refused,
                    because no figure the pipeline holds is that base.
  deduction method  'standard' when the rule has a deduction model, 'none' when the rule says the state has none. A state whose model exists but
                    whose 2026 amount is missing from the tables (MI, UT, VT,...) is refused by the calculator, never guessed.
  exemptions        the per-return flag decides whether a joint return counts 1 or 2; a state with no exemption model gets 0.
  dependents, age   from the persona (dependents list; aged/blind conditions derived from date of birth and is_blind).

Additions, subtractions, an itemized amount and credits are NOT known to the pipeline. They come from an optional attestation; without one the result is
labelled `before_state_adjustments` and names the state's provisions that need caller facts (e.g. Illinois retirement-income exclusions). Part-year
residence and other-state income are refused. A refusal here never changes the federal result.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal as _Dm, DecimalException
from .state_tax.special import special_rules
from typing import Any

def _cents(x):
    """the federal figures the engine hands over carry many digits; the state calculator is exact or refuses, so the figures taken from the federal result are rounded to the cent (M-069: without it Alabama was refused with real figures)"""
    return str(_Dm(str(x)).quantize(_Dm('0.01'), rounding=ROUND_HALF_UP))


SUPPLIED_KEYS = ('additions', 'subtractions', 'itemized_deduction', 'allowed_nonrefundable_credits', 'retirement_deduction_claimed')


def state_group_from_persona(persona: dict[str, Any], aged_blind_count: int, age65_count: int | None = None, blind_count: int | None = None) -> dict[str, Any]:
    """The `state` group the events path takes, filled from a persona. `age65_count` and `blind_count` (given together) are the split of `aged_blind_count`: the states whose allowance differs for the two need it."""
    h = persona['household']
    others = [s for s in (h.get('other_state_income_states') or []) if s != h.get('state')]
    group = {'state': h.get('state'), 'full_year_resident': h.get('full_year_state_resident'), 'other_state_income': bool(others),
             'dependents': len(h.get('dependents') or []), 'age65_or_blind_count': aged_blind_count}
    if age65_count is not None and blind_count is not None:
        group.update(age65_count=age65_count, blind_count=blind_count)
    return group


def calculate_state(engine, group: dict[str, Any] | None, filing_status: str, annual: dict[str, Any] | None,
                    attested: dict[str, Any] | None = None, light: bool = False) -> dict[str, Any]:
    out = {'status': 'needs_input', 'state': (group or {}).get('state'), 'income_tax': None, 'before_state_adjustments': None,
           'provisions_needing_caller_facts': [], 'issues': [], 'detail': None,
           'starting_point': None, 'starting_income_basis': None, 'assumed_base_rule_elements': [],
           'scope': 'Residence-state individual income tax only; part-year, other-state income and local taxes are not calculated.'}
    if not isinstance(group, dict) or not group.get('state'):
        out['issues'].append('state_missing')
        return out
    calc = (annual or {}).get('calculation') or {}
    agi = calc.get('adjusted_gross_income')
    if (annual or {}).get('status') not in ('provisional', 'complete') or agi is None:
        out['issues'].append('federal_result_unavailable_for_state_tax')
        return out
    rules = engine.state_rules().rules
    rule = rules.get(group['state'])
    if rule is None:
        out['status'] = 'unsupported'
        out['issues'].append('state_not_in_the_rule_dataset')
        return out
    if group.get('full_year_resident') is not True:
        out['status'] = 'unsupported'
        out['issues'].append('part_year_or_unknown_residence_not_supported')
        return out
    if group.get('other_state_income'):
        out['status'] = 'unsupported'
        out['issues'].append('other_state_income_credit_not_supported')
        return out
    out['starting_point'] = rule.starting_point
    #  (21 Nov 2026): an OPT-IN approximation for the six states that build their income on their own form lines (AL AR MA MS NJ PA). The default is unchanged: the calculator refuses them.
    own_base = (attested or {}).get('own_base_approximation') is True
    out['assumed_base_rule_elements'] = list(rule.base_rule.assumed_elements)
    starting = agi
    out['starting_income_basis'] = 'federal_adjusted_gross_income'
    if rule.has_individual_income_tax:
        if rule.starting_income_is_federal_agi:
            starting = agi
        elif rule.starting_point_contains_the_federal_deduction:
            # Colorado, Iowa, North Dakota and South Carolina build their base on
            # federal taxable income. Supplying AGI here would overstate the base
            # by the whole federal deduction, so the pipeline uses the taxable
            # income it computed, or refuses when that figure is not available.
            starting = calc.get('taxable_income')
            if starting is None:
                out['issues'].append('federal_taxable_income_unavailable_for_this_starting_point')
                return out
            out['starting_income_basis'] = 'federal_taxable_income'
        elif own_base:
            starting = agi
            out['own_base_approximation'] = True
            out['issues'].append('own_tax_base_approximated_by_federal_agi:' + str(group['state']))
            out['own_base_known_differences'] = 'the state builds its income on its own form lines; AL: since V8 the Alabama standard deduction chart and the deduction of the federal income tax are applied, the start is still the federal AGI (a household with refundable credits is overstated); PA and NJ allow fewer of the federal deferral exclusions; MA taxes short-term gains at its own rate'
        else:
            out['status'] = 'unsupported'
            out['issues'].append('state_builds_its_own_tax_base_no_federal_starting_figure:'
                                 + str(rule.starting_point))
            return out
    given = {k: v for k, v in (attested or {}).items() if k in SUPPLIED_KEYS}
    #: the state exclusion of pension and retirement income, from typed streams (attested['retirement_streams'] by kind and owner) and the filers' ages (attested['people_ages']); it is added to the subtractions
    # and passed as retirement_deduction_claimed (a senior rule that is cut by it, e.g. South Carolina, then sees it). Social Security received/subtracted: attested['ss_gross'], attested['ss_subtracted'].
    if (attested or {}).get('retirement_streams'):
        from decimal import Decimal as _D
        from .state_tax.retirement_exclusion import retirement_exclusion
        ages = (attested or {}).get('people_ages') or group.get('people_ages')
        if not ages:
            out['issues'].append('retirement_streams_need_people_ages')
            return out
        rx = retirement_exclusion(group['state'], filing_status, [{'age': a} for a in ages], attested['retirement_streams'], starting,
                                  ss_gross=attested.get('ss_gross', 0), ss_subtracted=attested.get('ss_subtracted', 0), limit_divisor=attested.get('limit_divisor', 1), statements=attested.get('statements', ()))
        out['retirement_exclusion'] = {'amount': str(rx['amount']), 'layers': [{'id': l['id'], 'excluded': str(l['excluded'])} for l in rx['layers']], 'status': rx['status'], 'not_modelled': rx['not_modelled']}
        out['issues'].extend(a['code'] + ':' + group['state'] for a in rx['assumptions'] if a['code'] + ':' + group['state'] not in out['issues'])
        given['subtractions'] = str(_D(str(given.get('subtractions', '0'))) + rx['amount'])
        given['retirement_deduction_claimed'] = str(rx['amount'])
    model = rule.deduction.model if rule.deduction is not None else 'none'
    method = (attested or {}).get('deduction_method') or ('none' if model == 'none' else 'standard')
    exemptions = rule.exemptions
    if exemptions is None or exemptions.model == 'none':
        personal = 0
    else:
        personal = 2 if (filing_status == 'mfj' and not exemptions.per_return) else 1
    #  (M-069): Alabama and Utah have a special rule (state_special_rules_2026.json).
    special = special_rules().get(group['state'])
    fed_tax_paid = '0'
    fed_deduction = rule.federal_income_tax_deduction
    if special is not None and (special.get('federal_income_tax_deduction') or {}).get('allowed'):
        # Alabama, Form 40 line 12: the tax of Form 1040 line 22 plus the net investment income tax = the regular tax less the nonrefundable credits used plus the NIIT; NOT the early-withdrawal tax, the self-employment tax or the additional Medicare tax
        reg, used, niit = calc.get('regular_tax'), calc.get('nonrefundable_credits_used'), calc.get('niit')
        if reg is None or used is None or niit is None:
            out['issues'].append('federal_income_tax_for_the_state_deduction_unavailable')
            return out
        fed_tax_paid = _cents(max(_Dm(0), _Dm(str(reg)) - _Dm(str(used)) + _Dm(str(niit))))
        out['issues'].append('state_federal_income_tax_deduction_uses_the_modelled_federal_tax:' + str(group['state']))
    elif isinstance(fed_deduction, dict) and fed_deduction.get('allowed'):
        # the pipeline's bounded federal figure mixes NIIT and attested taxes, so it is not the "federal income tax paid" such a state deducts
        out['issues'].append('state_deducts_federal_income_tax_not_supported_here')
        return out
    # M-070 Alabama: one half of the self-employment tax is not an Alabama adjustment (Form 40 page 2 Part II has no such line): it is added back to the Alabama income
    _se_addback = _Dm(0)
    if special is not None and special['kind'] == 'alabama' and own_base and _Dm(str((attested or {}).get('se_deduction', '0'))) > 0:
        _se_addback = _Dm(_cents((attested or {})['se_deduction']))
        out['issues'].append('alabama_half_self_employment_tax_added_back')
    facts = {'schema_version': 'state_resident_facts_v1', 'state': group['state'], 'filing_status': filing_status,
             'starting_income': str(starting), 'federal_agi': str(agi), 'additions': str(_Dm(str(given.get('additions', '0'))) + _se_addback),
             'subtractions': str(given.get('subtractions', '0')), 'deduction_method': method,
             'itemized_deduction': str(given.get('itemized_deduction', '0')), 'personal_exemptions': personal,
             'dependent_exemptions': int(group.get('dependents') or 0), 'age65_or_blind_count': int(group.get('age65_or_blind_count') or 0),
             'federal_income_tax_paid': fed_tax_paid, 'allowed_nonrefundable_credits': str(given.get('allowed_nonrefundable_credits', '0')),
             'full_year_resident': True, 'eligibility_established': True, 'adjustments_complete': True, 'credits_complete': True,
             'source_id': 'pipeline'}
    if group.get('age65_count') is not None and group.get('blind_count') is not None:
        facts.update(age65_count=int(group['age65_count']), blind_count=int(group['blind_count']))
    if special is not None and (special['kind'] in ('utah', 'michigan') or (special['kind'] == 'alabama' and own_base)):
        facts['state_special_rules'] = True
    if special is not None and special['kind'] == 'utah':
        ded = calc.get('deduction')
        if ded is None:
            out['issues'].append('utah_federal_deduction_unavailable')
            return out
        year = int((attested or {}).get('tax_year') or engine.policy.target_year)
        ages_ut = (attested or {}).get('people_ages') or group.get('people_ages') or []
        birth_cut = int(special['retirement_credit']['birth_year_not_after']['value'])
        n_ret = sum(1 for a in ages_ut if a is not None and year - int(a) <= birth_cut)
        mil = sum((_Dm(str(v)) for v in (((attested or {}).get('retirement_streams') or {}).get('military_pension') or {}).values()), _Dm(0))
        facts['utah_credit_facts'] = {'federal_deduction': _cents(ded), 'taxable_social_security': _cents((attested or {}).get('ss_taxable', '0')), 'retirement_credit_people': n_ret,
                                      'military_retirement': _cents(mil), 'tax_exempt_interest': _cents((attested or {}).get('tax_exempt_interest', '0')), 'state_tax_in_itemized': '0',   # M-071: the caller's federal tax-exempt interest (TC-40A income) and the federal senior deduction (line 21 worksheet)
                                      'senior_deduction': _cents(calc.get('senior_deduction') or 0)}
        out['issues'].append('utah_credits_use_tax_year_2025_figures')
        if (attested or {}).get('tax_exempt_interest') is None:
            out['issues'].append('utah_tax_exempt_interest_not_given_taken_as_zero')
    if 'retirement_deduction_claimed' in given:
        facts['retirement_deduction_claimed'] = str(given['retirement_deduction_claimed'])
    try:
        res = engine.calculate_state_resident_raw_v1(facts) if light else engine.calculate_state_resident_v1(facts)      # tax_engine_10x: light = no string conversion of the detail
    except (ValueError, DecimalException) as exc:
        out['issues'].append('state_calculator_refused:' + str(exc)[:160])
        return out
    out['detail'] = res
    out['status'] = res['status']
    out['income_tax'] = res.get('income_tax_after_credits')
    if rule.has_individual_income_tax is False:
        out['before_state_adjustments'] = False
        return out
    out['before_state_adjustments'] = not any(k in (attested or {}) for k in ('additions', 'subtractions'))
    out['provisions_needing_caller_facts'] = [p['code'] for p in rule.provisions if not p['represented_in_calculation']]
    if res['status'] in ('provisional', 'complete') and out['before_state_adjustments']:
        out['status'] = 'provisional'
        out['issues'].append('state_adjustments_not_supplied')
    out['issues'].extend(i for i in res.get('issues', []) if i not in out['issues'])
    return out
