"""Non-qualified annuity events before the annuity starting date (Person 1, Delivery C).

What we have data for (supplied rules):
  * withdrawal or contract loan: treated as received not as an annuity and taxed income-first: the amount
    allocable to income is the excess of the contract value just before over the investment in the contract
    (L-B0280-V00031/V00032/V00033, L-B0030-V00010); investment in contract = premiums less excludable
    amounts already received (L-B0448-V00004, L-B0034-V00213/V00214);
  * complete surrender: the amount received is included to the extent of income on the contract (L-B0280-V00034);
  * direct 1035 exchange of a whole contract: no income, investment in contract carries over (L-B0030-V00015,
    L-B0449-V00008);
  * payments after the annuity starting date (annuity_payment), single life: exclusion ratio = investment in the
    contract / expected return, expected return = annual payment x the supplied Pub 939 Table V one-life multiple
    for the age at the starting date (federal_facts param expected_return_multiple_one_life_table_v); the excluded
    part stops once the whole investment has been recovered.
  * the same for TWO lives (joint and last survivor,): expected return = annual payment x the Pub 939 Table VI
    multiple for both ages (tables/annuity_table_vi_two_lives.csv with its SOURCE.json: edition, pages, checksums); when
    the survivor's payment is different (`survivor_annual_payment`) the expected return is the first life's payment x its
    Table V multiple plus the survivor's payment x (the Table VI multiple minus that Table V multiple), the publication's
    own computation ('Different payments to survivor'). Joint-LIFE-ONLY contracts (Table VIA) are not covered.
Not implemented (no supplied data, or out of scope): joint-life-only annuities (Table VIA), refund /
period-certain adjustments to the investment, partial 1035 exchanges, losses on surrender. The additional tax on an early
distribution is NOT applied to a non-qualified annuity: 26 U.S.C. 72(q) governs it and is absent from the supplied
tables, while L-B0410-V00001 is expressly about IRAs and L-B0401-V00002 about qualified retirement plans, so neither
reaches this contract. Records still carry `additional_tax_base`; `federal_taxes.early_distribution` refuses such a
record with `annuity_additional_tax_rule_unavailable` rather than charging it under a rule that does not cover it.
The ledger keeps no contract state: the caller supplies the contract value and investment in contract at the
event. Annuities held inside an IRA are not taxed here.
Fail-soft per event: missing rules give a record with amount None and status `unsupported`.
"""
from __future__ import annotations
import csv
import hashlib
import io
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any
from .lot_ledger import LedgerError, ZERO, reject_unknown_keys, to_decimal
from .retirement import rules_present, vintage

COMMON = {'event_id', 'event_type', 'owner_id', 'account_id', 'effective_date', 'sequence', 'provenance', 'note'}
WITHDRAWAL_RULES = ('L-B0030-V00010', 'L-B0280-V00031', 'L-B0280-V00032', 'L-B0280-V00033', 'L-B0448-V00004')
SURRENDER_RULES = ('L-B0280-V00034', 'L-B0448-V00004')
EXCHANGE_RULES = ('L-B0030-V00015', 'L-B0449-V00008')
PAYMENT_RULES = ('L-B0448-V00004',)
TABLE_V = 'expected_return_multiple_one_life_table_v'
TABLE_VI_FILE = 'annuity_table_vi_two_lives.csv'            # Pub 939 Table VI, upper triangle (age_a <= age_b); the SOURCE.json beside it holds the edition, pages and checksums
KEYS = {'annuity_withdrawal': {'kind', 'amount_received', 'contract_value_before', 'investment_in_contract_before'},
        'annuity_surrender': {'amount_received', 'investment_in_contract_before'},
        'annuity_exchange': {'to_account_id', 'investment_in_contract_before', 'direct_exchange', 'partial'},
        'annuity_payment': {'amount_received', 'annual_payment_at_start', 'age_at_annuity_start', 'investment_in_contract_at_start',
                            'excluded_in_prior_years', 'lives', 'age_second_life', 'survivor_annual_payment'}}


