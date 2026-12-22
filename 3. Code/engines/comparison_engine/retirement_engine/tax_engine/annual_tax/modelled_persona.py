"""Caller-side MODELLED inputs for a persona (added 18 Nov 2026, D-023). The first stage of an "annual events generator".

WHY. The annual calculators refuse to guess. For most of our 100 clients the persona alone cannot establish the year's income, for reasons that are about what a persona FIELD MEANS, not about missing arithmetic:
  contribution_deductibility_unresolved   is `earned_income.annual_gross` before or after the employee's pre-tax 401(k) deferral?
  social_security_actual_receipts_missing the persona holds a benefit AT the claim age, not what was received this year
(The other blockers, e.g. rental income that is gross rather than net, self-employment gross rather than profit, need facts a persona does not hold: they are NOT modelled here and stay refusals.)

WHAT THIS MODULE IS. A pure function of the persona, used by the CALLER before the converter. It returns a COPY of the persona with a stated reading applied, the extra attestations the bridge accepts, and a list of every change
(`applied`) and every case it left alone (`skipped`, with the reason). It is NOT inside the engine: the engine's honesty gates (`persona_ci_bridge`, `persona_facts`) are unchanged, so a result that used a modelled reading
can always be told from one that did not: the caller holds the `applied` list and passes it along. Nothing here is a data figure; the one law figure it needs (the elective-deferral limit) is READ from the final data (row E013430,
RET-01, 2026, tier 1) and the module refuses to model anything if that row is not there.

THE READINGS (each one an assumption, each one switchable, each one labelled in `applied`):
  pretax_deferrals_excluded      `annual_gross` is gross pay BEFORE the employee's pre-tax deferral. The deferral (traditional 401(k)/403(b)/457(b) and SIMPLE IRA) is left out of the box 1 wage that is taxed, so
                                 the taxed wage is annual_gross - deferral, and the deferral is set to 0 in the copy so the engine does not count it twice. Not applied to a self-employed person (a SEP or solo 401(k) is a business
                                 deduction against a profit the persona does not hold), to an unknown amount, or when the deferral is above the statutory limit or above the pay.
  social_security_full_year      a person at or above the claim age received a FULL YEAR of the persona's benefit estimate (no start month, no COLA). Stated to the bridge as the `social_security` attestation. Not applied
                                 when any benefit is unknown, or when above-the-line adjustments are not zero (the attestation says they all count in the Social Security worksheet, which is only certain for none).
"""
from __future__ import annotations

import copy
import csv
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

MODELLED_VERSION = 'modelled-persona-v1'
ROOT = Path(__file__).resolve().parents[1]
CURRENT_VALUES = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
DEFAULT_CHOICES = {'pretax_deferrals_excluded': True, 'social_security_full_year': True, 'reported_distributions': True, 'holdings_income': True, 'child_tax_credit': True, 'student_loan_interest': True}
LABEL_DEFERRAL = 'modelled:annual_gross_is_before_pre_tax_deferrals'
LABEL_SOCIAL_SECURITY = 'modelled:social_security_full_year_at_the_claim_age_estimate'
LABEL_STUDENT_LOAN = 'modelled:student_loan_interest_deduction_by_estimated_income'
LABEL_CTC = 'modelled:child_tax_credit_and_credit_for_other_dependents_by_age_and_estimated_income'
LABEL_HOLDINGS = 'modelled:holdings_income_is_last_complete_year_payments_per_share_times_units'
LABEL_DISTRIBUTIONS = 'modelled:reported_retirement_distributions_taxed_pro_rata_at_the_snapshot_balance_and_the_required_minimum_taken'
# the final-data rows the limits come from (checked by name, year, value: if the file changes, the module refuses instead of using a wrong figure)
LIMIT_ROWS = {'traditional_401k': ('E013430', 'elective_deferral_limit_401k_403b_457b_tsp', '2026'),
              'simple_ira': ('E013568', 'simple_401k_elective_deferral_limit', '2026')}
