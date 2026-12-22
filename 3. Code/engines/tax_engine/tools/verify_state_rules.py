"""Reconcile the state resident rule dataset against TAX_DATA_STANDARD state_facts.

Two independently produced records of the same published schedule should agree.
This tool reports every disagreement rather than resolving one in favour of the
other: a mismatch is a finding for a human, not something to patch silently.

Run from the project root:
    python -B tools/verify_state_rules.py
    python -B tools/verify_state_rules.py --json outputs/state_rule_reconciliation.json
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from annual_tax.state_tax.rules import FILING_STATUSES, load_state_rules  # noqa: E402

STATE_FACTS = ROOT / 'TAX_DATA_STANDARD' / 'tables' / 'state_facts.csv'
# 50 states and the District of Columbia.
EXPECTED = ('AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT '
            'NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY').split()


def table_schedules(path=STATE_FACTS, year='2026'):
    """Published ordinary-income bands per state and filing status, from the tables."""
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    groups = collections.defaultdict(dict)
    for row in rows:
        if (not row['fact_id'].startswith('T-brackets-')
                or not row['condition'].startswith('ordinary_income; bracket ')
                or row['tax_year'] != year or row['param'] not in
                ('bracket_lower', 'bracket_upper', 'bracket_rate')):
            continue
        index = int(re.search(r'bracket (\d+)', row['condition'])[1])
        groups[(row['jurisdiction'], row['filing_status'])].setdefault(index, {})[row['param']] = row['value_std']
    schedules = {}
    for key, bands in groups.items():
        ordered = []
        for index in sorted(bands):
            band = bands[index]
            if 'bracket_lower' not in band or 'bracket_rate' not in band:
                continue
            ordered.append((Decimal(band['bracket_lower']),
                            Decimal(band['bracket_upper']) if band.get('bracket_upper') else None,
                            Decimal(band['bracket_rate'])))
        if ordered:
            schedules[key] = ordered
    return schedules


def _same(left: Decimal | None, right: Decimal | None) -> bool:
    if left is None or right is None:
        return left is right
    return left == right


EXCEPTIONS_FILE = (ROOT / 'annual_tax' / 'state_tax' / 'data' /
                   'table_reconciliation_exceptions.json')


def documented_corrections(path=EXCEPTIONS_FILE):
    """Differences the dataset asserts are table defects, keyed for lookup."""
    if not Path(path).is_file():
        return {}
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    return {(e['state'], e['filing_status'], e['band'], e['field']): e
            for e in data.get('exceptions', [])}


def compare(ruleset, schedules, corrections=None):
    """Compare dataset bands with table bands, ignoring an explicit zero-rate band."""
    corrections = documented_corrections() if corrections is None else corrections
    findings = []
    for (state, status), table_bands in sorted(schedules.items()):
        if state not in ruleset.rules:
            findings.append({'state': state, 'filing_status': status, 'kind': 'state_absent_from_dataset'})
            continue
        rule = ruleset.rules[state]
        bands = rule.bands(status)
        if bands is None:
            findings.append({'state': state, 'filing_status': status,
                             'kind': 'schedule_absent_from_dataset'})
            continue
        # The tables omit a leading zero-rate band for several states; the
        # dataset states it explicitly. Drop it before comparing positives.
        positive = [b for b in bands if b.rate != 0]
        table_positive = [b for b in table_bands if b[2] != 0]
        if len(positive) != len(table_positive):
            findings.append({'state': state, 'filing_status': status, 'kind': 'band_count_differs',
                             'dataset': len(positive), 'tables': len(table_positive),
                             'dataset_bands': [[str(b.lower), str(b.upper), str(b.rate)] for b in positive],
                             'table_bands': [[str(x[0]), str(x[1]), str(x[2])] for x in table_positive]})
            continue
        for index, (band, row) in enumerate(zip(positive, table_positive)):
            for field, left, right in (('lower', band.lower, row[0]), ('upper', band.upper, row[1]),
                                       ('rate', band.rate, row[2])):
                if _same(left, right):
                    continue
                # A table value carrying binary float round-trip noise is a
                # table defect, not a dataset disagreement; label it as such.
                noisy = (right is not None and left is not None
                         and abs(Decimal(right) - Decimal(left)) < Decimal('0.0000001'))
                documented = corrections.get((state, status, index, field))
                if documented is not None and not noisy:
                    # Only honour the entry if it describes the values actually seen.
                    documented = (documented if str(left) == documented['dataset_value']
                                  and str(right) == documented['table_value'] else None)
                kind = ('float_artifact_in_tables' if noisy else
                        'documented_correction' if documented else 'value_differs')
                finding = {'state': state, 'filing_status': status, 'kind': kind,
                           'band': index, 'field': field,
                           'dataset': str(left), 'tables': str(right)}
                if documented:
                    finding['reason'] = documented['reason']
                    finding['authority'] = documented.get('authority', '')
                findings.append(finding)
    return findings


ALLOWANCE_PARAMS = {
    'standard_deduction': ('standard_deduction', 'state_standard_deduction'),
    'personal_exemption': ('personal_exemption', 'state_personal_exemption', 'personal_exemption_amount'),
    'personal_credit': ('personal_exemption_credit', 'state_personal_exemption_credit'),
    'dependent': ('dependent_exemption', 'state_dependent_exemption',
                  'dependent_exemption_credit', 'state_dependent_exemption_credit'),
}


def table_allowances(path=STATE_FACTS, year='2026'):
    """2026 deduction, exemption and dependent amounts per state and status."""
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    out = collections.defaultdict(dict)
    for row in rows:
        if row['tax_year'] != year:
            continue
        for name, params in ALLOWANCE_PARAMS.items():
            if row['param'] not in params:
                continue
            value = row['value_std'] or row['value_num']
            if not value:
                continue
            key = (row['jurisdiction'], name, row['filing_status'])
            previous = out[key[:2]].get(row['filing_status'])
            if previous is not None and previous != Decimal(value):
                out[key[:2]][row['filing_status']] = 'conflict'
            elif previous is None:
                out[key[:2]][row['filing_status']] = Decimal(value)
    return out


def compare_allowances(ruleset, allowances):
    """Report where the dataset drops or contradicts an amount the tables hold.

    Comparing rate bands alone let a whole class of defect through: nine
    jurisdictions had a sourced 2026 dependent amount that the dataset did not
    carry, and the reconciliation said the two sources agreed.
    """
    findings = []
    for (state, name), by_status in sorted(allowances.items()):
        rule = ruleset.rules.get(state)
        if rule is None or not rule.has_individual_income_tax:
            continue
        shared = by_status.get('all')
        expanded = {s: by_status.get(s, shared) for s in FILING_STATUSES}
        for status, table_value in sorted(expanded.items()):
            if table_value is None:
                continue
            if table_value == 'conflict':
                # Two sourced table rows disagree. Report what the dataset did
                # about it: carried a reviewed value, or refused the parameter.
                resolved = (rule.deduction.amounts.get(status) if name == 'standard_deduction'
                            and rule.deduction.amounts else None)
                findings.append({'state': state, 'parameter': name, 'filing_status': status,
                                 'kind': ('conflict_resolved_in_dataset' if resolved is not None
                                          else 'conflict_refused_in_dataset'),
                                 'dataset': str(resolved) if resolved is not None else None,
                                 'tables': 'two 2026 rows disagree'})
                continue
            if name == 'dependent':
                # A per-dependent amount and a per-dependent credit are both
                # ways a state grants the same relief; either carries the row.
                # Test for None, not truth: Connecticut's dependent exemption
                # is an explicit zero, which is a carried value, not a gap.
                dataset = (rule.exemptions.dependent if rule.exemptions.dependent is not None
                           else rule.exemptions.dependent_credit)
            elif name == 'standard_deduction':
                dataset = rule.deduction.amounts.get(status) if rule.deduction.amounts else None
            else:
                wanted = 'credit' if name == 'personal_credit' else 'amount'
                dataset = (rule.exemptions.personal.get(status)
                           if rule.exemptions.personal and rule.exemptions.model == wanted else None)
            if dataset is None:
                findings.append({'state': state, 'parameter': name, 'filing_status': status,
                                 'kind': 'table_amount_not_carried',
                                 'dataset': None, 'tables': str(table_value)})
            elif dataset != table_value:
                findings.append({'state': state, 'parameter': name, 'filing_status': status,
                                 'kind': 'allowance_differs',
                                 'dataset': str(dataset), 'tables': str(table_value)})
    return findings


def structural_findings(ruleset):
    findings = []
    missing = [code for code in EXPECTED if code not in ruleset.rules]
    extra = [code for code in ruleset.rules if code not in EXPECTED]
    if missing:
        findings.append({'kind': 'jurisdictions_missing', 'states': missing})
    if extra:
        findings.append({'kind': 'unexpected_jurisdictions', 'states': extra})
    for code, rule in sorted(ruleset.rules.items()):
        if not rule.has_individual_income_tax:
            continue
        absent = [s for s in FILING_STATUSES if rule.bands(s) is None]
        if absent:
            findings.append({'kind': 'filing_statuses_without_schedule', 'state': code, 'statuses': absent})
        if rule.evidence_status == 'unverified':
            findings.append({'kind': 'unverified_jurisdiction', 'state': code})
        if rule.unverified:
            findings.append({'kind': 'unverified_parameters', 'state': code,
                             'parameters': list(rule.unverified)})
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', type=Path, default=None, help='write the full report to this path')
    parser.add_argument('--dataset', type=Path, default=None, help='rule dataset to verify')
    args = parser.parse_args(argv)
    ruleset = load_state_rules(args.dataset) if args.dataset else load_state_rules()
    schedules = table_schedules()
    report = {'dataset_id': ruleset.dataset_id, 'ruleset_id': ruleset.identity,
              'law_year': ruleset.law_year,
              'jurisdictions_in_dataset': len(ruleset.rules),
              'table_schedules_compared': len(schedules),
              'structural_findings': structural_findings(ruleset),
              'schedule_findings': compare(ruleset, schedules),
              'allowance_findings': compare_allowances(ruleset, table_allowances())}
    report['schedule_finding_counts'] = dict(
        collections.Counter(f['kind'] for f in report['schedule_findings']))
    report['allowance_finding_counts'] = dict(
        collections.Counter(f['kind'] for f in report['allowance_findings']))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2), encoding='utf-8')
    summary = {k: v for k, v in report.items()
               if k not in ('schedule_findings', 'allowance_findings', 'structural_findings')}
    print(json.dumps(summary, indent=2))
    for finding in report['schedule_findings']:
        if finding['kind'] != 'float_artifact_in_tables':
            print('  ', json.dumps(finding))
    benign = ('float_artifact_in_tables', 'documented_correction',
              'conflict_resolved_in_dataset', 'conflict_refused_in_dataset')
    blocking = ([f for f in report['schedule_findings'] if f['kind'] not in benign]
                + [f for f in report['allowance_findings'] if f['kind'] not in benign])
    return 1 if blocking or any(f['kind'] in ('jurisdictions_missing', 'unexpected_jurisdictions')
                                for f in report['structural_findings']) else 0


if __name__ == '__main__':
    raise SystemExit(main())
