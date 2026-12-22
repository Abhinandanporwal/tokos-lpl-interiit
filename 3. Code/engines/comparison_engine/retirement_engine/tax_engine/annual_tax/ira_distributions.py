"""Taxable part of the retirement distributions the CI REPORTS, and the required minimum distribution (added 18 Nov 2026, D-024).

Until 18 Nov the engine refused to turn a reported distribution into income ("do not derive taxable distributions or pro-rata income": the current-year-end IRA balance, the rollover / transfer / QCD classification and the dates are not
in the CI). That left every client with a reported IRA distribution without a federal figure, or with a figure that silently left the distribution out. This module derives the figure ONLY when the caller states, in the attestation
`reported_distributions`, the three facts the CI cannot give; every use is disclosed and every figure comes with its inputs.

The attestation (all must be stated; a missing one leaves the distributions unresolved, as before):
  year_end_balance                      'snapshot_balance'  the CI balance is taken as the Form 8606 year-end value (line 6): it is net of the distributions already taken, and ignores a later one
  no_rollover_transfer_or_qcd           true                none of the reported amounts is a rollover, a trustee transfer or a qualified charitable distribution (those are not income)
  no_current_year_nondeductible_contribution true           the Form 8606 special computation does not apply
  required_minimum_distribution         'at_least_required' | 'not_modelled'   the owner takes at least the required amount by year end (what was already taken counts toward it)
  source_id                             text

What it does, per owner:
  * all traditional IRAs (traditional, rollover, SEP, SIMPLE) are ONE contract and the year's distributions ONE distribution (Form 8606; the engine's own `retirement.post_ira`): taxable = distributions x (1 - basis / (year-end value + distributions),
    rounded to 3 places, never below 0);
  * an employer plan account (traditional 401(k)/403(b)/457(b)) with no after-tax basis: the distribution is taxable in full; with a basis: left unresolved;
  * RMD: from the year the owner reaches the starting age (shared RMD-1 rule by date of birth; final-data row E013593 is the missing-DOB fallback), required = prior year-end balance / the Uniform Lifetime divisor of the age reached in the year (final data, 2026, tier 1, rows
    uniform_lifetime_divisor_age_N). The distributions used for the year are the larger of what the CI reports and what is required. The Joint and Last Survivor table (final data RET-02, 2026, tier 1, 14,632 rows)
    replaces it only when the caller states `spouse_sole_beneficiary` = true and the spouse is more than 10 years younger (dates of birth); otherwise the uniform table is used (it overstates the requirement for such a couple). An inherited IRA is left alone.
Not computed here (disclosed, non-blocking): the state treatment of the distribution, the timing within the year. The additional 10% before 59 1/2 is `adjustments.early_distribution_tax`, applied by `calculate_year_complete`.
"""
from __future__ import annotations

import csv
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from . import rmd_rule

D = Decimal
ZERO = D(0)
ROOT = Path(__file__).resolve().parents[1]
CURRENT_VALUES = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
IRA_TYPES = ('traditional_ira', 'rollover_ira', 'sep_ira', 'simple_ira')
PLAN_TYPES = ('plan_401k_traditional', 'plan_403b', 'plan_457b_governmental', 'plan_457b_nongovernmental')
REQUIRED_STATEMENTS = ('year_end_balance', 'no_rollover_transfer_or_qcd', 'no_current_year_nondeductible_contribution', 'required_minimum_distribution', 'source_id')
START_AGE_ROW = ('E013593', 'rmd_starting_age_all')
JOINT_PREFIX = 'joint_last_survivor_expectancy_ages_'
_CACHE: dict[str, Any] = {}


