"""Health programs remain separate from income tax; monthly tiers are not annual costs."""
from __future__ import annotations
from decimal import Decimal
import re
from typing import Any
from .core import Component, Context, D, Issue
from .jurisdictions import STATUS

LOOKBACK = ('L-B0136-V00158', 'L-B0135-V00147', 'L-B0137-V00210', 'L-B0137-V00352')
MAGI = ('L-B0136-V00159', 'L-B0137-V00351')
LIFE_EVENTS = ('L-B0136-V00160', 'L-B0136-V00161', 'L-B0136-V00162')

def irmaa_monthly_tier(policy: Any, magi: Decimal, filing_status: str,
                       coverage: str = 'full') -> Component:
    """Internal conditional lookup, not a new external input contract.

    filing_status denotes the relevant tax-return table category. 'mfs' denotes
    the table expressly conditional on living with spouse during that tax year.
    Caller is responsible for establishing that condition; annual API cannot.
    All endpoint inclusivity comes from supplied condition strings.
    """
    if not magi.is_finite() or magi < 0:
        raise ValueError('MAGI must be finite and nonnegative')
    if filing_status not in ('single', 'mfj', 'mfs') or coverage not in ('full', 'immunosuppressive_only'):
        return Component(issues=[Issue('irmaa_table_category_unsupported', '/policy/irmaa',
            'Supplied 2026 tables use individual, joint, or married-separate-lived-together categories.', 'unsupported')])
    marker = 'Part B full coverage' if coverage == 'full' else 'Part B immunosuppressive drug coverage only'
    all_rows = [r for r in policy.find(source='loop', filing_status=filing_status, tax_year='2026')
                if r['fact_id'].startswith('L-B0757-')]
    b_rows = [r for r in all_rows if r['condition'].startswith(marker)]
    d_rows = [r for r in all_rows if r['condition'].startswith('Part D income-related monthly adjustment')]

    def lookup(rows: list[dict[str, str]], prefix: str) -> tuple[dict[str, Decimal], list[dict[str, str]]]:
        groups: dict[int, list[dict[str, str]]] = {}
        for row in rows:
            if row['unit_std'] != 'usd' or row.get('unit_flag') or not row.get('value_std'):
                raise ValueError('Unsupported or flagged IRMAA units/value')
            if not D(row['value_std']).is_finite():
                raise ValueError('Nonfinite IRMAA value')
            match = re.search(r'MAGI band row (\d+)', row['condition'])
            if match:
                groups.setdefault(int(match[1]), []).append(row)
        hits = []
        for group in groups.values():
            matches = True
            for row in group:
                value = D(row['value_std'])
                if row['param'].endswith('magi_lower_bound'):
                    matches &= magi >= value if '; inclusive ' in row['condition'] else magi > value
                if row['param'].endswith('magi_upper_bound'):
                    matches &= magi <= value if '; inclusive ' in row['condition'] else magi < value
            if matches:
                hits.append(group)
        if len(hits) != 1:
            raise ValueError('IRMAA table is missing or has overlapping bounds')
        selected = hits[0]
        values = {}
        for row in selected:
            if row['param'] in (prefix+'_income_related_adjustment', prefix+'_total_monthly_premium'):
                if row['param'] in values:
                    raise ValueError('Duplicate IRMAA amount')
                values[row['param']] = D(row['value_std'])
        if prefix+'_income_related_adjustment' not in values:
            raise ValueError('Missing IRMAA monthly adjustment')
        return values, selected

    try:
        b_values, b_sources = lookup(b_rows, 'irmaa_partb')
        d_values, d_sources = lookup(d_rows, 'irmaa_partd')
    except (ValueError, ArithmeticError) as exc:
        return Component(issues=[Issue('irmaa_table_invalid', '/policy/irmaa', str(exc), 'unsupported')])
    return Component(status='complete', values={**b_values, **d_values, 'units': 'USD per enrolled person per month',
        'magi_used': magi, 'table_category': filing_status, 'coverage_condition': coverage,
        'scope': 'Conditional table lookup only; not an enrollment determination, annual premium or annual IRMAA liability.'},
        trace=[policy.reference(r) for r in b_sources+d_sources], assumptions=[{
            'code': 'manual_self_review_evidence', 'message': 'B0757 facts are manually extracted and self-reviewed, per supplied guide; verification labels retained.'}])