_CACHE: dict[str, Any] = {}
CTC_ROWS = {'ctc_max_credit': ('E011608', 'ctc_max_credit', '2026'), 'odc_amount': ('E011597', 'credit_other_dependents_amount', '2025'), 'phaseout_rate': ('E011615', 'ctc_phaseout_rate', '2018'),
            'threshold_single': ('E011592', 'child_tax_credit_phaseout_threshold', '2026'), 'threshold_hoh': ('E011588', 'child_tax_credit_phaseout_threshold', '2026'),
            'threshold_mfs': ('E011590', 'child_tax_credit_phaseout_threshold', '2026'), 'threshold_qss': ('E011591', 'child_tax_credit_phaseout_threshold', '2026'),
            'threshold_mfj': ('E011589', 'child_tax_credit_phaseout_threshold', '2026')}
FILING_KEY = {'single': 'single', 'married_joint': 'mfj', 'married_separate': 'mfs', 'head_of_household': 'hoh', 'qualifying_surviving_spouse': 'qss'}
CHILD_RELATIONSHIPS = ('child', 'stepchild', 'foster_child', 'sibling', 'grandchild', 'niece_nephew')


def _ctc_rows() -> dict[str, dict[str, Any]]:
    """The credit figures (final data rows, checked by id, parameter and year); empty when any is missing or changed."""
    if 'ctc' in _CACHE:
        return _CACHE['ctc']
    found: dict[str, dict[str, Any]] = {}
    if CURRENT_VALUES.exists():
        wanted = {row_id: (key, param, year) for key, (row_id, param, year) in CTC_ROWS.items()}
        with open(CURRENT_VALUES, encoding='utf-8', newline='') as handle:
            for row in csv.DictReader(handle):
                hit = wanted.get(row['row_id'])
                if hit and row['param'] == hit[1] and row['tax_year'] == hit[2] and row['recommended'] == '1' and row['evidence_only'] != '1':
                    found[hit[0]] = {'value': Decimal(row['value']), 'row_id': row['row_id'], 'tier': row['tier'], 'tax_year': row['tax_year']}
    _CACHE['ctc'] = found if len(found) == len(CTC_ROWS) else {}
    return _CACHE['ctc']


def _estimated_income(persona: dict[str, Any]) -> Decimal | None:
    """Wages as given plus the active income streams: an ESTIMATE for phase-outs (None when a wage is unknown)."""
    household = persona.get('household') or {}
    unknown = set(persona.get('unknown_fields') or [])
    income = Decimal(0)
    for who in ('primary', 'spouse'):
        person = household.get(who)
        if isinstance(person, dict):
            gross = _num((person.get('earned_income') or {}).get('annual_gross'))
            if gross is None or '/household/%s/earned_income/annual_gross' % who in unknown:
                return None
            income += gross
    for stream in (persona.get('retirement') or {}).get('other_income') or []:
        amount = _num(stream.get('annual_amount'))
        if amount is not None:
            income += amount
    return income