def parse_annuity(ev: dict[str, Any], where: str) -> dict[str, Any]:
    kind = ev['event_type']
    reject_unknown_keys(ev, COMMON | KEYS[kind], where)
    p: dict[str, Any] = {}
    for k in KEYS[kind] - {'kind', 'to_account_id', 'direct_exchange', 'partial', 'age_at_annuity_start', 'lives', 'age_second_life', 'survivor_annual_payment'}:
        p[k] = to_decimal(ev.get(k), f'{where}/{k}')
        if p[k] < 0:
            raise LedgerError('invalid_amount', f'{where}: {k} cannot be negative', path=f'{where}/{k}')
    if kind == 'annuity_withdrawal':
        p['kind'] = ev.get('kind', 'withdrawal')
        if p['kind'] not in ('withdrawal', 'loan'):
            raise LedgerError('invalid_event', f'{where}/kind must be withdrawal or loan', path=f'{where}/kind')
        if p['amount_received'] > p['contract_value_before']:
            raise LedgerError('invalid_amount', f'{where}: amount_received cannot exceed contract_value_before', path=where)
    if kind == 'annuity_payment':
        age, lives = ev.get('age_at_annuity_start'), ev.get('lives', 1)
        if isinstance(age, bool) or not isinstance(age, int) or isinstance(lives, bool) or not isinstance(lives, int):
            raise LedgerError('invalid_event', f'{where}: age_at_annuity_start and lives must be integers', path=where)
        p['age'], p['lives'] = age, lives
        second = ev.get('age_second_life')
        if second is not None and (isinstance(second, bool) or not isinstance(second, int)):
            raise LedgerError('invalid_event', f'{where}: age_second_life must be an integer', path=f'{where}/age_second_life')
        p['age_second_life'] = second
        if ev.get('survivor_annual_payment') is not None:
            p['survivor_annual_payment'] = to_decimal(ev['survivor_annual_payment'], f'{where}/survivor_annual_payment')
            if p['survivor_annual_payment'] < 0:
                raise LedgerError('invalid_amount', f'{where}: survivor_annual_payment cannot be negative', path=f'{where}/survivor_annual_payment')
        else:
            p['survivor_annual_payment'] = None
        if p['annual_payment_at_start'] <= 0:
            raise LedgerError('invalid_amount', f'{where}: annual_payment_at_start must be positive', path=where)
        if p['excluded_in_prior_years'] > p['investment_in_contract_at_start']:
            raise LedgerError('invalid_amount', f'{where}: excluded_in_prior_years cannot exceed investment_in_contract_at_start', path=where)
    if kind == 'annuity_exchange':
        p['to_account_id'] = ev.get('to_account_id')
        if not isinstance(p['to_account_id'], str) or not p['to_account_id']:
            raise LedgerError('missing_field', f'{where}: to_account_id is required', path=f'{where}/to_account_id')
        for flag in ('direct_exchange', 'partial'):
            if flag in ev and not isinstance(ev[flag], bool):
                raise LedgerError('invalid_event', f'{where}/{flag} must be true or false', path=f'{where}/{flag}')
        if p['to_account_id'] == ev.get('account_id'):
            raise LedgerError('invalid_event', f'{where}: to_account_id must differ from account_id', path=f'{where}/to_account_id')
        p['direct'] = ev.get('direct_exchange') is True
        p['partial'] = ev.get('partial', False) is True
    return p