def calculate(ctx: Context) -> Component:
    out = Component(values={'aca': {'status': 'needs_input', 'annual_credit': None, 'reconciliation': None, 'magi': None},
                            'medicare': {'status': 'needs_input', 'annual_irmaa': None, 'annual_premiums': None,
                                         'monthly_conditional_tables': None, 'magi_input': None}})
    household = ctx.persona.get('household', {})
    people = [household.get(k) for k in ('primary', 'spouse') if household.get(k)]
    if not people:
        out.status = 'needs_input'
        out.issues.append(Issue('health_person_missing', '/household/primary', 'Person health coverage facts are required.'))
        return out
    unknown = set(ctx.persona.get('unknown_fields', []))
    for owner in ('primary', 'spouse'):
        person = household.get(owner)
        if not person:
            continue
        for field in ('coverage_before_medicare', 'enrolled_in_medicare'):
            path = f'/household/{owner}/health/{field}'
            if path in unknown or field not in person.get('health', {}):
                out.issues.append(Issue('health_coverage_unknown', path, 'Supply the documented coverage indicator; unknown is not false.'))
    if out.issues:
        out.status = 'needs_input'
        return out
    marketplace = any(p['health']['coverage_before_medicare']=='aca_marketplace' for p in people)
    enrolled = any(p['health']['enrolled_in_medicare'] for p in people)
    if marketplace:
        out.issues.append(Issue('aca_reconciliation_contract_gap', '/household/primary/health/coverage_before_medicare',
            'Marketplace status is supplied, but monthly enrollment premiums, benchmark SLCSP, advance PTC, covered family members/months and dependent MAGI required to file are absent from the schema. Spending/health-cost budgets do not supply these facts.',
            'unsupported', 'Persona/PERSONA_SCHEMA.md health; TAX_DATA_STANDARD L-B0137-V00301, L-B0135-V00800'))
        out.values['aca']['status'] = 'unsupported'
        for fid in ('L-B0137-V00301','L-B0433-V00030','L-B0135-V00800'):
            out.trace.extend(ctx.policy.reference(r) for r in ctx.policy.find(fact_id=fid))
    else:
        out.values['aca']['status'] = 'not_applicable_to_supplied_coverage'
    if enrolled:
        for fid in LOOKBACK+MAGI+LIFE_EVENTS:
            out.trace.extend(ctx.policy.reference(r) for r in ctx.policy.find(fact_id=fid))
        tax = ctx.persona.get('tax_inputs', {})
        path = '/tax_inputs/magi_two_years_ago'
        prior = tax.get('magi_two_years_ago')
        if prior is None or path in unknown:
            out.issues.append(Issue('irmaa_prior_magi_missing', path,
                'IRMAA uses applicable prior-return MAGI. Supply two-years-prior MAGI; current-year or prior-year estimates are not substituted. Three-year fallback is described in data but has no schema field.'))
        else:
            prior = D(str(prior))
            out.values['medicare']['magi_input'] = {'amount': prior, 'path': path,
                'relative_year': -2, 'definition_required': 'Applicable prior tax return IRMAA MAGI; not current-year MAGI.'}
            filing = STATUS.get(household.get('filing_status'))
            if filing in ('single','mfj','mfs'):
                out.values['medicare']['monthly_conditional_tables'] = {
                    coverage: irmaa_monthly_tier(ctx.policy, prior, filing, coverage)
                    for coverage in ('full','immunosuppressive_only')}
                out.assumptions.append({'code': 'conditional_current_status_table_only',
                    'message': 'Tables are shown conditionally for current filing status. Prior-return filing status and, for MFS, prior-year cohabitation are absent; no liability is assigned from these lookups.'})
        out.issues.append(Issue('medicare_annual_enrollment_contract_gap', '/household/primary/health/enrolled_in_medicare',
            'A general Medicare enrollment boolean does not identify Part B full versus immunosuppressive-only coverage, Part D enrollment, enrollment months, prior-return filing status/cohabitation, plan base premium or approved SSA life-event determination. Annual premiums and IRMAA remain unavailable.',
            'unsupported', 'Persona/PERSONA_SCHEMA.md health; TAX_DATA_STANDARD B0757 tables and L-B0136-V00158'))
        out.values['medicare']['status'] = 'needs_input' if prior is None or path in unknown else 'unsupported'
    else:
        out.values['medicare']['status'] = 'not_applicable_to_supplied_coverage'
    out.status = ('needs_input' if any(i.status=='needs_input' for i in out.issues)
                  else 'unsupported' if out.issues else 'complete')
    return out