def child_tax_credit(persona: dict[str, Any]) -> dict[str, Any]:
    """The child tax credit (2,200 per qualifying child under 17, 2026 tier 1) and the credit for other dependents (500 per other claimed dependent, 2025 tier 3), reduced by 5% of the income over the
    threshold rounded up to the next 1,000 (the rate row is tax year 2018, tier 3; the statute's $50 per $1,000). -> {'amount', 'children', 'others', 'income_estimate', 'detail'} or {'skipped': why}.
    Income is an ESTIMATE from the persona (wages as given plus the income streams), not a return figure: the credit is not stated when the estimate is within 5% of the threshold."""
    rows = _ctc_rows()
    if not rows:
        return {'skipped': 'the credit rows are not in the final data as expected'}
    household = persona.get('household') or {}
    children = others = 0
    for d in (x for x in household.get('dependents') or [] if isinstance(x, dict)):
        if d.get('age') is None or d.get('us_citizen_or_resident') is not True or d.get('claimed_as_tax_dependent') is False:
            continue
        if d['age'] < 17 and d.get('relationship') in CHILD_RELATIONSHIPS:
            children += 1
        elif d.get('relationship') is not None:
            others += 1
    if not children and not others:
        return {'amount': Decimal(0), 'children': 0, 'others': 0, 'income_estimate': None, 'detail': 'no qualifying dependent'}
    filing = FILING_KEY.get(household.get('filing_status'))
    if filing is None:
        return {'skipped': 'filing status unknown'}
    unknown = set(persona.get('unknown_fields') or [])
    income = Decimal(0)
    for who in ('primary', 'spouse'):
        person = household.get(who)
        if isinstance(person, dict):
            gross = _num((person.get('earned_income') or {}).get('annual_gross'))
            if gross is None or '/household/%s/earned_income/annual_gross' % who in unknown:
                return {'skipped': 'annual gross pay is unknown: the income for the phase-out cannot be estimated'}
            income += gross
    for stream in (persona.get('retirement') or {}).get('other_income') or []:
        amount = _num(stream.get('annual_amount'))
        if amount is not None:
            income += amount
    threshold = rows['threshold_' + filing]['value']
    gross_credit = children * rows['ctc_max_credit']['value'] + others * rows['odc_amount']['value']
    excess = max(Decimal(0), income - threshold)
    reduction = (excess / Decimal(1000)).to_integral_value(rounding=ROUND_CEILING) * Decimal(1000) * rows['phaseout_rate']['value']      # the excess is rounded UP to the next 1,000 (Decimal // truncates toward zero, so not used)
    if abs(income - threshold) < Decimal('0.05') * threshold:
        return {'skipped': 'the income estimate is within 5% of the phase-out threshold: the credit depends on the exact income'}
    amount = max(Decimal(0), gross_credit - reduction)
    return {'amount': amount, 'children': children, 'others': others, 'income_estimate': str(income),
            'detail': {'credit_before_phaseout': str(gross_credit), 'threshold': str(threshold), 'reduction': str(reduction), 'rows': {k: v['row_id'] for k, v in rows.items()}}}


def _limits() -> dict[str, dict[str, Any]]:
    """{'traditional_401k': {'value': Decimal, 'row_id':..},...} read from the final data; an empty dict when a row is missing or changed."""
    if 'limits' in _CACHE:
        return _CACHE['limits']
    found: dict[str, dict[str, Any]] = {}
    if CURRENT_VALUES.exists():
        wanted = {row_id: (key, param, year) for key, (row_id, param, year) in LIMIT_ROWS.items()}
        with open(CURRENT_VALUES, encoding='utf-8', newline='') as handle:
            for row in csv.DictReader(handle):
                hit = wanted.get(row['row_id'])
                if hit and row['param'] == hit[1] and row['tax_year'] == hit[2] and row['recommended'] == '1' and row['evidence_only'] != '1':
                    found[hit[0]] = {'value': Decimal(row['value']), 'row_id': row['row_id'], 'tier': row['tier'], 'tax_year': row['tax_year']}
    _CACHE['limits'] = found if len(found) == len(LIMIT_ROWS) else {}
    return _CACHE['limits']


def _age_at(birth: str, valuation: str) -> int:
    from datetime import date
    b, v = date.fromisoformat(birth), date.fromisoformat(valuation)
    return v.year - b.year - ((v.month, v.day) < (b.month, b.day))


