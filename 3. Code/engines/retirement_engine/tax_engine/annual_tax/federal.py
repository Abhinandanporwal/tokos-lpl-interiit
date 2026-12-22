"""Federal calculations over supplied fields, with explicit annual-completeness gaps.

Numeric helpers are INTERNAL interfaces, not additional accepted client schemas.
All dollar arithmetic uses Decimal without intermediate rounding.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Iterable

from .core import Component, Context, D, Issue, ZERO

FILING = {'single': 'single', 'married_joint': 'mfj', 'married_separate': 'mfs',
          'head_of_household': 'hoh', 'qualifying_surviving_spouse': 'qss'}


class PolicyGap(ValueError):
    pass


def _trace(policy: Any, result: Component, rows: Iterable[dict[str, str]], operation: str) -> None:
    for row in rows:
        result.trace.append({'operation': operation, 'policy': policy.reference(row)})
        if row['is_fallback'] == '1':
            if result.status == 'complete':
                result.status = 'provisional'
            entry = {'code': 'earlier_policy', 'source_year': row['tax_year'],
                     'fact_id': row['fact_id'], 'policy_year': 2026,
                     'note': 'Latest supplied earlier value; not verified 2026 law.'}
            if entry not in result.assumptions:
                result.assumptions.append(entry)
        if row['source'] == 'tax_team':
            entry = {'code': 'tax_team_not_independently_verified', 'fact_id': row['fact_id'],
                     'verification': row['verification'], 'source_year': row['tax_year']}
            if entry not in result.assumptions:
                result.assumptions.append(entry)


def _bundle_fact(policy: Any, result: Component, name: str, filing: str, unit: str) -> Decimal:
    """Resolve a covered selected fact without falling back to legacy values."""
    bundle = policy.selected_federal_bundle
    if bundle.law_year != policy.target_year:
        raise PolicyGap('Selected federal bundle does not match the policy target year')
    fact = bundle.require(name, 'FED', filing, unit)
    result.trace.append({'operation': 'selected_federal_policy_fact',
                         'bundle_id': bundle.bundle_id, 'bundle_identity': bundle.identity,
                         'law_year': bundle.law_year, 'parameter': fact.parameter,
                         'filing_status': fact.filing_status, 'unit': fact.unit,
                         'value': fact.value, 'source_year': fact.source_year,
                         'authority': fact.authority, 'evidence_status': fact.evidence_status})
    assumption = {'code': 'federal_bundle_independent_review_pending',
                  'bundle_id': bundle.bundle_id,
                  'note': 'Source-checked selected federal policy; independent review remains pending.'}
    if assumption not in result.assumptions:
        result.assumptions.append(assumption)
    if result.status == 'complete':
        result.status = 'provisional'
    return fact.value


def parameter(policy: Any, result: Component, aliases: Iterable[str], filing: str,
              unit: str) -> Decimal:
    """Resolve documented equivalent names, reject same-year numeric conflicts.

    Prefer 2026; otherwise latest earlier numeric year; undated only if no dated
    candidate. Equal duplicate values retain every row in the trace.
    """
    names = set(aliases)
    if getattr(policy, 'selected_federal_bundle', None) is not None:
        mapped = None
        selected_filing = filing
        if 'standard_deduction' in names:
            mapped = 'standard_deduction_basic'
        elif 'additional_standard_deduction_aged_or_blind' in names:
            mapped = ('standard_deduction_additional_aged_blind_unmarried_not_surviving'
                      if filing in ('single', 'hoh') else 'standard_deduction_additional_aged_blind_other')
            selected_filing = 'all'
        elif 'ltcg_zero_rate_max_taxable_income' in names:
            mapped = 'ltcg_zero_upper'
        elif 'ltcg_fifteen_rate_max_taxable_income' in names:
            mapped = 'ltcg_fifteen_upper'
        elif 'capital_loss_deduction_limit' in names:
            mapped = 'capital_loss_limit'
        elif 'niit_threshold' in names or 'niit_rate' in names:
            mapped = next(name for name in ('niit_threshold', 'niit_rate') if name in names)
        else:
            rate_names = {'qdcg_worksheet_line9_rate': 'ltcg_rate_zero',
                          'qdcg_worksheet_line18_rate': 'ltcg_rate_fifteen',
                          'qdcg_worksheet_line21_rate': 'ltcg_rate_twenty'}
            hits = names.intersection(rate_names)
            if len(hits) == 1:
                mapped = rate_names[next(iter(hits))]
                selected_filing = 'all'
        if mapped is not None:
            return _bundle_fact(policy, result, mapped, selected_filing, unit)
    rows = [r for r in policy.rows if r['jurisdiction'] == 'FED' and r['param'] in names
            and r['filing_status'] == filing and r['unit_std'] == unit
            and r['value_std'] != '' and not r['unit_flag']
            and (r['tax_year'] == 'undated' or r['tax_year'].isdigit() and int(r['tax_year']) <= 2026)]
    if not rows:
        raise PolicyGap(f'Missing usable {unit} policy parameter {sorted(names)} for {filing}')
    years = [int(r['tax_year']) for r in rows if r['tax_year'].isdigit()]
    year = str(max(years)) if years else 'undated'
    rows = [r for r in rows if r['tax_year'] == year]
    values = {D(r['value_std']) for r in rows}
    if len(values) != 1:
        raise PolicyGap('Conflicting equivalent parameters: ' + ', '.join(r['fact_id'] for r in rows))
    _trace(policy, result, rows, 'resolve_parameter')
    return next(iter(values))


def ordinary_schedule(policy: Any, filing: str, result: Component | None = None
                      ) -> list[tuple[Decimal | None, Decimal]]:
    """2026 marginal schedule from ordinary_brackets rows; validate every pairing."""
    result = result if result is not None else Component()
    if getattr(policy, 'selected_federal_bundle', None) is not None:
        bundle = policy.selected_federal_bundle
        count = _bundle_fact(policy, result, 'ordinary_bracket_count', filing, 'count')
        if count < 1 or count > len(bundle.facts) or count != count.to_integral_value():
            raise PolicyGap('Invalid selected ordinary bracket count')
        indices = []
        upper_indices = []
        for fact in bundle.facts:
            if (fact.jurisdiction == 'FED' and fact.filing_status == filing
                    and fact.parameter.startswith(('ordinary_rate_', 'ordinary_upper_'))
                    and fact.effective_from <= bundle.law_year <= fact.effective_through):
                is_rate = fact.parameter.startswith('ordinary_rate_')
                suffix = fact.parameter.removeprefix('ordinary_rate_' if is_rate else 'ordinary_upper_')
                if not suffix.isdigit() or int(suffix) < 1:
                    raise PolicyGap('Invalid selected ordinary bracket index')
                (indices if is_rate else upper_indices).append(int(suffix))
        if (sorted(indices) != list(range(1, int(count) + 1))
                or sorted(upper_indices) != list(range(1, int(count)))):
            raise PolicyGap('Selected ordinary brackets are missing or ambiguous')
        schedule = []
        for i in sorted(indices):
            rate = _bundle_fact(policy, result, f'ordinary_rate_{i}', filing, 'fraction')
            upper = (_bundle_fact(policy, result, f'ordinary_upper_{i}', filing, 'usd')
                     if i < len(indices) else None)
            schedule.append((upper, rate))
        if (any(rate < ZERO or rate > D(1) for _, rate in schedule)
                or any(up is not None and up <= ZERO for up, _ in schedule)
                or any(schedule[i][0] >= schedule[i + 1][0] for i in range(len(schedule) - 2))):
            raise PolicyGap('Invalid selected ordinary bracket bounds or rates')
        return schedule
    rows = [r for r in policy.rows if r['jurisdiction'] == 'FED'
            and r['filing_status'] == filing and r['tax_year'] == '2026'
            and r['param'] in ('ordinary_brackets.rate', 'ordinary_brackets.up_to_taxable_income')]
    rates: dict[int, set[Decimal]] = {}
    uppers: dict[int, set[Decimal]] = {}
    for row in rows:
        if row['unit_flag'] or not row['value_std']:
            raise PolicyGap('Unusable ordinary bracket: ' + row['fact_id'])
        index = int(row['condition'].removeprefix('row '))
        expected = 'fraction' if row['param'].endswith('.rate') else 'usd'
        if row['unit_std'] != expected:
            raise PolicyGap('Wrong ordinary bracket unit: ' + row['fact_id'])
        (rates if expected == 'fraction' else uppers).setdefault(index, set()).add(D(row['value_std']))
    if sorted(rates) != list(range(1, 8)) or sorted(uppers) != list(range(1, 7)):
        raise PolicyGap('2026 ordinary schedule requires seven rates and six bounded thresholds')
    if any(len(v) != 1 for v in list(rates.values()) + list(uppers.values())):
        raise PolicyGap('Conflicting same-year ordinary bracket rows')
    schedule = [(next(iter(uppers[i])) if i in uppers else None, next(iter(rates[i]))) for i in rates]
    schedule.sort(key=lambda pair: D('Infinity') if pair[0] is None else pair[0])
    if any(not ZERO <= rate <= D(1) for _, rate in schedule):
        raise PolicyGap('Ordinary schedule rates outside fractional units')
    # The original table retained on each row explicitly prints null top bound.
    if not any('null' in r['source_value_original'] for r in rows):
        raise PolicyGap('Unbounded top ordinary bracket not established')
    _trace(policy, result, rows, '2026_ordinary_schedule')
    return schedule


def bracket_tax(taxable: Decimal, schedule: list[tuple[Decimal | None, Decimal]]) -> Decimal:
    """Marginal rate schedule; this is not the IRS under-$100k Tax Table."""
    if taxable < ZERO:
        raise ValueError('taxable income must be nonnegative')
    tax = ZERO
    lower = ZERO
    for upper, rate in schedule:
        part = max(ZERO, taxable - lower) if upper is None else max(ZERO, min(taxable, upper) - lower)
        tax += part * rate
        if upper is None or taxable <= upper:
            break
        lower = upper
    return tax


def preferential_tax(ordinary: Decimal, preferential: Decimal, zero_upper: Decimal,
                     fifteen_upper: Decimal, zero_rate: Decimal, fifteen_rate: Decimal,
                     twenty_rate: Decimal) -> dict[str, Decimal]:
    """QDCG stacking arithmetic from B0438 worksheet lines 5-21."""
    if min(ordinary, preferential) < ZERO or fifteen_upper < zero_upper:
        raise ValueError('nonnegative income and ordered thresholds required')
    zero_part = min(preferential, max(ZERO, zero_upper - ordinary))
    fifteen_part = min(preferential - zero_part, max(ZERO, fifteen_upper - ordinary - zero_part))
    twenty_part = preferential - zero_part - fifteen_part
    return {'zero_rate_amount': zero_part, 'fifteen_rate_amount': fifteen_part,
            'twenty_rate_amount': twenty_part,
            'tax': zero_part * zero_rate + fifteen_part * fifteen_rate + twenty_part * twenty_rate}


def capital_gain_tax_with_collectibles(taxable: Decimal, adjusted_net_gain: Decimal, collectibles_gain: Decimal,
                                       schedule: list[tuple[Decimal | None, Decimal]], zero_upper: Decimal, fifteen_upper: Decimal,
                                       zero_rate: Decimal, fifteen_rate: Decimal, twenty_rate: Decimal, collectibles_rate: Decimal) -> dict[str, Decimal]:
    """Tax with a 28%-rate (collectibles) gain: 26 U.S.C. 1(h)(1)(A)-(F), no unrecaptured section 1250 gain (added 18 Nov 2026; structure from the statute, not from a data row).

    taxable             taxable income T
    adjusted_net_gain   qualified dividends + the 0/15/20 long-term gain (net capital gain WITHOUT the 28% gain)
    collectibles_gain   the 28% rate gain, already inside taxable income
    (A) regular rates on A = max(T - net capital gain, min(Y, T - adjusted net gain)), Y = the top of the last ordinary band below 25%
    (B) 0% on the adjusted net gain up to  zero_upper - (T - adjusted net gain)
    (C) 15% on the next part, up to  fifteen_upper - (A + the 0% part)   [measured WITHOUT the 28% gain: it does not push the other gains into the 20% band]
    (D) 20% on the rest of the adjusted net gain
    (F) 28% on what is left of T (the collectibles gain above the ordinary bands below 25%)
    The tax is never more than the regular tax on T ("shall not exceed")."""
    if min(taxable, adjusted_net_gain, collectibles_gain) < ZERO or fifteen_upper < zero_upper:
        raise ValueError('nonnegative income and ordered thresholds required')
    ancg = min(taxable, adjusted_net_gain)
    coll = min(collectibles_gain, taxable - ancg)
    below_25_top = ZERO
    for upper, rate in schedule:
        if rate < Decimal('0.25'):
            below_25_top = taxable if upper is None else upper
    a_base = max(taxable - (ancg + coll), min(below_25_top, taxable - ancg))
    ordinary_tax = bracket_tax(a_base, schedule)
    zero_part = min(ancg, max(ZERO, zero_upper - (taxable - ancg)))
    fifteen_part = min(ancg - zero_part, max(ZERO, fifteen_upper - (a_base + zero_part)))
    twenty_part = ancg - zero_part - fifteen_part
    capped_part = taxable - a_base - ancg
    total = ordinary_tax + zero_part * zero_rate + fifteen_part * fifteen_rate + twenty_part * twenty_rate + capped_part * collectibles_rate
    all_ordinary = bracket_tax(taxable, schedule)
    return {'tax': min(total, all_ordinary), 'sum_of_parts': total, 'regular_tax_on_all_income': all_ordinary, 'ordinary_amount': a_base,
            'zero_rate_amount': zero_part, 'fifteen_rate_amount': fifteen_part, 'twenty_rate_amount': twenty_part,
            'collectibles_at_cap_rate_amount': capped_part, 'adjusted_net_gain': ancg, 'collectibles_gain_used': coll}


def net_capital(short: Decimal, long: Decimal, loss_limit: Decimal) -> dict[str, Decimal | None]:
    """CAP-01 netting. Carryovers need adjusted-taxable-income mechanics, not guessed."""
    total = short + long
    preferred = max(ZERO, min(long, total))
    return {'net_short_term': short, 'net_long_term': long, 'net_capital': total,
            'ordinary_gain': max(ZERO, total - preferred), 'preferential_gain': preferred,
            'capital_loss_deduction': min(loss_limit, max(ZERO, -total)),
            'next_year_short_term_carryover': None, 'next_year_long_term_carryover': None}


def _tax_base(value: Decimal, name: str, *, allow_negative: bool = False) -> Decimal:
    """Require exact internal tax bases, not profile gross-income surrogates."""
    if not isinstance(value, Decimal) or not value.is_finite() or not allow_negative and value < ZERO:
        raise ValueError(f'{name} must be a finite Decimal' + ('' if allow_negative else ' >= 0'))
    return value


def niit_from_tax_bases(niit_magi: Decimal, net_investment_income: Decimal,
                        filing: str, policy: Any) -> Component:
    """INTERNAL: exact NIIT-specific MAGI and already-net NII are prerequisites.

    These bases are deliberately not exposed as a replacement external input
    schema. The current Persona generic ACA MAGI estimate cannot supply them.
    """
    _tax_base(niit_magi, 'NIIT MAGI', allow_negative=True)
    _tax_base(net_investment_income, 'net investment income')
    result = Component(status='provisional')
    threshold = parameter(policy, result, ['niit_threshold'], filing, 'usd')
    rate = parameter(policy, result, ['niit_rate'], 'all', 'fraction')
    excess = max(ZERO, niit_magi - threshold)
    result.values = {'niit_specific_magi': niit_magi, 'net_investment_income': net_investment_income,
                     'threshold': threshold, 'magi_excess': excess,
                     'tax_base': min(net_investment_income, excess),
                     'tax': min(net_investment_income, excess) * rate}
    laws = [r for r in policy.law_text if r['law_id'] == 'NIIT-FED-IRC1411']
    if not laws:
        raise PolicyGap('Missing supplied NIIT-FED-IRC1411 lesser-of rule')
    result.trace.append({'operation': 'niit_lesser_of', 'source_table': 'tables/law_text_verbatim.csv',
                         'law_records': laws, 'input_scope': 'Internal, verified NIIT-specific tax bases only.'})
    _trace(policy, result, [r for r in policy.rows if r['fact_id'] in
            ['L-B0013-V00009','L-B0013-V00010','L-B0013-V00011','L-B0013-V00013','L-B0013-V00019']],
           'nii_definition_and_qualified_plan_exclusion')
    return result


def additional_medicare_from_tax_bases(medicare_wages: Decimal, se_medicare_income: Decimal,
                                       filing: str, policy: Any) -> Component:
    """INTERNAL: amount on established Medicare wages + SE Medicare tax base.

    Gross earned_income and prior_year_fica_wages cannot serve as current bases.
    RRTA and mixed RRTA cases are outside this helper's scope.
    """
    _tax_base(medicare_wages, 'current Medicare wages')
    _tax_base(se_medicare_income, 'current SE Medicare income')
    result = Component(status='complete')
    threshold = parameter(policy, result, ['additional_medicare_threshold', 'additional_medicare_tax_threshold'], filing, 'usd')
    rate = parameter(policy, result, ['additional_medicare_rate'], 'all', 'fraction')
    base = max(ZERO, medicare_wages + se_medicare_income - threshold)
    result.values = {'medicare_wages': medicare_wages, 'se_medicare_income': se_medicare_income,
                     'threshold': threshold, 'tax_base': base, 'tax': base * rate,
                     'scope': 'Non-RRTA liability arithmetic from established current-year Medicare bases; not employer withholding.'}
    _trace(policy, result, [r for r in policy.rows if r['fact_id'] == 'L-B0013-V00052'], 'combine_medicare_wages_and_se_income')
    if filing == 'qss':
        conflicts = [r for r in policy.rows if r['fact_id'] == 'T-parameters-142-additional_medicare_tax_threshold_add_med_thresh_qss_qualify']
        if conflicts:
            _trace(policy, result, conflicts, 'rejected_conflicting_tax_team_qss_threshold')
            result.assumptions.append({'code': 'resolved_source_conflict',
                'selected': 'Loop 2026 Form 8959 QSS threshold', 'selected_threshold': threshold,
                'rejected': [r['fact_id'] for r in conflicts],
                'reason': 'Data guide prefers loop-verified sources; QSS NIIT and Additional Medicare thresholds are different taxes, as flagged in L-B0013-V00050.'})
            result.status = 'provisional'
    return result


def _get(persona: dict[str, Any], path: str, result: Component, *, nullable: bool = False) -> Any:
    if any(path == marked or path.startswith(marked + '/') for marked in persona.get('unknown_fields', [])):
        result.issues.append(Issue('unknown_client_fact', path, 'Listed in unknown_fields; not zero.'))
        return None
    value: Any = persona
    try:
        for key in path.strip('/').split('/'):
            value = value[int(key)] if isinstance(value, list) else value[key]
    except (KeyError, IndexError, TypeError):
        result.issues.append(Issue('missing_client_fact', path, 'Required represented input is absent.'))
        return None
    if value is None and not nullable:
        result.issues.append(Issue('unknown_client_fact', path, 'Required amount or fact is null; not zero.'))
    return value


def _age(birth: str, valuation: str) -> int:
    b, v = date.fromisoformat(birth), date.fromisoformat(valuation)
    return v.year - b.year - ((v.month, v.day) < (b.month, b.day))


def assemble_income(ctx: Context) -> Component:
    p, result = ctx.persona, Component(status='unsupported')
    ledger: list[dict[str, Any]] = []
    known = ZERO
    preferential = ZERO
    exempt = ZERO
    represented_complete = True

    def entry(path: str, amount: Any, character: str, owner: str, jurisdiction: Any,
              *, taxable_fraction: Decimal = D(1)) -> None:
        nonlocal known, preferential, exempt, represented_complete
        value = None if amount is None else D(str(amount)) * taxable_fraction
        ledger.append({'character': character, 'amount': value, 'owner': owner,
                       'jurisdiction': jurisdiction, 'input_path': path,
                       'provenance': [x for x in p.get('provenance', []) if x.get('field') == path]})
        if value is None:
            represented_complete = False
        elif character == 'tax_exempt_interest':
            exempt += value
        else:
            known += value
            if character == 'qualified_dividends':
                preferential += value

    household = p.get('household', {})
    fs = household.get('filing_status')
    people = [('primary', household.get('primary')), ('spouse', household.get('spouse'))]
    if fs == 'married_separate':
        people = people[:1]
        if household.get('spouse') is not None:
            result.issues.append(Issue('mfs_income_ownership', '/household/spouse',
                'Spouse income is excluded from the primary separate return; community-property allocation rules/facts are not implemented.', 'unsupported'))
    for owner, person in people:
        if person is None:
            continue
        base = '/household/' + owner
        residency = _get(p, base + '/tax_residency_status', result)
        if residency not in ('us_citizen', 'resident_alien'):
            represented_complete = False
            result.issues.append(Issue('tax_residency_unsupported', base + '/tax_residency_status',
                'Nonresident/dual-status annual tax rules are not implemented.', 'unsupported'))
        amount = _get(p, base + '/earned_income/annual_gross', result)
        self_employed = _get(p, base + '/earned_income/self_employed', result)
        if amount is not None and D(str(amount)) != ZERO and self_employed:
            result.issues.append(Issue('self_employment_gross_not_profit', base + '/earned_income/annual_gross',
                'Annual gross earned income is not a supplied net business profit or Schedule SE base.', 'unsupported'))
            amount = None
        entry(base + '/earned_income/annual_gross', amount, 'earned_income', owner, household.get('state'))
        # Gross wages do not identify W-2 box 1 or whether contribution exclusions
        # are already reflected. Do not subtract contribution fields twice.
        contributions = person.get('contributions', {})
        for key in ('traditional_401k', 'sep_or_solo_401k', 'simple_ira'):
            value = _get(p, base + '/contributions/' + key, result)
            if value is None or D(str(value)) > ZERO:
                represented_complete = False
                result.issues.append(Issue('contribution_deductibility_unresolved', base + '/contributions/' + key,
                    'Deductibility/eligibility and whether annual_gross or above_the_line_adjustments already reflect this contribution are not established.', 'unsupported'))
        # Traditional IRA and HSA deductions are not recomputed from deposits:
        # PARAMETERS Table 10 supplies their above-the-line deduction aggregate.
        # The aggregate is read once below; its unknown flag remains authoritative.
        benefit = _get(p, base + '/social_security/annual_benefit_at_claim_age', result)
        if benefit is None:
            represented_complete = False
        elif D(str(benefit)) > ZERO:
            birth = _get(p, base + '/date_of_birth', result)
            claim = _get(p, base + '/social_security/claim_age', result)
            if birth is None or claim is None:
                represented_complete = False
            if birth and p.get('valuation_date') and claim is not None and _age(birth, p['valuation_date']) >= D(str(claim)):
                represented_complete = False
                result.issues.append(Issue('social_security_actual_receipts_missing', base + '/social_security',
                    'Benefit at claim age is an estimate; actual current-year benefits/lump sums and start-month are not represented. Section 86 annual inclusion is not guessed.'))

    primary = household.get('primary') or {}
    age = _age(primary['date_of_birth'], p['valuation_date']) if primary.get('date_of_birth') and p.get('valuation_date') else None
    ordinary_divs = qualified_divs = ZERO
    unresolved_overlap = False
    exempt_stream = ZERO
    supported = {'interest', 'ordinary_dividends', 'qualified_dividends', 'tax_exempt_interest', 'pension', 'annuity', 'part_time'}
    for i, stream in enumerate(p.get('retirement', {}).get('other_income', [])):
        base = f'/retirement/other_income/{i}'
        start = _get(p, base + '/start_age', result)
        end = _get(p, base + '/end_age', result, nullable=True)
        if age is None or start is None or base + '/end_age' in p.get('unknown_fields', []):
            represented_complete = False
            continue
        if age < D(str(start)) or end is not None and age > D(str(end)):
            result.trace.append({'operation': 'exclude_inactive_annual_stream', 'input_path': base,
                                 'valuation_age': age, 'start_age': start, 'end_age': end})
            continue
        amount = _get(p, base + '/annual_amount', result)
        typ = stream.get('type')
        owner = stream.get('owner')
        if fs == 'married_separate' and owner in ('spouse', 'joint'):
            represented_complete = False
            result.issues.append(Issue('mfs_stream_allocation', base + '/owner', 'Separate-return share of joint/spouse streams is not represented.', 'unsupported'))
            continue
        fraction = D(1)
        if typ not in supported:
            amount = None
            result.issues.append(Issue('income_character_unsupported', base + '/type',
                'This stream requires additional character/expense/inclusion rules before annual taxation.', 'unsupported'))
        elif typ in ('pension', 'annuity'):
            f = _get(p, base + '/taxable_fraction', result)
            if f is None:
                amount = None
            else:
                fraction = D(str(f))
        if typ == 'part_time' and amount is not None and D(str(amount)) > ZERO:
            earned_entries = [x for x in ledger if x['character'] == 'earned_income'
                              and (x['owner'] == owner or owner == 'joint')
                              and x['amount'] is not None and x['amount'] > ZERO]
            if earned_entries:
                represented_complete = False
                unresolved_overlap = True
                result.issues.append(Issue('earned_stream_overlap', base + '/annual_amount',
                    'Part-time income stream and annual_gross earned income may overlap; the supplied schema does not establish disjoint receipts.'))
        if typ == 'ordinary_dividends' and amount is not None:
            ordinary_divs += D(str(amount))
        if typ == 'qualified_dividends' and amount is not None:
            qualified_divs += D(str(amount))
        if typ == 'tax_exempt_interest' and amount is not None:
            exempt_stream += D(str(amount))
        entry(base + '/annual_amount', amount, typ or 'unresolved', owner, stream.get('source_state'), taxable_fraction=fraction)
        if typ == 'annuity':
            ledger[-1]['qualified_plan'] = _get(p, base + '/qualified', result, nullable=True)
            ledger[-1]['qualified_plan_input_path'] = base + '/qualified'
    if ordinary_divs > ZERO and qualified_divs > ZERO:
        represented_complete = False
        unresolved_overlap = True
        result.issues.append(Issue('dividend_overlap', '/retirement/other_income',
            'Qualified dividends are part of ordinary dividends (L-B0029-V00008); schema does not state whether these separate streams overlap. Supply an unambiguous source record through the contract owner; do not sum both.', 'needs_input', 'L-B0029-V00008'))
    tax_exempt = _get(p, '/tax_inputs/tax_exempt_interest', result)
    if tax_exempt is None:
        represented_complete = False
    elif D(str(tax_exempt)) > ZERO and exempt_stream > ZERO:
        represented_complete = False
        unresolved_overlap = True
        result.issues.append(Issue('tax_exempt_interest_overlap', '/tax_inputs/tax_exempt_interest',
            'Aggregate tax_exempt_interest and an income stream are both nonzero; inclusion/overlap is not specified.'))
    elif exempt_stream == ZERO:
        entry('/tax_inputs/tax_exempt_interest', tax_exempt, 'tax_exempt_interest', 'joint', household.get('state'))
    adjustments = _get(p, '/tax_inputs/above_the_line_adjustments', result)
    if adjustments is None:
        represented_complete = False
    for carry in ('capital_loss_carryover_short_term', 'capital_loss_carryover_long_term', 'suspended_passive_losses', 'nol_carryover'):
        amount = _get(p, '/tax_inputs/' + carry, result)
        if amount is None or D(str(amount)) > ZERO:
            represented_complete = False
            result.issues.append(Issue('carryover_dependency_unresolved', '/tax_inputs/' + carry,
                'Carryover preserved; full annual realization/income/taxable-income mechanics required to apply it.', 'unsupported'))
    # New CI 0.1.0 explicitly reports Roth distribution taxable parts. Consume
    # only those realized-report rows; conversions history is not an annual event.
    event_ids: set[str] = set()
    for event in ctx.realizations.values.get('reported_taxable_events', []):
        event_id = event.get('event_id')
        if not event_id or event_id in event_ids:
            represented_complete = False
            unresolved_overlap = True
            result.issues.append(Issue('duplicate_reported_event', '/realizations/reported_taxable_events',
                'Reported account event identity is absent or duplicated; event is not added twice.'))
            continue
        event_ids.add(event_id)
        owner = event.get('owner')
        amount = event.get('amount')
        if owner not in ('primary', 'spouse', 'joint') or fs == 'married_separate' and owner != 'primary':
            represented_complete = False
            result.issues.append(Issue('reported_event_owner_allocation', event.get('input_path', '/CI_PI/accounts'),
                'Reported account owner cannot be allocated to this household return from supplied fields.', 'unsupported'))
            continue
        if amount is not None:
            amount = D(str(amount))
            if not amount.is_finite() or amount < ZERO:
                raise ValueError('Invalid reported taxable event amount')
        if amount is not None and amount > ZERO and any(
                item['character'] in ('pension', 'annuity', 'other', 'trust_distribution')
                and item['amount'] is not None and item['amount'] > ZERO
                and (owner == 'joint' or item['owner'] == 'joint' or owner == item['owner']) for item in ledger):
            represented_complete = False
            unresolved_overlap = True
            result.issues.append(Issue('reported_account_income_overlap', event.get('input_path', '/CI_PI/accounts'),
                'Reported account distribution and Persona retirement-income stream may describe the same receipt; the contracts do not declare them disjoint.'))
        entry(event.get('input_path', '/CI_PI/accounts'), amount,
              'reported_roth_distribution', owner, event.get('jurisdiction'))
        ledger[-1].update({'event_id': event_id, 'account_id': event.get('account_id'),
                          'reported_income_character': event.get('character'),
                          'provenance': event.get('provenance', []),
                          'taxable_part_basis': 'Caller-reported Roth taxable_part, not recomputed Roth ordering/qualification.'})
    unresolved_events = ctx.realizations.values.get('unresolved_reported_distributions', [])
    if unresolved_events:
        represented_complete = False
        result.issues.append(Issue('reported_distribution_taxable_part_unresolved', '/realizations/unresolved_reported_distributions',
            'CI explicitly reports distributions for which annual taxable part/pro-rata/owner allocation remains unresolved.', 'unsupported'))
    result.issues.append(Issue('annual_events_not_represented', '/CI_PI',
        'CI does not establish a complete annual sale/payment/realization ledger or completeness attestation. Explicit reported account facts are preserved separately; full annual gross income and AGI cannot be certified.',
        'unsupported', ctx.validation.values.get('contract_source', 'CI_PI/ci/schema/ci.schema.json')))
    result.values = {'ledger': ledger, 'known_taxable_income_subtotal': None if unresolved_overlap else known,
        'represented_income_gross': known if represented_complete else None,
        'represented_income_agi': known - D(str(adjustments)) if represented_complete else None,
        'gross_income': None, 'agi': None,
        'ordinary_income': known - preferential if represented_complete else None,
        'preferential_income': preferential if represented_complete else None,
        'tax_exempt_interest': exempt if represented_complete else None,
        'scope': 'Annualized Persona streams active at valuation age plus explicit reported CI taxable distributions, not a complete calendar-year return. No sale inference, inflation or projection.'}
    result.trace.append({'operation': 'assemble_represented_income', 'input_paths': [x['input_path'] for x in ledger],
                         'excluded': 'wealth, disposable income, spending, savings, market values and unrealized gains'})
    result.trace.append({'operation': 'caller_supplied_adjustment_aggregate_once',
        'input_path': '/tax_inputs/above_the_line_adjustments', 'amount': adjustments,
        'schema_source': 'Persona/PARAMETERS.md, Table 10: Above-the-line adjustments',
        'not_added_again': 'traditional IRA, HSA and student-loan deduction amounts are not inferred from contribution/expense fields.'})
    return result


def calculate(ctx: Context) -> Component:
    p, result = ctx.persona, Component(status='unsupported')
    values: dict[str, Any] = {'federal_total': None, 'regular_income_tax': None, 'agi': None,
        'taxable_income': None, 'niit': None, 'amt': None, 'credits': None,
        'qbi_deduction': None, 'payroll_self_employment_tax': None,
        'effective_rate': None, 'marginal_rate': None,
        'magi': {'niit': None, 'aca': None, 'senior_deduction': None, 'irmaa_current_year': None}}
    result.values = values
    fs = FILING.get(p.get('household', {}).get('filing_status'))
    if fs is None:
        result.issues.append(Issue('filing_status_missing', '/household/filing_status', 'Cannot select a federal schedule.'))
        return result
    try:
        schedule = ordinary_schedule(ctx.policy, fs, result)
        values['ordinary_rate_schedule'] = [{'upper_usd': up, 'rate_fraction': rate} for up, rate in schedule]
        std = parameter(ctx.policy, result, ['standard_deduction', 'standard_deduction_single',
             'standard_deduction_head_of_household', 'standard_deduction_married_filing_jointly',
             'standard_deduction_married_filing_separately'], fs, 'usd')
        values['base_standard_deduction_parameter'] = std
        represented = ctx.income.values.get('represented_income_agi')
        if represented is None:
            result.issues.append(Issue('income_unresolved', '/income/represented_income_agi',
                'Known income ledger has unresolved inputs, character, overlap or deductibility.',
                'needs_input' if any(i.status == 'needs_input' for i in ctx.income.issues) else 'unsupported'))
        else:
            deduction = std
            eligible = True
            household = p.get('household', {})
            method = _get(p, '/tax_inputs/deduction_method', result)
            if method == 'itemized':
                # PARAMETERS explicitly directs using the existing itemized total
                # when detailed debt facts are absent. It is a caller deduction
                # aggregate, not a permission to sum deductible-looking expenses.
                total = _get(p, '/tax_inputs/itemized_amount', result, nullable=True)
                if total is None:
                    eligible = False
                    result.issues.append(Issue('itemized_eligibility_missing', '/tax_inputs/itemized_amount',
                        'A known itemized deduction total is needed; raw expense components lack complete eligibility/limit facts.', 'unsupported'))
                else:
                    deduction = D(str(total))
                    result.trace.append({'operation': 'accept_caller_itemized_deduction_total_once',
                        'input_path': '/tax_inputs/itemized_amount', 'amount': deduction,
                        'source': 'Persona/PARAMETERS.md Table 7 and omitted-input decision: use the existing itemized total',
                        'raw_components_not_added': True})
                    result.assumptions.append({'code': 'caller_itemized_deduction_total',
                        'input_path': '/tax_inputs/itemized_amount',
                        'scope': 'Caller-supplied itemized deduction aggregate; eligibility/limits are not recomputed from raw expense fields. Conditional represented-income arithmetic only.'})
            elif method != 'standard':
                eligible = False
                result.issues.append(Issue('itemized_eligibility_missing', '/tax_inputs/itemized_components',
                    'Deduction method is unknown; no default method consumed.', 'unsupported'))
            if fs == 'mfs' and method == 'standard':
                spouse_itemizes = _get(p, '/household/mfs_facts/spouse_itemizes', result)
                if spouse_itemizes is not False:
                    eligible = False
                    result.issues.append(Issue('mfs_spouse_itemizes', '/household/mfs_facts/spouse_itemizes',
                        'Spouse itemization is true or unknown; standard-deduction eligibility is not established.', 'unsupported'))
            people = [('primary', household.get('primary')), ('spouse', household.get('spouse'))] if fs == 'mfj' else [('primary', household.get('primary'))]
            additional_conditions = 0
            senior_age = parameter(ctx.policy, result, ['senior_age_all'], 'all', 'years')
            for owner, person in people:
                if not person:
                    eligible = False
                    continue
                base = '/household/' + owner
                dependent = _get(p, base + '/can_be_claimed_as_dependent', result) if method == 'standard' else False
                if method == 'standard' and dependent is not False:
                    eligible = False
                    result.issues.append(Issue('dependent_deduction_unsupported', base + '/can_be_claimed_as_dependent',
                        'Dependent standard deduction eligibility and earned-income definition require separate implementation.', 'unsupported'))
                born = _get(p, base + '/date_of_birth', result)
                blind = _get(p, base + '/is_blind', result) if method == 'standard' else False
                if born is None or blind is None:
                    eligible = False
                    continue
                age = _age(born, p['valuation_date'])
                # Age is explicitly at valuation date per supplied persona convention.
                # No year-end/Jan-1 legal age attribution is silently added.
                if age >= senior_age:
                    if method == 'standard':
                        additional_conditions += 1
                    if fs != 'mfs':
                        eligible = False
                        result.issues.append(Issue('senior_annual_age_and_magi', base + '/date_of_birth',
                            'Senior amount/phaseout parameters exist, but valuation-date age and generic current MAGI estimate do not establish complete annual senior deduction eligibility/MAGI.', 'unsupported'))
                    else:
                        _trace(ctx.policy, result, [r for r in ctx.policy.rows if r['fact_id'] == 'L-B0666-V00001'], 'mfs_senior_deduction_unavailable')
                additional_conditions += int(bool(blind)) if method == 'standard' else 0
            if additional_conditions:
                add = parameter(ctx.policy, result, ['additional_standard_deduction_aged_or_blind',
                    'additional_standard_deduction_single', 'additional_standard_deduction_married_filing_jointly',
                    'additional_standard_deduction_married_filing_separately', 'additional_standard_deduction_head_of_household'], fs, 'usd')
                deduction += D(additional_conditions) * add
            if eligible:
                preferential = ctx.income.values.get('preferential_income')
                if preferential is None:
                    raise PolicyGap('Unresolved represented preferential-income subtotal')
                taxable = max(ZERO, D(str(represented)) - deduction)
                pref_taxable = min(taxable, D(str(preferential)))
                ordinary = taxable - pref_taxable
                ordinary_amount = bracket_tax(ordinary, schedule)
                regular = ordinary_amount
                stack = None
                if pref_taxable > ZERO:
                    low = parameter(ctx.policy, result, ['ltcg_zero_rate_max_taxable_income',
                        'preferential_income_bracket_0_upper_single', 'preferential_income_bracket_0_upper_head_of_household',
                        'preferential_income_bracket_0_upper_married_filing_jointly', 'preferential_income_bracket_0_upper_married_filing_separatel'], fs, 'usd')
                    high = parameter(ctx.policy, result, ['ltcg_fifteen_rate_max_taxable_income',
                        'preferential_income_bracket_0_15_upper_single', 'preferential_income_bracket_0_15_upper_head_of_household',
                        'preferential_income_bracket_0_15_upper_married_filing_jointl', 'preferential_income_bracket_0_15_upper_married_filing_separa'], fs, 'usd')
                    rates = [parameter(ctx.policy, result, [name], 'not_applicable', 'fraction') for name in
                             ('qdcg_worksheet_line9_rate', 'qdcg_worksheet_line18_rate', 'qdcg_worksheet_line21_rate')]
                    stack = preferential_tax(ordinary, pref_taxable, low, high, *rates)
                    regular = min(ordinary_amount + stack['tax'], bracket_tax(taxable, schedule))
                    _trace(ctx.policy, result, [r for r in ctx.policy.rows if r['fact_id'].startswith('L-B0438-')
                           and r['param'].startswith('qdcg_worksheet_line') and r['unit_std'] == 'text'], 'qdcg_worksheet')
                values.update({'deduction_on_represented_income': deduction,
                    'deduction_method': method,
                    'taxable_represented_income': taxable,
                    'ordinary_taxable_represented_income': ordinary,
                    'preferential_taxable_represented_income': pref_taxable,
                    'ordinary_rate_schedule_tax_on_represented_income': ordinary_amount,
                    'regular_rate_schedule_tax_on_represented_income': regular,
                    'preferential_stacking': stack,
                    'represented_scope': 'Conditional arithmetic for represented streams only; excludes unresolved annual events, AMT, credits, NIIT and other taxes.'})
                if method == 'standard':
                    values['standard_deduction_on_represented_income'] = deduction
                else:
                    values['caller_itemized_deduction_on_represented_income'] = deduction
                threshold = parameter(ctx.policy, result, ['tax_table_vs_computation_threshold'], 'not_applicable', 'usd')
                if taxable < threshold or ordinary < threshold:
                    result.issues.append(Issue('tax_table_not_implemented', '/federal/regular_rate_schedule_tax_on_represented_income',
                        'Supplied QDCG rules require Tax Table below its threshold; displayed marginal-schedule tax is a diagnostic, not tax-return liability.', 'unsupported', 'L-B0438-V00033'))
                marginal = next(rate for up, rate in schedule if up is None or ordinary < up)
                values['ordinary_schedule_right_derivative'] = marginal
                values['ordinary_schedule_right_derivative_definition'] = 'Derivative of the ordinary marginal rate schedule alone per additional dollar of ordinary taxable represented income. Excludes preferential-stack displacement, changing deductions, credits and all other taxes; not an all-in marginal rate.'
    except (PolicyGap, ValueError, KeyError) as exc:
        result.issues.append(Issue('federal_policy_gap', '/TAX_DATA_STANDARD', str(exc), 'unsupported'))
    # Mathematically resolved subcomponents over represented receipts need not
    # be hidden by unrelated annual event gaps. They are separately scoped.
    if ctx.income.values.get('represented_income_gross') is not None:
        ledger = ctx.income.values.get('ledger', [])
        investment: Decimal | None = ZERO
        for item in ledger:
            if item['character'] in ('interest', 'ordinary_dividends', 'qualified_dividends'):
                investment += D(str(item['amount']))
            elif item['character'] == 'annuity':
                qualified = item.get('qualified_plan')
                if qualified is True:
                    continue
                if qualified is False:
                    investment += D(str(item['amount']))
                elif item['amount'] != ZERO:
                    investment = None
                    result.issues.append(Issue('annuity_niit_qualification_unknown',
                        item.get('qualified_plan_input_path', item['input_path']),
                        'Qualified-plan distributions are excluded from NII; a positive annuity stream with unknown qualified status cannot be included or excluded.',
                        'needs_input', 'L-B0434-V00001;L-B0434-V00004;L-B0434-V00013'))
                    break
        values['represented_investment_income_before_allocable_deductions'] = investment
        _trace(ctx.policy, result, [r for r in ctx.policy.rows if r['fact_id'] in
                ('L-B0013-V00009', 'L-B0013-V00013', 'L-B0013-V00040',
                 'L-B0434-V00001', 'L-B0434-V00004', 'L-B0434-V00013')],
               'classify_represented_nii_receipts_and_exclusions')
        values['niit_on_represented_receipts'] = ZERO if investment == ZERO else None
        values['niit_on_represented_receipts_scope'] = (
            'Zero is resolved only when all represented NII-class receipts are explicitly zero. '
            'Positive receipts require the missing NIIT-specific MAGI definition/basis and allocable deductions. '
            'Full annual NIIT remains unknown because annual event coverage is incomplete.')
        earned = [item for item in ledger if item['character'] in ('earned_income', 'part_time')]
        if earned and all(item['amount'] == ZERO for item in earned):
            values['additional_medicare_on_represented_earned_receipts'] = ZERO
            values['additional_medicare_on_represented_earned_receipts_scope'] = 'Only explicitly zero represented earned receipts; no full annual wage/SE completeness claim.'
    result.issues.extend([
        Issue('annual_realizations_incomplete', '/CI_PI', 'Complete annual sale/payment/realization coverage is absent despite any explicitly reported account distributions; full annual federal income/AGI/tax cannot be certified.', 'unsupported',
              ctx.validation.values.get('contract_source', 'CI_PI/ci/schema/ci.schema.json')),
        Issue('amt_input_contract_gap', '/tax_inputs', 'No AMT preference/adjustment detail, private-activity-bond interest, ISO exercise facts, or AMT credit carryforward fields; AMT not assumed zero.', 'unsupported'),
        Issue('credits_unsupported', '/tax_inputs', 'Credit eligibility/recapture and credit amounts are not fully represented or implemented; credits not assumed zero.', 'unsupported'),
        Issue('niit_magi_and_allocation_gap', '/tax_inputs/magi_current_year_estimate', 'This generic MAGI estimate is collected for ACA (Persona PARAMETERS Table 6); NIIT-specific MAGI definition/addbacks and allocable NII deductions are not fully represented in executable supplied records. Positive annual NIIT is not guessed.', 'unsupported'),
        Issue('qbi_payroll_unsupported', '/household', 'QBI/net business profit and payroll/SE taxable wage bases are not fully represented; no tax is inferred from gross income.', 'unsupported')])
    return result
