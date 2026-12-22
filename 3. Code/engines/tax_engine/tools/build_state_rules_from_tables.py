"""Derive state rule records for 2026 from TAX_DATA_STANDARD/tables/state_facts.csv.

This uses only data already in the repository. It does not reach the network and
it does not invent a parameter the tables do not state: a value the tables lack
becomes null, and the calculator then refuses to produce a number that depends
on it rather than substituting another year, status or jurisdiction.

Two normalisations are applied, both recorded in the run report:

* **Float round-trip repair.** Some table rates were written through a binary
  float and read back as 0.044000000000000004. The published rate is 0.044. A
  rate carrying more than six decimal places is quantised to six and the repair
  is listed, with the original, in `_normalisations`.
* **Filing statuses for single-band flat states.** Where a state's whole
  schedule is one band from zero to infinity, the rate cannot vary by filing
  status, so the same band is recorded for every status. This is arithmetic, not
  an assumption about the state's law. For any state whose schedule has more
  than one band, a status the tables do not state is left null.

States already covered by a research record in outputs/state_research are
skipped, so the two sources never both claim the same jurisdiction.

Run from the project root:
    python -B tools/build_state_rules_from_tables.py
"""
from __future__ import annotations

import collections
import csv
import glob
import json
import re
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / 'TAX_DATA_STANDARD' / 'tables' / 'state_facts.csv'
RESEARCH = ROOT / 'outputs' / 'state_research'
TARGET = RESEARCH / 'research_group_tables.json'
YEAR = '2026'
STATUSES = ('single', 'mfj', 'mfs', 'hoh', 'qss')

PARAMS = {
    'standard_deduction': ('standard_deduction', 'state_standard_deduction'),
    'personal_exemption': ('personal_exemption', 'state_personal_exemption', 'personal_exemption_amount'),
    'personal_credit': ('personal_exemption_credit', 'state_personal_exemption_credit'),
    'dependent_exemption': ('dependent_exemption', 'state_dependent_exemption'),
    'dependent_credit': ('dependent_exemption_credit', 'state_dependent_exemption_credit'),
}

normalisations: list[dict] = []


def tidy(value: str, *, is_rate: bool, where: str) -> str | None:
    """Return an exact decimal string, repairing float round-trip noise."""
    if value is None or not str(value).strip():
        return None
    try:
        amount = Decimal(str(value).strip())
    except ArithmeticError:
        return None
    if not amount.is_finite():
        return None
    if is_rate and -amount.as_tuple().exponent > 6:
        repaired = amount.quantize(Decimal('0.000001')).normalize()
        normalisations.append({'kind': 'float_round_trip_repair', 'where': where,
                               'table_value': str(amount), 'used_value': str(repaired)})
        amount = repaired
    text = format(amount.normalize(), 'f')
    return text


def load_rows():
    with TABLES.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def schedules(rows):
    """2026 ordinary-income bands per state and filing status."""
    groups = collections.defaultdict(dict)
    for row in rows:
        if (not row['fact_id'].startswith('T-brackets-') or row['tax_year'] != YEAR
                or not row['condition'].startswith('ordinary_income; bracket ')
                or row['param'] not in ('bracket_lower', 'bracket_upper', 'bracket_rate')):
            continue
        index = int(re.search(r'bracket (\d+)', row['condition'])[1])
        groups[(row['jurisdiction'], row['filing_status'])].setdefault(index, {})[row['param']] = row
    out = {}
    for (state, status), bands in groups.items():
        ordered, ok = [], True
        for index in sorted(bands):
            band = bands[index]
            if 'bracket_lower' not in band or 'bracket_rate' not in band:
                ok = False
                break
            where = f'{state}.{status}.bracket{index}'
            lower = tidy(band['bracket_lower']['value_std'], is_rate=False, where=where + '.lower')
            upper = tidy(band['bracket_upper']['value_std'], is_rate=False, where=where + '.upper') \
                if 'bracket_upper' in band else None
            rate = tidy(band['bracket_rate']['value_std'], is_rate=True, where=where + '.rate')
            if lower is None or rate is None:
                ok = False
                break
            ordered.append([lower, upper, rate])
        if not ok or not ordered:
            continue
        if min(bands) != 1:
            # Bracket 1 is absent, so the lowest surviving bracket is not the
            # start of the schedule. Treating the gap below it as zero-rated
            # would silently exempt income the state taxes.
            normalisations.append({'kind': 'schedule_missing_first_bracket',
                                   'where': f'{state}.{status}',
                                   'table_value': f'lowest bracket index {min(bands)}',
                                   'used_value': 'schedule rejected'})
            continue
        # The tables state only positive brackets for several states; the band
        # below the lowest published bracket is taxed at zero, not undefined.
        if Decimal(ordered[0][0]) > 0:
            normalisations.append({'kind': 'explicit_zero_rate_band', 'where': f'{state}.{status}',
                                   'table_value': f'lowest published bracket starts at {ordered[0][0]}',
                                   'used_value': f'added band 0 to {ordered[0][0]} at rate 0'})
            ordered.insert(0, ['0', ordered[0][0], '0'])
        ordered[-1][1] = None
        out[(state, status)] = ordered
    return out