def post_annuity(kind: str, p: dict[str, Any], meta: dict[str, Any], provider: Any, law_year: int | None) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[tuple[str, str]]]:
    base = {'event_id': meta['event_id'], 'owner_id': meta['owner_id'], 'account_id': meta['account_id'], 'period': meta['period'],
            'effective_date': meta['effective_date'], 'character': 'ordinary', 'event_type': kind,
            'additional_tax_status': 'base_provided_for_tax_calculation'}
    rules = {'annuity_withdrawal': WITHDRAWAL_RULES, 'annuity_surrender': SURRENDER_RULES, 'annuity_exchange': EXCHANGE_RULES,
             'annuity_payment': PAYMENT_RULES}[kind]
    ok, rows = rules_present(provider, rules)

    def unsupported(code: str, msg: str):
        return [{**base, 'amount': None, 'income_inclusion_amount': None, 'inclusion_status': 'unsupported', 'reason': code}], None, [(code, msg)]

    if not ok:
        return unsupported('annuity_rules_unavailable', f'{kind}: the supplied rules {rules} are not all available from the rule provider; no taxable amount is computed.')
    status = vintage(rows, law_year)
    if kind == 'annuity_payment':
        if p['lives'] not in (1, 2):
            return unsupported('annuity_joint_life_not_supported', 'Only one-life and two-life (joint and last survivor) annuities are supported.')
        multiple = table_v_multiple(provider, p['age'])
        if multiple is None:
            return unsupported('annuity_table_unavailable', f"No Table V one-life expected-return multiple for age {p['age']} is available from the rule provider.")
        inclusion_status = 'exclusion_ratio_single_life_table_v'
        if p['lives'] == 2:
            second = p.get('age_second_life')
            if second is None:
                return unsupported('annuity_second_age_missing', "A two-life annuity needs age_second_life (the second annuitant's age at the annuity starting date).")
            joint = two_life_multiple(provider, p['age'], second)
            if joint is None:
                return unsupported('annuity_two_life_table_unavailable', f"No Table VI two-life multiple for ages {p['age']} and {second} is available (table missing, ages outside 5 to 115, or its checksum does not match its SOURCE.json).")
            surv = p.get('survivor_annual_payment')
            if surv is None or surv == p['annual_payment_at_start']:
                multiple = joint
                expected = p['annual_payment_at_start'] * joint
            else:
                expected = p['annual_payment_at_start'] * multiple + surv * (joint - multiple)          # Pub 939, 'Different payments to survivor'
                multiple = expected / p['annual_payment_at_start']
            inclusion_status = 'exclusion_ratio_two_lives_table_vi'
        else:
            expected = p['annual_payment_at_start'] * multiple
        ratio = min(Decimal('1'), p['investment_in_contract_at_start'] / expected)
        room = max(ZERO, p['investment_in_contract_at_start'] - p['excluded_in_prior_years'])   # exclusion stops once the investment is recovered
        excluded = min(p['amount_received'] * ratio, room)
        taxable = p['amount_received'] - excluded
        return [{**base, 'gross_amount': p['amount_received'], 'amount': taxable, 'income_inclusion_amount': taxable, 'nontaxable_amount': excluded,
                 'exclusion_ratio': ratio, 'expected_return': expected, 'expected_return_multiple': multiple, 'additional_tax_base': None,
                 'inclusion_status': inclusion_status, 'rule_status': status}], \
               {'account_id': meta['account_id'], 'period': meta['period'], 'excluded_cumulative': p['excluded_in_prior_years'] + excluded}, []
    if kind == 'annuity_exchange':
        if p['partial']:
            return unsupported('annuity_partial_exchange_not_supported', 'Partial 1035 exchanges are not implemented (basis allocation and the 180-day rule are not modelled).')
        if not p['direct']:
            return unsupported('annuity_exchange_not_direct', 'A 1035 exchange needs a direct exchange or assignment (L-B0449-V00008); otherwise it is a surrender/purchase and is not computed here.')
        return [{**base, 'amount': ZERO, 'income_inclusion_amount': ZERO, 'additional_tax_base': None, 'inclusion_status': 'tax_free_direct_1035_exchange', 'rule_status': status}], \
               {'account_id': p['to_account_id'], 'period': meta['period'], 'investment_in_contract': p['investment_in_contract_before'],
                'note': 'investment in contract carries over (L-B0030-V00015)'}, []
    recv, inv = p['amount_received'], p['investment_in_contract_before']
    if kind == 'annuity_surrender':
        taxable = max(ZERO, recv - inv)
        state_inv = ZERO
        status_name = 'income_on_contract_at_surrender'
    else:
        taxable = min(recv, max(ZERO, p['contract_value_before'] - inv))      # income first (L-B0280-V00032)
        state_inv = inv - (recv - taxable)
        status_name = 'income_first_withdrawal' if p['kind'] == 'withdrawal' else 'income_first_contract_loan'
    rec = {**base, 'gross_amount': recv, 'amount': taxable, 'income_inclusion_amount': taxable, 'nontaxable_amount': recv - taxable,
           'additional_tax_base': taxable, 'inclusion_status': status_name, 'rule_status': status}
    return [rec], {'account_id': meta['account_id'], 'period': meta['period'], 'investment_in_contract': state_inv}, []


def table_v_multiple(provider: Any, age: int) -> Decimal | None:
    """Pub 939 Table V, one life. Supplied rows: param expected_return_multiple_one_life_table_v, condition ending 'age N'."""
    if provider is None:
        return None
    for r in provider.find(param=TABLE_V):
        m = re.search(r'age (\d+)\s*$', r.get('condition', ''))
        if m and int(m.group(1)) == age:
            return Decimal(r['value_std'])
    return None


_TABLE_VI_CACHE: dict[str, dict[tuple[int, int], Decimal] | None] = {}


def two_life_multiple(provider: Any, age_a: int, age_b: int) -> Decimal | None:
    """Pub 939 Table VI (two lives), read from the data file beside the rule provider's tables. None when the provider has no data folder, the file is missing, an age is
    outside 5 to 115, or the file's SHA-256 does not match the one recorded in its SOURCE.json (a changed table is not used)."""
    root = getattr(provider, 'root', None)
    if root is None:
        return None
    path = Path(root) / 'tables' / TABLE_VI_FILE
    key = str(path)
    if key not in _TABLE_VI_CACHE:
        table: dict[tuple[int, int], Decimal] | None = None
        try:
            raw = path.read_bytes()
            meta = json.loads(path.with_name(path.stem + '.SOURCE.json').read_text(encoding='utf-8'))
            if hashlib.sha256(raw).hexdigest() == meta.get('file_sha256'):
                table = {}
                for row in csv.DictReader(io.StringIO(raw.decode('utf-8'), newline='')):
                    table[(int(row['age_a']), int(row['age_b']))] = Decimal(row['multiple'])
        except (OSError, ValueError, KeyError):
            table = None
        _TABLE_VI_CACHE[key] = table
    table = _TABLE_VI_CACHE[key]
    if not table:
        return None
    lo, hi = sorted((age_a, age_b))
    return table.get((lo, hi))