def _num(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    return Decimal(str(value))


def model_persona(persona: dict[str, Any], *, choices: dict[str, bool] | None = None, ci: dict[str, Any] | None = None) -> dict[str, Any]:
    """-> {'version', 'persona' (a copy), 'attestations_extra', 'applied', 'skipped'}. The input is never changed. `ci` (optional) lets the reading about reported retirement distributions apply: it is stated only for a CI that has retirement accounts."""
    if not isinstance(persona, dict):
        raise ValueError('persona must be an object')
    use = dict(DEFAULT_CHOICES)
    if choices:
        unknown = set(choices) - set(DEFAULT_CHOICES)
        if unknown:
            raise ValueError('unknown choice(s): ' + ', '.join(sorted(unknown)))
        use.update(choices)
    out = copy.deepcopy(persona)
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    extra: dict[str, Any] = {}
    household = out.get('household') or {}
    unknown_fields = set(out.get('unknown_fields') or [])
    people = [(who, household.get(who)) for who in ('primary', 'spouse') if isinstance(household.get(who), dict)]

    # ---------------------------------------------------------------- pre-tax deferrals
    if use['pretax_deferrals_excluded']:
        limits = _limits()
        for who, person in people:
            base = '/household/%s' % who
            earned = person.get('earned_income') or {}
            contributions = person.get('contributions') or {}
            gross = _num(earned.get('annual_gross'))
            parts = {key: _num(contributions.get(key)) for key in ('traditional_401k', 'simple_ira')}
            if not any(v is not None and v > 0 for v in parts.values()):
                continue
            path = base + '/contributions'

            def skip(code: str, why: str) -> None:
                skipped.append({'code': code, 'who': who, 'path': path, 'why': why})
            if not limits:
                skip('limit_not_in_data', 'the elective-deferral limit rows (%s) are not in the final data as expected' % ', '.join(r[0] for r in LIMIT_ROWS.values()))
            elif earned.get('self_employed'):
                skip('self_employed', 'a self-employed person has a profit, not box 1 wages; a SEP or solo 401(k) is a business deduction')
            elif gross is None or base + '/earned_income/annual_gross' in unknown_fields:
                skip('gross_unknown', 'annual gross pay is unknown')
            elif any(base + '/contributions/' + k in unknown_fields or (contributions.get(k) is not None and parts[k] is None) for k in parts):
                skip('deferral_unknown', 'a deferral amount is unknown')
            else:
                over = [k for k, v in parts.items() if v is not None and v > limits[k]['value']]
                total = sum((v for v in parts.values() if v is not None), Decimal(0))
                if over:
                    skip('above_limit', '%s above the %s limit (%s, row %s): the excess is taxable and the split is not known' % (
                        ', '.join(over), '2026', ', '.join(str(limits[k]['value']) for k in over), ', '.join(limits[k]['row_id'] for k in over)))
                elif total > gross:
                    skip('deferral_above_pay', 'the deferral is more than the gross pay')
                else:
                    new_gross = gross - total
                    earned['annual_gross'] = int(new_gross) if new_gross == new_gross.to_integral_value() else float(new_gross)
                    for key in parts:
                        if parts[key] is not None:
                            contributions[key] = 0
                    applied.append({'code': 'pretax_deferrals_excluded', 'who': who, 'path': base + '/earned_income/annual_gross', 'label': LABEL_DEFERRAL,
                                    'from': str(gross), 'to': str(new_gross), 'deferral': str(total), 'limits': {k: {'value': str(limits[k]['value']), 'row_id': limits[k]['row_id'], 'tier': limits[k]['tier']} for k in parts},
                                    'meaning': 'the taxed wage is annual_gross less the pre-tax deferral; the deferral is set to 0 in the copy so it is not subtracted twice'})

    # ---------------------------------------------------------------- Social Security receipts
    if use['social_security_full_year']:
        valuation = out.get('valuation_date')
        total = Decimal(0)
        receiving = False
        blocked_why = None
        for who, person in people:
            ss = person.get('social_security') or {}
            benefit = _num(ss.get('annual_benefit_at_claim_age'))
            claim = _num(ss.get('claim_age'))
            bpath = '/household/%s/social_security/annual_benefit_at_claim_age' % who
            if benefit is None or bpath in unknown_fields:
                blocked_why = blocked_why or 'the benefit of the %s is unknown' % who
                continue
            if benefit <= 0:
                continue
            if claim is None or not person.get('date_of_birth') or not valuation:
                blocked_why = blocked_why or 'the claim age or birth date of the %s is missing' % who
                continue
            if _age_at(str(person['date_of_birth']), str(valuation)) >= claim:
                receiving = True
                total += benefit
        adjustments = _num((out.get('tax_inputs') or {}).get('above_the_line_adjustments'))
        if receiving or blocked_why:
            if blocked_why:
                skipped.append({'code': 'social_security_unknown', 'path': '/household/*/social_security', 'why': blocked_why})
            elif adjustments is None or adjustments != 0 or '/tax_inputs/above_the_line_adjustments' in unknown_fields:
                skipped.append({'code': 'adjustments_not_zero', 'path': '/tax_inputs/above_the_line_adjustments',
                                'why': 'above-the-line adjustments are not zero or unknown: whether they all reduce the Social Security worksheet is not known'})
            else:
                extra['social_security'] = {'benefits_received': str(total), 'adjustments_all_deductible_in_worksheet': True, 'source_id': MODELLED_VERSION + ':social_security_full_year'}
                applied.append({'code': 'social_security_full_year', 'path': '/household/*/social_security', 'label': LABEL_SOCIAL_SECURITY, 'from': 'benefit at the claim age (an estimate)', 'to': str(total),
                                'meaning': 'every person at or above the claim age received a full year of the persona benefit estimate; stated to the bridge as the social_security attestation'})
    # ---------------------------------------------------------------- reported retirement distributions (D-024)
    if use['reported_distributions'] and isinstance(ci, dict) and any((a.get('account_facts') or {}).get('retirement') for a in ci.get('accounts') or []):
        extra['reported_distributions'] = {'year_end_balance': 'snapshot_balance', 'no_rollover_transfer_or_qcd': True, 'no_current_year_nondeductible_contribution': True,
                                           'required_minimum_distribution': 'at_least_required', 'source_id': MODELLED_VERSION + ':reported_distributions'}
        applied.append({'code': 'reported_distributions', 'path': '/portfolio/accounts/*/account_facts/retirement', 'label': LABEL_DISTRIBUTIONS, 'from': 'reported distributions left unresolved', 'to': 'derived by annual_tax/ira_distributions.py',
                        'meaning': 'the caller states: the CI balance is the Form 8606 year-end value; no reported amount is a rollover, transfer or QCD; no current-year nondeductible contribution; the owner takes at least the required minimum distribution by year end'})
    # ---------------------------------------------------------------- dividends and interest of the taxable holdings (D-025)
    persona_streams = [s for s in (out.get('retirement') or {}).get('other_income') or [] if isinstance(s, dict) and s.get('type') in ('interest', 'ordinary_dividends', 'qualified_dividends', 'tax_exempt_interest') and (_num(s.get('annual_amount')) or 0) > 0]
    if use['holdings_income'] and persona_streams and isinstance(ci, dict):
        skipped.append({'code': 'persona_has_investment_streams', 'path': '/retirement/other_income', 'why': 'the persona has its own interest or dividend streams: whether they are the same money as the holdings income is not known, so the holdings income is not derived (the caller can state it)'})
    elif use['holdings_income'] and isinstance(ci, dict) and any(a.get('tax_bucket') == 'taxable' and a.get('holdings') for a in ci.get('accounts') or []):
        extra['holdings_income'] = {'source': 'latest_complete_year_payments_x_units', 'tax_exempt_interest_not_separated': True, 'income_is_not_in_the_persona_streams': True, 'source_id': MODELLED_VERSION + ':holdings_income'}
        applied.append({'code': 'holdings_income', 'path': '/portfolio/accounts/*/holdings', 'label': LABEL_HOLDINGS, 'from': 'no income from the holdings', 'to': 'derived by annual_tax/holdings_income.py',
                        'meaning': 'the caller states: the per-share payments of the latest complete year (asset data) times the CI units are the dividends and interest of the year; the exempt interest of a municipal fund is not separated; the persona streams are not the same money'})
    # ---------------------------------------------------------------- student loan interest deduction (D-031)
    if use['student_loan_interest']:
        tin = out.get('tax_inputs') or {}
        paid, adj = _num(tin.get('student_loan_interest_paid')), _num(tin.get('above_the_line_adjustments'))
        if paid is not None and paid > 0:
            if adj is None or adj != 0 or '/tax_inputs/above_the_line_adjustments' in unknown_fields:
                skipped.append({'code': 'student_loan_interest_may_already_be_in_the_adjustments', 'path': '/tax_inputs/above_the_line_adjustments', 'why': 'the persona\'s above-the-line adjustments are not zero (or unknown): the aggregate is asked to include student-loan interest, so adding the deduction could count it twice'})
            else:
                from .adjustments import student_loan_interest_deduction
                est = _estimated_income(out)
                if est is None:
                    skipped.append({'code': 'student_loan_interest_income_unknown', 'path': '/household', 'why': 'annual gross pay is unknown: the income for the phase-out cannot be estimated'})
                else:
                    result_ = student_loan_interest_deduction(((out.get('household') or {}).get('filing_status')), est, paid)
                    if result_['amount'] > 0:
                        tin['above_the_line_adjustments'] = float(result_['amount'])
                        applied.append({'code': 'student_loan_interest', 'path': '/tax_inputs/above_the_line_adjustments', 'label': LABEL_STUDENT_LOAN, 'from': '0', 'to': str(result_['amount']), 'interest_paid': str(paid),
                                        'income_estimate': str(est), 'rows': result_['rows'], 'flags': result_['flags'],
                                        'meaning': 'the deduction (max 2,500, phased out by the estimated modified AGI) is set as the persona\'s above-the-line adjustment in the copy; the income is an ESTIMATE from the persona'})
    # ---------------------------------------------------------------- child tax credit and credit for other dependents
    if use['child_tax_credit']:
        credit = child_tax_credit(out)
        if credit.get('skipped'):
            skipped.append({'code': 'child_tax_credit_not_modelled', 'path': '/household/dependents', 'why': credit['skipped']})
        elif credit['amount'] > 0:
            extra['credits_add'] = format(credit['amount'].normalize(), 'f')
            applied.append({'code': 'child_tax_credit', 'path': '/household/dependents', 'label': LABEL_CTC, 'from': 'no credit stated', 'to': str(credit['amount']), 'children': credit['children'], 'other_dependents': credit['others'],
                            'income_estimate': credit['income_estimate'], 'detail': credit['detail'],
                            'meaning': 'added to credits.nonrefundable_eligible; the engine limits a nonrefundable credit to the tax; the refundable additional child tax credit (1,700 per child, row E011628) is NOT modelled, so a low-income client is understated; a Social Security number for each child is assumed'})
    return {'version': MODELLED_VERSION, 'persona': out, 'attestations_extra': extra, 'applied': applied, 'skipped': skipped}


def merge_attestations(attestations: dict[str, Any] | None, extra: dict[str, Any]) -> dict[str, Any]:
    """The caller's own statements win: a group the caller already stated is never overwritten (an error is raised instead, so two statements cannot silently disagree)."""
    merged = copy.deepcopy(attestations) if isinstance(attestations, dict) else {}
    extra = dict(extra)
    add = extra.pop('credits_add', None)
    if add is not None:                                           # a credit adds to what the caller stated; it never replaces the caller's own figure
        credits = merged.setdefault('credits', {'nonrefundable_eligible': '0', 'source_id': MODELLED_VERSION})
        credits['nonrefundable_eligible'] = str(Decimal(str(credits.get('nonrefundable_eligible') or '0')) + Decimal(add))
    for key, value in extra.items():
        if key in merged:
            raise ValueError('the caller already stated %r; the modelled reading is not applied over it (pass choices to switch it off)' % key)
        merged[key] = copy.deepcopy(value)
    return merged
