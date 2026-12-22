"""Versioned adapter for caller-established annual federal facts.

This is a bounded diagnostic, not a source-verification or filing service.
Completeness, eligibility, legal applicability and source authenticity are
caller attestations. Official 2026 filing tables and independent review are
not certified here, so this adapter never emits a final federal liability.
"""
from datetime import date, timedelta
from decimal import Context, Decimal, Inexact, InvalidOperation, localcontext

from .capital_tax import calculate_capital_year
from .federal_return import calculate_federal_bounded
from .deductions import standard_deduction
from .federal_taxes.reit_qbi import calculate_reit_qbi
from .policy_catalog import fallback_facts
from .senior_deduction import senior_deduction


def _object(value, keys, name):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(name + ' must contain exactly its versioned fields')
    return value


def _text(value, name):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(name + ' must be a nonempty unpadded string')
    return value


def _flag(value, name):
    if value is not None and type(value) is not bool:
        raise ValueError(name + ' must be a boolean or null')
    return value


def _money(value, name, *, nonnegative=False):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError(name + ' must be an exact decimal string, integer, Decimal or null')
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(name + ' is not a decimal') from exc
    if not number.is_finite() or nonnegative and number < 0:
        raise ValueError(name + ' must be finite' + (' and nonnegative' if nonnegative else ''))
    return number


def _date(value, name):
    if not isinstance(value, str):
        raise ValueError(name + ' must be an ISO calendar date')
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(name + ' must be an ISO calendar date') from exc
    if parsed.isoformat() != value:
        raise ValueError(name + ' must use YYYY-MM-DD')
    return parsed