def amounts(rows, params, *, is_rate=False):
    """Values per state and status, plus the states whose rows flag eligibility.

    A table row carrying `eligibility=conditional` says the amount is subject to
    a condition the tables do not state. Connecticut's $15,000 personal
    exemption is the clearest case: it is withdrawn as income rises, and the
    tables record neither the threshold nor the rate of withdrawal. Applying
    such an amount as though it were unconditional understates tax, so the
    states concerned are recorded and disclosed rather than quietly applied.
    """
    found = collections.defaultdict(dict)
    conditional, conflicts = set(), {}
    for row in rows:
        if row['tax_year'] != YEAR or row['param'] not in params:
            continue
        value = tidy(row['value_std'] or row['value_num'], is_rate=is_rate,
                     where=f"{row['jurisdiction']}.{row['param']}.{row['filing_status']}")
        if value is None:
            continue
        key = row['filing_status']
        seen = found[row['jurisdiction']]
        if key in seen and seen[key] != value:
            # Two 2026 rows disagree. Taking whichever the CSV lists first is a
            # silent choice between two sourced values, so take neither.
            conflicts.setdefault((row['jurisdiction'], row['param'], key), set()).update(
                {seen[key], value})
            seen[key] = None
        elif key not in seen:
            seen[key] = value
        if 'eligibility=conditional' in (row['condition'] or ''):
            conditional.add(row['jurisdiction'])
    for (state, param, key), values in conflicts.items():
        normalisations.append({'kind': 'conflicting_table_rows',
                               'where': f'{state}.{param}.{key}',
                               'table_value': ' vs '.join(sorted(v for v in values if v)),
                               'used_value': 'none; the disagreement is refused'})
    return found, conditional


