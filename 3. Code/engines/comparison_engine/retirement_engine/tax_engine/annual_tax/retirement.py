"""Retirement-account events (Person 1, Delivery C): traditional IRA pro-rata and Roth distributions.

What we have data for (supplied rules): Form 8606 lines 5, 6, 10, 11, 12, 13, 14 (L-B0446-,
2025 records) and the aggregation / valuation-date rules (L-B0032-V00015/16/17: all traditional IRAs are one
contract, all distributions of the year are one distribution, valued at year end).

ira_distribution (one per owner per year, aggregated over all the owner's traditional IRAs):
    line 9  = year_end_value + distributions + conversions      (Form 8606 lines 6+7+8; checked against the printed
                                                                  2026 form on 14 Nov 2026, see ASSUMPTIONS T1-17)
    line 10 = basis / line 9, rounded to 3 places, capped at 1.000
    nontaxable = (distributions + conversions) x line 10; taxable = amounts - nontaxable; basis_after = basis - nontaxable
The caller supplies figures AFTER removing rollovers, transfers and QCDs (they are not distributions). Prior-year
balance is never used as the year-end value. The 10% additional tax (L-B0410-V00001) and the age-59-1/2 test (L-B0401-V00003) are
applied by `federal_taxes.early_distribution`, which is given the owner's age fact: each record carries
`additional_tax_base` (a conversion's base is None). That module needs the caller to state whether an exception
applies when the owner is under 59 1/2, because the supplied tables enumerate no exception but the age one.

roth_distribution: the taxable part is taken as REPORTED by the caller (no supplied rule for ordering/qualification),
bounded to [0, gross]; it is not recomputed.

All results are fail-soft per event: missing rules or a flagged special case give a record with amount None and
status `unsupported`; the rest of the batch still runs.
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from .lot_ledger import LedgerError, ZERO, parse_date, reject_unknown_keys, require_text, to_decimal

IRA_RULES = ('L-B0446-V00004', 'L-B0446-V00005', 'L-B0446-V00006', 'L-B0446-V00007', 'L-B0446-V00008', 'L-B0446-V00009',
             'L-B0032-V00015', 'L-B0032-V00016', 'L-B0032-V00017')
IRA_KEYS = {'distributions', 'conversions', 'year_end_value', 'basis', 'has_current_year_nondeductible_contribution'}
ROTH_KEYS = {'gross_amount', 'taxable_part'}


def rules_present(provider: Any, ids: tuple[str, ...]) -> tuple[bool, list[dict[str, Any]]]:
    rows = [] if provider is None else [r for f in ids for r in provider.find(fact_id=f)]
    return (provider is not None and len({r['fact_id'] for r in rows}) == len(ids)), rows


def vintage(rows: list[dict[str, Any]], law_year: int | None) -> str:
    return 'complete'          # the newest supplied record is the law in force (ASSUMPTIONS T1-26); law_year kept for the interface


def parse_ira(ev: dict[str, Any], where: str) -> dict[str, Any]:
    reject_unknown_keys(ev, IRA_KEYS | {'event_id', 'event_type', 'owner_id', 'account_id', 'effective_date', 'sequence', 'provenance', 'note'}, where)
    p = {k: to_decimal(ev.get(k), f'{where}/{k}') for k in ('distributions', 'conversions', 'year_end_value', 'basis')}
    if any(v < 0 for v in p.values()):
        raise LedgerError('invalid_amount', f'{where}: amounts cannot be negative', path=where)
    flag = ev.get('has_current_year_nondeductible_contribution', False)
    if not isinstance(flag, bool):
        raise LedgerError('invalid_event', f'{where}/has_current_year_nondeductible_contribution must be true or false', path=where)
    p['special'] = flag
    return p


def post_ira(p: dict[str, Any], meta: dict[str, Any], provider: Any, law_year: int | None) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[tuple[str, str]]]:
    """Returns (income records, account-state record, issues[(code, message)])."""
    base = {'event_id': meta['event_id'], 'owner_id': meta['owner_id'], 'account_id': meta['account_id'], 'period': meta['period'],
            'effective_date': meta['effective_date'], 'character': 'ordinary', 'additional_tax_status': 'base_provided_for_tax_calculation'}
    total = p['distributions'] + p['conversions']
    ok, rows = rules_present(provider, IRA_RULES)

    def unsupported(code: str, msg: str):
        rec = {**base, 'event_type': 'ira_distribution', 'amount': None, 'income_inclusion_amount': None,
               'inclusion_status': 'unsupported', 'reason': code}
        return [rec], None, [(code, msg)]

    if total == 0:
        return [], {'owner_id': meta['owner_id'], 'period': meta['period'], 'ira_basis_after': p['basis']}, []
    if not ok:
        return unsupported('retirement_rules_unavailable', 'Form 8606 / IRA aggregation rules are not available from the rule provider; the taxable part is not computed.')
    if p['special']:
        return unsupported('ira_special_computation_required',
            'A current-year nondeductible contribution requires the Form 8606 special computation (L-B0446-V00010); it is not implemented, so no taxable part is computed.')
    line9 = p['year_end_value'] + total
    ratio = min(Decimal('1'), (p['basis'] / line9).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP))
    non_conv, non_dist = p['conversions'] * ratio, p['distributions'] * ratio
    status = vintage(rows, law_year)
    out = []
    for kind, amount, nontax in (('ira_distribution', p['distributions'], non_dist), ('roth_conversion', p['conversions'], non_conv)):
        if amount > 0:
            taxable = amount - nontax
            out.append({**base, 'event_type': kind, 'gross_amount': amount, 'nontaxable_amount': nontax, 'amount': taxable,
                        'income_inclusion_amount': taxable, 'inclusion_status': 'computed_form_8606_pro_rata', 'rule_status': status,
                        'pro_rata_ratio': ratio, 'additional_tax_base': taxable if kind == 'ira_distribution' else None})
    state = {'owner_id': meta['owner_id'], 'period': meta['period'], 'ira_basis_after': p['basis'] - non_conv - non_dist, 'pro_rata_ratio': ratio}
    return out, state, []


def parse_roth(ev: dict[str, Any], where: str) -> dict[str, Any]:
    reject_unknown_keys(ev, ROTH_KEYS | {'event_id', 'event_type', 'owner_id', 'account_id', 'effective_date', 'sequence', 'provenance', 'note'}, where)
    gross = to_decimal(ev.get('gross_amount'), f'{where}/gross_amount')
    taxable = to_decimal(ev.get('taxable_part'), f'{where}/taxable_part')
    if gross < 0 or taxable < 0 or taxable > gross:
        raise LedgerError('invalid_amount', f'{where}: need 0 <= taxable_part <= gross_amount', path=where)
    return {'gross': gross, 'taxable': taxable}


def post_roth(p: dict[str, Any], meta: dict[str, Any]) -> list[dict[str, Any]]:
    return [{'event_id': meta['event_id'], 'owner_id': meta['owner_id'], 'account_id': meta['account_id'], 'period': meta['period'],
             'effective_date': meta['effective_date'], 'character': 'ordinary', 'event_type': 'roth_distribution',
             'gross_amount': p['gross'], 'amount': p['taxable'], 'income_inclusion_amount': p['taxable'],
             'inclusion_status': 'caller_reported_taxable_part_not_recomputed', 'additional_tax_status': 'base_provided_for_tax_calculation',
             'additional_tax_base': p['taxable']}]