def _table() -> dict[str, Any]:
    """{'start_age': Decimal, 'divisors': {age: Decimal}, 'rows': {...}} from the final data (2026 tier 1 divisors, the start-age row); empty when anything is missing."""
    if 'table' in _CACHE:
        return _CACHE['table']
    out: dict[str, Any] = {}
    if CURRENT_VALUES.exists():
        divisors, start = {}, None
        with open(CURRENT_VALUES, encoding='utf-8', newline='') as handle:
            for row in csv.DictReader(handle):
                if row['topic_id'] != 'RET-02' or row['recommended'] != '1' or row['evidence_only'] == '1':
                    continue
                if row['param'].startswith('uniform_lifetime_divisor_age_') and row['tax_year'] == '2026' and row['tier'] == '1':
                    divisors[int(row['param'].rsplit('_', 1)[1])] = (D(row['value']), row['row_id'])
                elif (row['row_id'], row['param']) == START_AGE_ROW:
                    start = (D(row['value']), row['row_id'])
        if start is not None and divisors and all(a in divisors for a in range(72, 121)):
            out = {'start_age': start[0], 'start_row': start[1], 'divisors': {a: v[0] for a, v in divisors.items()}, 'divisor_rows': {a: v[1] for a, v in divisors.items()}}
    _CACHE['table'] = out
    return out


def _joint_table() -> dict[tuple[int, int], Decimal]:
    """{(owner age, spouse age): divisor} of the Joint and Last Survivor table (final data RET-02, 2026, tier 1; 14,632 rows); empty when it is not there."""
    if 'joint' not in _CACHE:
        out: dict[tuple[int, int], Decimal] = {}
        if CURRENT_VALUES.exists():
            with open(CURRENT_VALUES, encoding='utf-8', newline='') as handle:
                for row in csv.DictReader(handle):
                    if row['topic_id'] == 'RET-02' and row['recommended'] == '1' and row['evidence_only'] != '1' and row['param'].startswith(JOINT_PREFIX) and row['tax_year'] == '2026' and row['tier'] == '1':
                        a, b = row['param'][len(JOINT_PREFIX):].split('_')
                        out[(int(a), int(b))] = D(row['value'])
        _CACHE['joint'] = out if len(out) > 10000 else {}
    return _CACHE['joint']


def stated_in_full(stated: Any) -> bool:
    return (isinstance(stated, dict) and all(k in stated for k in REQUIRED_STATEMENTS) and stated['year_end_balance'] == 'snapshot_balance'
            and stated['no_rollover_transfer_or_qcd'] is True and stated['no_current_year_nondeductible_contribution'] is True
            and stated['required_minimum_distribution'] in ('at_least_required', 'not_modelled') and isinstance(stated['source_id'], str) and bool(stated['source_id'].strip()))


def _age_in_year(birth: str, year: int) -> int:
    return year - date.fromisoformat(birth).year                # the age reached in the calendar year (the RMD age rule)


def _num(value: Any) -> Decimal | None:
    return None if value is None or isinstance(value, bool) else D(str(value))


def _issue(code: str, message: str, path: str = '') -> dict[str, Any]:
    return {'code': code, 'message': message, 'blocking': False, 'path': path}