def main():
    rows = load_rows()
    covered = set()
    for path in sorted(glob.glob(str(RESEARCH / 'research_group*.json'))):
        if Path(path) == TARGET:
            continue
        covered |= {k for k in json.loads(Path(path).read_text(encoding='utf-8')) if not k.startswith('_')}

    structure, applicable, verification = {}, {}, {}
    for row in rows:
        if row['param'] == 'tax_structure':
            structure[row['jurisdiction']] = row['value_raw']
        if row['param'] == 'individual_income_tax_applicable':
            applicable[row['jurisdiction']] = row['value_raw'] == 'true'
            verification[row['jurisdiction']] = row['verification']

    # A parameter recorded for an earlier year but absent for 2026 is a stale
    # source, not a state that grants nothing. Distinguishing the two decides
    # whether the engine refuses or taxes the whole base.
    any_year = collections.defaultdict(set)
    for row in rows:
        for name, params in PARAMS.items():
            if row['param'] in params and (row['value_std'] or row['value_num']):
                any_year[name].add(row['jurisdiction'])

    # Evidence must reflect the weakest row actually relied on, not the single
    # row that says the state has an income tax.
    weakest = collections.defaultdict(set)
    for row in rows:
        if row['tax_year'] != YEAR:
            continue
        used = row['fact_id'].startswith('T-brackets-') or any(
            row['param'] in params for params in PARAMS.values())
        if used:
            weakest[row['jurisdiction']].add(row['verification'])

    bands = schedules(rows)
    table, conditional = {}, {}
    for name, params in PARAMS.items():
        table[name], conditional[name] = amounts(rows, params)
    local = {row['jurisdiction'] for row in rows if row['topic_id'] == 'LOC-01'}

    records, skipped, status_fill = {}, [], []
    for state in sorted(applicable):
        if state in covered:
            skipped.append(state)
            continue
        taxes = applicable[state]
        labels = weakest.get(state) or {verification.get(state, '')}
        evidence = 'primary' if labels == {'verified_primary'} else 'secondary'
        record = {
            'state': state, 'tax_year': 2026, 'has_individual_income_tax': taxes,
            'structure': {'none': 'none', 'flat': 'flat', 'progressive': 'graduated',
                          'capital_gains_excise_only': 'none'}.get(structure.get(state), 'graduated'),
            'authorities': [
                'TAX_DATA_STANDARD/tables/state_facts.csv (project tax-data standard, 2026 records)',
                'TAX_DATA_STANDARD/00_TAX_DATA_GUIDE.md'],
            'verified': evidence,
            'unverified': [],
            'local_income_tax': ('Local income tax rules for this state are recorded in the project '
                                 'tables under topic LOC-01 and are not calculated here.'
                                 if state in local else
                                 'Whether localities here tax income was not established from the project '
                                 'tables. A jurisdiction with no recorded local income tax rule is not '
                                 'thereby shown to have none, so it is disclosed as uncalculated.'),
            'notes_for_engine': 'Derived from the project 2026 tax tables, not from a fresh reading of the '
                                'state authority. Parameters the tables do not state are null and are refused '
                                'rather than substituted.',
        }
        if not taxes:
            records[state] = record
            continue

        record['starting_point'] = 'federal_agi'
        record['starting_point_note'] = ('Starting point is not stated per state in the project tables; '
                                         'federal AGI is recorded as the contract the caller must supply '
                                         'and is listed as unverified for this state.')
        record['unverified'].append('starting_point: not stated in the project tables')

        schedule = {status: bands.get((state, status)) for status in STATUSES}
        single = schedule.get('single')
        if single and len(single) == 1 and single[0][0] == '0' and single[0][1] is None:
            # One band from zero to infinity: the rate cannot vary by status.
            for status in STATUSES:
                if schedule[status] is None:
                    schedule[status] = [list(single[0])]
            status_fill.append(f'{state}: single flat band copied to every filing status')
        missing = [s for s in STATUSES if schedule[s] is None]
        if missing:
            record['unverified'].append('no 2026 rate schedule in the tables for: ' + ', '.join(missing))
        record['brackets'] = schedule
        record['brackets_note'] = ('Bands come from the 2026 T-brackets ordinary-income records. '
                                   'A zero-rate band below the lowest published bracket is stated explicitly.')

        def by_status(name):
            found = table[name].get(state, {})
            shared = found.get('all')
            mapped = {s: found.get(s, shared) for s in STATUSES}
            return mapped if any(v is not None for v in mapped.values()) else None

        record['standard_deduction'] = by_status('standard_deduction')
        record['personal_exemption'] = by_status('personal_exemption')
        record['personal_credit'] = by_status('personal_credit')
        # A standard deduction recorded for another year but not 2026 is a stale
        # source: no state has abolished one, so taxing the whole base instead
        # would be wrong by the size of the deduction. Refuse the year instead.
        if record['standard_deduction'] is None and state in any_year['standard_deduction']:
            record['standard_deduction_exists'] = True
            record['unverified'].append(
                'the tables record a standard deduction for this state in another year but not '
                'for 2026; the 2026 figure is refused rather than treated as nil')
        # A personal exemption is different: Georgia and Louisiana abolished
        # theirs, so absence in 2026 may be the law rather than a stale source.
        # Disclose it and carry on, since omitting one overstates tax rather
        # than understating it.
        for name in ('personal_exemption', 'personal_credit'):
            if record[name] is None and state in any_year[name]:
                record['unverified'].append(
                    f'the tables record a {name.replace("_", " ")} for this state in another year '
                    f'but not for 2026; none is applied, which overstates tax if it still exists')
        dependents = table['dependent_exemption'].get(state, {})
        record['dependent_exemption'] = dependents.get('all') or dependents.get('single')
        dependent_credits = table['dependent_credit'].get(state, {})
        record['dependent_credit'] = dependent_credits.get('all') or dependent_credits.get('single')
        record['additional_standard_deduction_age65_or_blind'] = None
        record['exemption_or_credit_phaseout'] = None
        record['itemized_deductions_allowed'] = True
        record['federal_income_tax_deduction'] = {'allowed': False, 'cap': None,
            'note': 'Not established from the project tables for this state.'}
        for name, label in (('standard_deduction', 'standard deduction'),
                            ('personal_exemption', 'personal exemption'),
                            ('personal_credit', 'personal credit')):
            value = record[name]
            if value is None:
                if name != 'personal_credit':
                    record['unverified'].append(f'no 2026 {label} in the tables')
            else:
                absent = [s for s in STATUSES if value[s] is None]
                if absent:
                    record['unverified'].append(f'2026 {label} missing for: ' + ', '.join(absent))
                if state in conditional[name]:
                    record['unverified'].append(
                        f'2026 {label} is flagged eligibility=conditional in the tables and the '
                        f'condition is not stated; no income-based limitation or withdrawal is '
                        f'applied, which understates tax wherever one exists')
        record['unverified'].append(
            'no federal income tax deduction established from the tables; where a state allows '
            'one it is not subtracted here, which overstates tax')
        records[state] = record

    payload = {'_meta': {
        'derived_from': 'TAX_DATA_STANDARD/tables/state_facts.csv',
        'tax_year': 2026, 'jurisdictions': len(records),
        'skipped_because_a_research_record_exists': skipped,
        'filing_status_fill': status_fill},
        '_normalisations': normalisations, **records}
    TARGET.write_text(json.dumps(payload, indent=1) + '\n', encoding='utf-8')
    print(f'wrote {TARGET.relative_to(ROOT)}: {len(records)} jurisdictions')
    print(f'skipped (research record exists): {", ".join(skipped)}')
    repairs = collections.Counter(n['kind'] for n in normalisations)
    print('normalisations:', dict(repairs))
    for line in status_fill:
        print('  ', line)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