def calculate_annual_federal_v1(facts, policy):
    """Validate annual facts and return a provisional bounded diagnostic."""
    _object(facts, ('schema_version', 'event_year', 'selected_policy_id', 'return_scope_id',
                    'filing_status', 'coverage', 'wash_status', 'capital_events',
                    'prior_carryovers', 'income', 'deduction', 'tax_computation',
                    'niit', 'credits', 'other_taxes'), 'annual facts')
    if facts['schema_version'] != 'annual_federal_facts':
        raise ValueError('unsupported annual facts version')
    year = facts['event_year']
    if type(year) is not int or not 1 <= year <= 9999:
        raise ValueError('event_year must be a calendar year')
    scope = _text(facts['return_scope_id'], 'return_scope_id')
    bundle = policy.selected_federal_bundle
    if facts['selected_policy_id'] != bundle.identity or bundle.law_year != policy.target_year:
        raise ValueError('selected policy identity does not match active law bundle')
    filing = facts['filing_status']
    if filing not in ('single', 'mfj', 'mfs', 'hoh', 'qss'):
        raise ValueError('unsupported filing status')
    specifications = {
        'coverage': ('start_date', 'end_date', 'owners', 'accounts', 'income_sources', 'complete', 'source_id'),
        'wash_status': ('final', 'pending', 'coverage_start', 'coverage_end', 'source_id'),
        'prior_carryovers': ('short', 'long', 'source_id'),
        'income': ('noncapital_income', 'adjustments', 'qualified_dividends', 'scope_supported', 'source_id'),
        'deduction': ('method', 'eligible', 'itemized_amount', 'source_id'),
        'tax_computation': ('rate_schedule_applicable', 'worksheet_applicable', 'source_id'),
        'niit': ('applicability', 'magi', 'investment_income', 'source_id'),
        'credits': ('nonrefundable_eligible', 'source_id'),
        'other_taxes': ('pre_credit', 'post_credit_excluding_niit', 'complete', 'source_id'),
    }
    if isinstance(facts['deduction'], dict) and 'standard_details' in facts['deduction']:
        specifications['deduction'] += ('standard_details',)
    if isinstance(facts['deduction'], dict) and 'senior_details' in facts['deduction']:
        specifications['deduction'] += ('senior_details',)
    if isinstance(facts['income'], dict) and 'reit_199a' in facts['income']:
        specifications['income'] += ('reit_199a',)
    if isinstance(facts['income'], dict) and 'social_security' in facts['income']:
        specifications['income'] += ('social_security',)
    groups = {name: _object(facts[name], fields, name) for name, fields in specifications.items()}
    issues = []
    for name, group in groups.items():
        if group['source_id'] is None:
            issues.append(name + '_source_missing')
        else:
            _text(group['source_id'], name + '.source_id')
    coverage = groups['coverage']
    if (_date(coverage['start_date'], 'coverage.start_date') != date(year, 1, 1)
            or _date(coverage['end_date'], 'coverage.end_date') != date(year, 12, 31)):
        issues.append('annual_coverage_period_incomplete')
    wash_start = _date(groups['wash_status']['coverage_start'], 'wash_status.coverage_start')
    wash_end = _date(groups['wash_status']['coverage_end'], 'wash_status.coverage_end')
    if wash_start > wash_end:
        raise ValueError('wash-sale coverage dates are reversed')
    for field in ('owners', 'accounts', 'income_sources'):
        values = coverage[field]
        if not isinstance(values, list):
            raise ValueError('coverage.' + field + ' must be a list')
        if not values:
            issues.append('coverage_' + field + '_missing')
        for item in values:
            _text(item, 'coverage.' + field)
        if len(set(values)) != len(values):
            raise ValueError('duplicate coverage entry')
    for group, field in (('coverage', 'complete'), ('wash_status', 'final'),
                         ('wash_status', 'pending'), ('income', 'scope_supported'),
                         ('deduction', 'eligible'), ('tax_computation', 'rate_schedule_applicable'),
                         ('tax_computation', 'worksheet_applicable'), ('other_taxes', 'complete')):
        value = _flag(groups[group][field], group + '.' + field)
        expected = field != 'pending'
        if value is not expected:
            issues.append(group + '_' + field + '_unresolved')

    event_data = facts['capital_events']
    if event_data is not None and not isinstance(event_data, list):
        raise ValueError('capital_events must be a list or null')
    events = []
    seen = set()
    if event_data is None:
        issues.append('capital_events_missing')
    else:
        for row in event_data:
            # 'wash_not_applicable' is optional: the event ledger sets it when the sale had no loss lot, so no replacement window can matter.
            keys = ('event_id', 'scope_id', 'owner_id', 'account_id', 'date', 'character', 'adjusted_gain', 'source_id')
            if isinstance(row, dict) and 'wash_not_applicable' in row:
                keys += ('wash_not_applicable',)
                if type(row['wash_not_applicable']) is not bool:
                    raise ValueError('wash_not_applicable must be a boolean')
            # 'collectible' is optional: a LONG-TERM event on a collectible (28% rate gain, see federal_taxes/collectibles.py). The classification is the caller's (collectibles_tags.py).
            if isinstance(row, dict) and 'collectible' in row:
                keys += ('collectible',)
                if type(row['collectible']) is not bool:
                    raise ValueError('collectible must be a boolean')
                if row['collectible'] and row.get('character') != 'long_term':
                    raise ValueError('a collectible event must be long_term (a short-term gain on a collectible is ordinary income: leave the flag off)')
            _object(row, keys, 'capital event')
            event_id = _text(row['event_id'], 'event_id')
            if event_id in seen:
                raise ValueError('capital event IDs must be unique')
            seen.add(event_id)
            if row['scope_id'] != scope:
                raise ValueError('capital event scope mismatch')
            owner = _text(row['owner_id'], 'capital event owner_id')
            account = _text(row['account_id'], 'capital event account_id')
            if coverage['owners'] and owner not in coverage['owners']:
                raise ValueError('capital event owner outside declared coverage')
            if coverage['accounts'] and account not in coverage['accounts']:
                raise ValueError('capital event account outside declared coverage')
            effective = _date(row['date'], 'capital event date')
            if effective.year != year:
                raise ValueError('capital event year mismatch')
            if row['character'] not in ('short_term', 'long_term', 'section_1256_gain'):
                raise ValueError('unsupported special capital character')
            if row['source_id'] is None:
                issues.append('capital_event_source_missing')
            else:
                _text(row['source_id'], 'capital event source_id')
            gain = _money(row['adjusted_gain'], 'adjusted_gain')
            if gain is None:
                issues.append('capital_event_amount_missing')
            events.append({'event_id': event_id, 'scope_id': scope, 'date': effective,
                           'character': row['character'], 'adjusted_gain': gain,
                           # honoured only for a result that is not a loss: a wash adjustment can turn a lot's apparent gain into a
                           # loss (Case A, sale S3), and such a sale still needs its replacement window covered.
                           'wash_not_applicable': row.get('wash_not_applicable') is True and gain is not None and gain >= 0,
                           'collectible': row.get('collectible') is True})

    window_events = [event for event in events if not event['wash_not_applicable']]
    if window_events:
        window = bundle.require('wash_sale_window_days', 'FED', 'all', 'days').value
        if window < 0 or window != window.to_integral_value() or window > timedelta.max.days:
            raise ValueError('invalid wash-sale window policy')
        try:
            required_start = min(event['date'] for event in window_events) - timedelta(days=int(window))
            required_end = max(event['date'] for event in window_events) + timedelta(days=int(window))
        except OverflowError as exc:
            raise ValueError('event year cannot represent the required wash window') from exc
        # Conservative: require coverage around every event that may hide a pre-wash loss (a caller-supplied adjusted
        # gain can). Events the ledger marks 'wash_not_applicable' (no loss lot in the sale) cannot, so they are exempt.
        # This does not determine a wash sale.
        if wash_start > required_start or wash_end < required_end:
            issues.append('wash_sale_window_coverage_incomplete')

    values = {}
    for group, field, nonnegative in (
        ('prior_carryovers', 'short', True), ('prior_carryovers', 'long', True),
        ('income', 'noncapital_income', False), ('income', 'adjustments', True),
        ('income', 'qualified_dividends', True), ('deduction', 'itemized_amount', True),
        ('niit', 'magi', False), ('niit', 'investment_income', True),
        ('credits', 'nonrefundable_eligible', True), ('other_taxes', 'pre_credit', True),
        ('other_taxes', 'post_credit_excluding_niit', True)):
        values[(group, field)] = _money(groups[group][field], group + '.' + field,
                                        nonnegative=nonnegative)
    method = groups['deduction']['method']
    if method not in ('basic_standard', 'standard_detailed', 'itemized'):
        raise ValueError('unsupported deduction method')
    standard = None
    if method == 'standard_detailed':
        if 'standard_details' not in groups['deduction']:
            raise ValueError('standard_detailed requires standard_details')
        details = _object(groups['deduction']['standard_details'],
                          ('dependent', 'earned_income', 'eligible_age_blind_count', 'spouse_itemizes'),
                          'standard_details')
        standard = standard_deduction(
            policy=bundle, filing_status=filing, dependent=details['dependent'],
            earned_income=_money(details['earned_income'], 'standard_details.earned_income'),
            eligible_age_blind_count=details['eligible_age_blind_count'],
            spouse_itemizes=details['spouse_itemizes'],
            eligibility_established=groups['deduction']['eligible'])
        if standard['deduction'] is None:
            issues.extend(standard['issues'])
    elif 'standard_details' in groups['deduction']:
        raise ValueError('standard_details require standard_detailed method')
    senior_in = groups['deduction'].get('senior_details')
    if senior_in is not None and 'reit_199a' in groups['income'] and groups['income']['reit_199a'] is not None             and isinstance(senior_in, dict) and senior_in.get('qualified_count'):
        # The order in which the senior deduction and the section 199A deduction reduce taxable income is not in the supplied tables.
        issues.append('senior_deduction_with_reit_199a_ordering_unsourced')
    if senior_in is not None:
        _object(senior_in, ('qualified_count', 'eligibility_established'), 'senior_details')
        if type(senior_in['qualified_count']) is not int or not 0 <= senior_in['qualified_count'] <= (2 if filing == 'mfj' else 1):
            raise ValueError('senior_details.qualified_count must be 0..2 on a joint return and 0..1 otherwise')
        if _flag(senior_in['eligibility_established'], 'senior_details.eligibility_established') is not True:
            issues.append('senior_deduction_eligibility_unresolved')
    niit = groups['niit']['applicability']
    if niit not in ('applies', 'not_applicable', 'unknown', 'computed'):
        raise ValueError('invalid NIIT applicability')
    required_amounts = [('prior_carryovers', 'short'), ('prior_carryovers', 'long'),
                        ('income', 'noncapital_income'), ('income', 'adjustments'),
                        ('income', 'qualified_dividends'), ('credits', 'nonrefundable_eligible'),
                        ('other_taxes', 'pre_credit'), ('other_taxes', 'post_credit_excluding_niit')]
    if method == 'itemized':
        required_amounts.append(('deduction', 'itemized_amount'))
    if niit == 'computed':
        # The engine works out MAGI (= its own AGI) and net investment income itself; the caller states only the OTHER investment income
        # (interest, ordinary dividends, non-qualified annuity income) that the engine cannot see here. Unknown is not zero.
        required_amounts.append(('niit', 'investment_income'))
        if groups['niit']['magi'] is not None:
            issues.append('niit_computed_must_not_supply_magi')
    elif niit == 'applies':
        required_amounts.extend((('niit', 'magi'), ('niit', 'investment_income')))
    elif niit == 'unknown':
        issues.append('niit_applicability_unknown')
    for key in required_amounts:
        if values[key] is None:
            issues.append('_'.join(key) + '_missing')
    _qd, _nc = values[('income', 'qualified_dividends')], values[('income', 'noncapital_income')]
    if _qd is not None and _nc is not None and _qd > 0 and _qd > _nc:
        # income.qualified_dividends is a SUBSET of noncapital_income. A figure larger than the whole is the usual sign it was left out of it.
        issues.append('qualified_dividends_exceed_noncapital_income')

    reit = groups['income'].get('reit_199a')
    reit_inputs = None
    if reit is not None:
        _object(reit, ('qualified_dividends', 'prior_reit_ptp_loss', 'eligibility_established',
                       'other_qbi_absent', 'source_id'), 'reit_199a')
        reit_amount = _money(reit['qualified_dividends'], 'reit_199a.qualified_dividends', nonnegative=True)
        prior_reit_loss = _money(reit['prior_reit_ptp_loss'], 'reit_199a.prior_reit_ptp_loss', nonnegative=True)
        for name in ('eligibility_established', 'other_qbi_absent'):
            if _flag(reit[name], 'reit_199a.' + name) is not True:
                issues.append('reit_199a_' + name + '_unresolved')
        if reit['source_id'] is None:
            issues.append('reit_199a_source_missing')
        else:
            _text(reit['source_id'], 'reit_199a.source_id')
        if reit_amount is None or prior_reit_loss is None:
            issues.append('reit_199a_amount_or_carryover_missing')
        reit_inputs = (reit_amount, prior_reit_loss)
    elif 'reit_199a' in groups['income']:
        issues.append('reit_199a_applicability_unknown')

    ss_in = groups['income'].get('social_security')
    ss_facts = None
    if ss_in is not None:
        _object(ss_in, ('benefits_received', 'tax_exempt_interest', 'mfs_lived_with_spouse', 'adjustments_all_deductible_in_worksheet', 'source_id'),
                'social_security')
        ss_facts = {'benefits': _money(ss_in['benefits_received'], 'social_security.benefits_received', nonnegative=True),
                    'tei': _money(ss_in['tax_exempt_interest'], 'social_security.tax_exempt_interest', nonnegative=True),
                    'lived': _flag(ss_in['mfs_lived_with_spouse'], 'social_security.mfs_lived_with_spouse'),
                    'adj_ok': _flag(ss_in['adjustments_all_deductible_in_worksheet'], 'social_security.adjustments_all_deductible_in_worksheet')}
        if ss_facts['benefits'] is None or ss_facts['tei'] is None:
            issues.append('social_security_amount_missing')
        if filing == 'mfs' and ss_facts['lived'] is None:
            issues.append('social_security_mfs_residence_unknown')
        adj = values[('income', 'adjustments')]
        if adj is not None and adj != 0 and ss_facts['adj_ok'] is not True:
            # Only some adjustments are deducted in the Social Security worksheet; which ones is not in the supplied tables.
            issues.append('social_security_adjustments_split_required')
    result = {'schema_version': 'annual_federal_result_v1', 'status': 'needs_input',
              'event_year': year, 'law_year': bundle.law_year, 'policy_id': bundle.identity,
              'return_scope_id': scope, 'issues': issues, 'federal_total': None,
              'bounded_federal_tax': None, 'capital': None, 'calculation': None,
              'standard_deduction': standard, 'reit_qbi': None,
              'provenance': {**{name: group['source_id'] for name, group in groups.items()},
                             'capital_events': {row['event_id']: row['source_id'] for row in event_data or []}},
              'policy_source_authorities': sorted({fact.authority for fact in bundle.facts}),
              'policy_fallback_facts': fallback_facts(bundle),
              'scope': 'Unrounded diagnostic from caller-established facts; not a filed-return liability.'}
    niit_unknown_only = issues == ['niit_applicability_unknown']      # everything else is resolved: still work out what the caller must attest
    if issues and not niit_unknown_only:
        return result
    kwargs = dict(events=[{k: v for k, v in event.items() if k not in ('wash_not_applicable', 'collectible')} for event in events], event_year=year, return_scope_id=scope,
                  prior_short_loss=values[('prior_carryovers', 'short')],
                  prior_long_loss=values[('prior_carryovers', 'long')], filing_status=filing,
                  policy=bundle, coverage_complete=True, wash_adjustments_final=True,
                  pending_wash_sales=False, worksheet_applicability_confirmed=True)
    with localcontext(Context(prec=40)) as context:
        context.traps[Inexact] = True
        preliminary = calculate_capital_year(taxable_income=None, **kwargs)
        net = preliminary['net_capital']
        capital_income = net if net >= 0 else -preliminary['loss_deduction']
        agi = values[('income', 'noncapital_income')] - values[('income', 'adjustments')] + capital_income
        if ss_facts is not None:
            from .social_security import taxable_social_security
            ss_result = taxable_social_security(policy, filing_status=filing, benefits=ss_facts['benefits'], agi_before=agi,
                                                tax_exempt_interest=ss_facts['tei'], mfs_lived_with_spouse=ss_facts['lived'])
            if ss_result['taxable_benefits'] is None:
                result['issues'].extend(ss_result['issues'])
                return result
            agi = agi + ss_result['taxable_benefits']
            result['social_security'] = ss_result
        preferential = values[('income', 'qualified_dividends')] + preliminary['preferential_gain']
        from .federal_taxes.collectibles import collectibles_28pct_gain
        collectibles_gain = collectibles_28pct_gain(sum((e['adjusted_gain'] for e in events if e['collectible'] and e['adjusted_gain'] is not None), Decimal(0)),
                                                    values[('prior_carryovers', 'long')], preliminary['short_net'], preliminary['preferential_gain'])
        niit_note = None
        if niit == 'unknown' or niit == 'not_applicable':
            threshold = bundle.require('niit_threshold', 'FED', filing, 'usd').value
            result['niit_inputs'] = {'adjusted_gross_income': agi, 'niit_threshold': threshold,
                                     'known_investment_income': values[('income', 'qualified_dividends')] + max(net, Decimal(0)),
                                     'note': 'Attest niit.applicability "applies" with magi = adjusted_gross_income and investment_income at least '
                                             'known_investment_income plus any interest, ordinary dividends and annuity income not counted here, '
                                             'or "not_applicable" when AGI is not over the threshold.'}
        if niit_unknown_only:
            result['capital'] = {**preliminary, 'status': 'needs_input'}
            return result
        niit_magi_used, niit_base_used, niit_mode = values[('niit', 'magi')], values[('niit', 'investment_income')], niit
        if niit == 'computed':
            threshold = bundle.require('niit_threshold', 'FED', filing, 'usd').value
            niit_magi_used = agi
            niit_base_used = values[('income', 'qualified_dividends')] + max(net, Decimal(0)) + values[('niit', 'investment_income')]
            niit_mode = 'applies'
            result['niit_computed'] = {'magi': agi, 'niit_threshold': threshold, 'net_investment_income': niit_base_used,
                                       'other_investment_income_supplied': values[('niit', 'investment_income')]}
        if niit == 'not_applicable':
            # An attestation contradicted by facts this function holds: AGI over the NIIT threshold, with investment income it can see.
            threshold = bundle.require('niit_threshold', 'FED', filing, 'usd').value
            if agi > threshold:
                known_investment_income = values[('income', 'qualified_dividends')] + max(net, Decimal(0))
                if known_investment_income > 0:
                    result['issues'].append('niit_not_applicable_contradicts_agi_over_threshold')
                    result['capital'] = {**preliminary, 'status': 'needs_input'}
                    return result
                niit_note = 'niit_attested_not_applicable_agi_above_threshold'
        senior = None
        if senior_in is not None:
            senior = senior_deduction(policy, filing_status=filing, qualified_count=senior_in['qualified_count'], magi=agi,
                                      eligibility_established=True, event_year=year)
            if senior['deduction'] is None:
                result['issues'].extend(senior['issues'])
                return result
            result['issues'].extend(senior['issues'])
        senior_amount = senior['deduction'] if senior is not None else Decimal(0)
        qbi_amount = Decimal(0)
        if reit_inputs is not None:
            if method == 'basic_standard':
                deduction_before_qbi = bundle.require('standard_deduction_basic', 'FED', filing, 'usd').value
            elif method == 'standard_detailed':
                deduction_before_qbi = standard['deduction']
            else:
                deduction_before_qbi = values[('deduction', 'itemized_amount')]
            reit_result = calculate_reit_qbi(
                policy=bundle, qualified_reit_dividends=reit_inputs[0], prior_reit_ptp_loss=reit_inputs[1],
                taxable_before_qbi=max(Decimal(0), agi - deduction_before_qbi - senior_amount),
                net_capital_gain_and_qualified_dividends=preferential,
                eligibility_established=True, other_qbi_absent=True)
            qbi_amount = reit_result['deduction']
            result['reit_qbi'] = reit_result
            result['provenance']['reit_199a'] = reit['source_id']
        bounded = calculate_federal_bounded(
            policy=policy, filing_status=filing, adjusted_gross_income=agi,
            preferential_income=preferential - collectibles_gain, collectibles_gain=collectibles_gain, income_complete=True, income_scope_supported=True,
            deduction_method=method, deduction_eligible=True,
            itemized_deduction=values[('deduction', 'itemized_amount')], rate_schedule_applicable=True,
            niit_applicability=niit_mode, niit_magi=niit_magi_used,
            net_investment_income=niit_base_used,
            pre_credit_other_tax=values[('other_taxes', 'pre_credit')],
            allowed_nonrefundable_credits=values[('credits', 'nonrefundable_eligible')],
            post_credit_other_tax=values[('other_taxes', 'post_credit_excluding_niit')],
            components_complete=True,
            standard_deduction_override=standard['deduction'] if standard is not None else None,
            qbi_deduction=qbi_amount, senior_deduction=senior_amount)
        if bounded['status'] != 'complete':
            result['issues'].extend(bounded['issues'])
            return result
        capital = calculate_capital_year(taxable_income=agi - bounded['deduction'] - qbi_amount - senior_amount, **kwargs)
        # The inner helpers' complete statuses mean only bounded arithmetic;
        # externally, both remain provisional until legal review is complete.
        capital['status'] = 'provisional'
        capital['collectibles_28pct_gain'] = collectibles_gain
        bounded['status'] = 'provisional'
        if senior is not None:
            bounded['senior_deduction'] = senior['deduction']
            result['senior_deduction'] = {'qualified_count': senior_in['qualified_count'], 'trace': senior['trace'],
                                          'assumptions': senior['assumptions']}
        result.update({'status': 'provisional', 'bounded_federal_tax': bounded['federal_total'],
                       'capital': capital, 'calculation': bounded})
        result['issues'].extend(('caller_attestations_not_independently_verified',
                                 'filing_method_and_independent_review_unverified'))
        if reit is None:
            result['issues'].append('qbi_deduction_not_evaluated')
        if niit_note:
            result['issues'].append(niit_note)
    return result