def compute(persona: dict[str, Any], portfolio: dict[str, Any], policy: Any, year: int | None, stated: Any, return_owners: tuple[str, ...] = ('primary', 'spouse')) -> dict[str, Any]:
    """-> {'taxable_by_owner', 'taxable_total', 'handled_accounts', 'ledger', 'issues', 'assumptions'}. Empty (nothing handled) unless the statements are all made."""
    out: dict[str, Any] = {'taxable_by_owner': {}, 'taxable_total': ZERO, 'handled_accounts': set(), 'ledger': [], 'issues': [], 'assumptions': []}
    if not stated_in_full(stated):
        if stated is not None:
            out['issues'].append(_issue('reported_distributions_statement_incomplete', 'the attestation reported_distributions must state: ' + ', '.join(REQUIRED_STATEMENTS) + '; nothing was derived', 'attestations/reported_distributions'))
        return out
    if type(year) is not int:
        return out
    from . import retirement
    household = persona.get('household') or {}
    table = _table()
    rmd_on = stated['required_minimum_distribution'] == 'at_least_required'
    if rmd_on and not table:
        out['issues'].append(_issue('rmd_table_not_in_data', 'the Uniform Lifetime divisors (2026, tier 1) or the start age are not in the final data as expected: the required minimum distribution was not applied', ''))
        rmd_on = False
    for who in ('primary', 'spouse'):
        person = household.get(who)
        if not isinstance(person, dict):
            continue
        if who not in return_owners:                      # a married-separate (or single / head-of-household) return carries only its own owner's income: the spouse's distributions belong to the spouse's return
            if any(a.get('owner') == who and (a.get('account_facts') or {}).get('retirement') for a in portfolio.get('accounts', [])):
                out['issues'].append(_issue('spouse_distributions_not_on_this_return', 'the %s\'s retirement distributions belong to that person\'s own return, not to this one: not counted' % who, '/portfolio/accounts'))
            continue
        accounts = [a for a in portfolio.get('accounts', []) if a.get('owner') == who and (a.get('account_facts') or {}).get('retirement') and a.get('account_type') in IRA_TYPES + PLAN_TYPES
                    and not (a.get('account_facts') or {}).get('inherited_ira')]
        if not accounts:
            continue
        dob = person.get('date_of_birth')
        age = _age_in_year(str(dob), year) if dob else None
        if dob:
            rule_age, rule_source, rule_assumption = rmd_rule.start_age(str(dob))
        elif table:
            rule_age, rule_source, rule_assumption = int(table['start_age']), 'Fallback to final data row E013593 (rmd_starting_age_all); date of birth unavailable.', False
        else:
            rule_age, rule_source, rule_assumption = None, 'Date of birth and fallback data row E013593 are unavailable.', False
        divisor = table['divisors'].get(age) if (rmd_on and age is not None and rule_age is not None and age >= rule_age) else None
        rmd_table = 'uniform_lifetime'
        spouse = household.get('spouse') if who == 'primary' else household.get('primary')
        if (divisor is not None and stated.get('spouse_sole_beneficiary') is True and isinstance(spouse, dict) and spouse.get('date_of_birth') and person.get('date_of_birth')):
            # the Joint and Last Survivor table applies only when the spouse is the owner's SOLE beneficiary (the caller states it) and more than 10 years younger (from the dates of birth)
            spouse_age = _age_in_year(str(spouse['date_of_birth']), year)
            joint = _joint_table().get((age, spouse_age))
            if joint is not None and (age - spouse_age) > 10:
                divisor, rmd_table = joint, 'joint_last_survivor'
        rmd_applies = divisor is not None
        entry: dict[str, Any] = {'owner': who, 'age_reached_in_year': age,
                                 'rmd_rule': {'rule_id': rmd_rule.RULE_ID, 'age': rule_age, 'source': rule_source, 'assumption': rule_assumption},
                                 'rmd_applies': rmd_applies, 'divisor': str(divisor) if divisor else None, 'rmd_table': rmd_table if rmd_applies else None,
                                 'divisor_row': table['divisor_rows'].get(age) if (rmd_applies and rmd_table == 'uniform_lifetime') else None, 'accounts': []}
        owner_taxable = ZERO
        # ---- all traditional IRAs: one contract, one distribution, Form 8606 pro rata
        iras = [a for a in accounts if a['account_type'] in IRA_TYPES]
        if iras:
            facts = [a['account_facts']['retirement'] for a in iras]
            dist = [_num(f.get('distributions_taken_this_year')) for f in facts]
            basis = [_num(f.get('after_tax_basis')) for f in facts]
            prior = [_num(f.get('prior_year_end_balance')) for f in facts]
            if any(x is None for x in dist + basis):
                out['issues'].append(_issue('ira_distribution_or_basis_unknown', 'a distribution or an after-tax basis of the %s is unknown: the IRA distributions of this owner stay unresolved' % who, '/portfolio/accounts'))
            else:
                reported = sum(dist, ZERO)
                required = ZERO
                if rmd_applies:
                    if any(x is None for x in prior):
                        out['issues'].append(_issue('rmd_prior_balance_unknown', 'a prior year-end IRA balance of the %s is unknown: the required minimum distribution could not be computed, only the reported amount is used' % who, '/portfolio/accounts'))
                    else:
                        required = sum(prior, ZERO) / divisor
                used = max(reported, required)
                value = sum((D(str(a['value'])) for a in iras), ZERO)
                p = {'distributions': used, 'conversions': ZERO, 'year_end_value': value, 'basis': sum(basis, ZERO), 'special': False}
                records, _state, gaps = retirement.post_ira(p, {'event_id': who + ':ira:' + str(year), 'owner_id': who, 'account_id': '+'.join(a['account_id'] for a in iras), 'period': str(year), 'effective_date': '%d-12-31' % year}, policy, year)
                if gaps:
                    out['issues'].append(_issue(gaps[0][0], gaps[0][1], '/portfolio/accounts'))
                else:
                    taxable = sum((r['income_inclusion_amount'] for r in records if r['event_type'] == 'ira_distribution'), ZERO)
                    ratio = records[0]['pro_rata_ratio'] if records else ZERO
                    owner_taxable += taxable
                    out['handled_accounts'].update(a['account_id'] for a in iras)
                    entry['accounts'] += [a['account_id'] for a in iras]
                    entry['ira'] = {'reported_distributions': str(reported), 'required_minimum': str(required), 'distributions_used': str(used), 'year_end_value_used': str(value), 'after_tax_basis': str(p['basis']),
                                    'form_8606_nontaxable_ratio': str(ratio), 'taxable': str(taxable)}
        # ---- employer plans: taxable in full unless an after-tax basis is stated
        for a in (a for a in accounts if a['account_type'] in PLAN_TYPES):
            f = a['account_facts']['retirement']
            d, b, pr = _num(f.get('distributions_taken_this_year')), _num(f.get('after_tax_basis')), _num(f.get('prior_year_end_balance'))
            if d is None or b is None:
                out['issues'].append(_issue('plan_distribution_or_basis_unknown', 'a distribution or basis of plan account %s is unknown: unresolved' % a['account_id'], '/portfolio/accounts'))
                continue
            if b > 0:
                out['issues'].append(_issue('plan_after_tax_basis_not_modelled', 'plan account %s holds an after-tax basis: its distributions stay unresolved' % a['account_id'], '/portfolio/accounts'))
                continue
            required = (pr / divisor) if (rmd_applies and pr is not None) else ZERO
            if rmd_applies and pr is None:
                out['issues'].append(_issue('rmd_prior_balance_unknown', 'the prior year-end balance of plan account %s is unknown: only the reported amount is used' % a['account_id'], '/portfolio/accounts'))
            used = max(d, required)
            owner_taxable += used
            out['handled_accounts'].add(a['account_id'])
            entry['accounts'].append(a['account_id'])
            entry.setdefault('plans', []).append({'account_id': a['account_id'], 'reported_distributions': str(d), 'required_minimum': str(required), 'taxable': str(used)})
        if not entry['accounts']:
            continue
        entry['taxable'] = str(owner_taxable)
        out['taxable_by_owner'][who] = owner_taxable
        out['taxable_total'] += owner_taxable
        out['ledger'].append(entry)
        if age is not None and age < 60 and owner_taxable > 0:
            out['issues'].append(_issue('early_distribution_additional_tax_not_computed', 'the %s is under 60 in %d: a distribution before 59 1/2 may carry the 10%% additional tax, which is not computed here (no exception facts)' % (who, year), '/portfolio/accounts'))
    if out['handled_accounts']:
        out['assumptions'] = [
            {'code': 'ira_year_end_balance_is_the_snapshot_balance', 'message': 'The Form 8606 year-end value is the CI snapshot balance (stated by the caller); a distribution taken later in the year would lower it.'},
            {'code': 'reported_distributions_are_not_rollovers_transfers_or_qcds', 'message': 'Every reported amount is treated as a taxable distribution (stated by the caller); a rollover, transfer or QCD is not income.'}]
        if rmd_on:
            out['assumptions'].append({'code': 'rmd_uniform_lifetime_table_and_at_least_required', 'message': 'Required minimum distribution = prior year-end balance / Uniform Lifetime divisor (final data 2026 tier 1); the larger of required and reported is the year\'s distribution; '
                                       'the Joint and Last Survivor table is used only for a spouse stated to be the sole beneficiary and more than 10 years younger (otherwise the uniform table overstates the requirement); an inherited IRA is left alone.'})
        if any(row['rmd_rule']['assumption'] and 'born 1959' in row['rmd_rule']['source'] for row in out['ledger']):
            out['assumptions'].append({'code': 'rmd_1959_start_age_assumption', 'message': 'For an owner born in 1959, RMD-1 uses age 73 as an assumption because the final rule reserves this cohort.'})
    return out
