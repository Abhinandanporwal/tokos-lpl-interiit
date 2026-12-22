"""Derive each jurisdiction's income-tax base rule from the frozen tax package.

Until this ran, `state_income_tax_2026.json` carried `"starting_point":
"federal_agi"` for every taxing jurisdiction with the note *"Starting point is
not stated per state in the project tables"* (see
`tools/build_state_rules_from_tables.py`). It was a uniform placeholder, not a
finding: eleven jurisdictions do not start from federal AGI, and four of those
start from federal **taxable** income, which already contains the federal
standard deduction. Subtracting a conformity-derived state "standard deduction"
on top of that figure deducts the same allowance twice.

`TAX_DATA_FINAL` (version stamp 2026-11-15) states the rule per jurisdiction in
topic ST-13. This program reads it and writes, for every jurisdiction:

  * `starting_point`      -- the sourced token, replacing the placeholder
  * `base_rule`           -- the six ST-13 elements with tier, basis, audited
                             cell status, note and resolved source documents
  * `standard_deduction.already_included_in_starting_point`
                          -- true only where the starting point is federal
                             taxable income *and* every state deduction amount
                             the dataset carries is federal-conformity derived
                             (`document_grade = derived`) rather than the
                             state's own published allowance

Nothing is invented here and no amount is changed: every value written is a
token, tier or label read out of the frozen package. Run from the engine root:

    python -I tools/apply_base_rules.py            # rewrite the dataset
    python -I tools/apply_base_rules.py --check    # fail if it is out of date
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'TAX_DATA_FINAL'
ENGINE_TABLES = PACKAGE / 'tax' / 'ENGINE'
TARGET = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_income_tax_2026.json'

PACKAGE_VERSION = '2026-11-15'
TOPIC = 'ST-13'
# The package writes one base-rule row per element; the dataset names them for
# what they are rather than by the matrix's column abbreviations.
ELEMENTS = {
    'state_taxable_income_starting_point': 'starting_point',
    'state_additions_to_starting_point': 'additions',
    'state_subtractions_from_starting_point': 'subtractions',
    'other_state_credit_method': 'other_state_credit',
    'part_year_nonresident_income_scope': 'part_year_income_scope',
    'part_year_nonresident_tax_method': 'part_year_tax_method',
}
MATRIX_COLUMN = {'starting_point': 'START', 'additions': 'ADD', 'subtractions': 'SUB',
                 'other_state_credit': 'CREDIT', 'part_year_income_scope': 'PART',
                 'part_year_tax_method': 'PART'}
NO_INCOME_TAX_TOKEN = 'none_no_broad_based_state_income_tax'
# Topic ST-13 was read from 2025 documents; no 2026 edition was published.
VERIFIED_TAX_YEAR = 2025
DEDUCTION_PARAMS = ('standard_deduction', 'state_standard_deduction')
# `tier` 11 is the package's "ASSUMED" rank: the state's own document for the
# cell was not read and the method seen in other states was applied.
ASSUMED_TIER = 11

PLACEHOLDER_NOTE = 'starting_point: not stated in the project tables'
# The same placeholder sentence opens the prose note of 36 jurisdictions. It
# contradicts the sourced token once ST-13 is applied, so it is replaced rather
# than left to be read as the current finding.
PLACEHOLDER_SENTENCE = ('Starting point is not stated per state in the project tables; federal AGI '
                        'is recorded as the contract the caller must supply and is listed as '
                        'unverified for this state. ')


def starting_point_sentence(cell):
    where = ('read from the state\'s own document' if cell['basis'] == 'verified'
             else 'ASSUMED: the state\'s own document for this cell was not read')
    return ('Starting point "%s" comes from topic ST-13 of TAX_DATA_FINAL %s (%s, tier %d). '
            % (cell['token'], PACKAGE_VERSION, where, cell['tier']))


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def load_package():
    """Return (method rows, matrix by state, quote rows, document url map)."""
    methods = read_csv(ENGINE_TABLES / 'base_rule_method_map.csv')
    matrix = {row['state']: row for row in read_csv(ENGINE_TABLES / 'state_base_rules_matrix.csv')}
    quotes = read_csv(ENGINE_TABLES / 'state_base_rules.csv')
    urls = {row['document_path_in_working_tree']: row['url']
            for row in read_csv(ENGINE_TABLES / 'source_register_documents.csv') if row['url']}
    return methods, matrix, quotes, urls


def documents_for(quotes, urls, state, column):
    """Resolved source documents behind one audited matrix cell, deduplicated."""
    found = []
    for row in quotes:
        if row.get('state') != state or row.get('element') != column:
            continue
        url = urls.get(row.get('document', ''))
        if url and url not in found:
            found.append(url)
    return found


def build_base_rules(methods, matrix, quotes, urls, jurisdictions):
    """One `base_rule` record per jurisdiction, taxing or not."""
    by_state: dict[str, dict] = {}
    for row in methods:
        name = ELEMENTS.get(row['param'])
        if name is None:
            raise SystemExit('unknown ST-13 parameter in the package: ' + row['param'])
        tier = int(row['tier'])
        column = MATRIX_COLUMN[name]
        by_state.setdefault(row['jurisdiction'], {})[name] = {
            'token': row['value'],
            'tier': tier,
            'basis': row['basis'],
            'audited_cell_status': row['audited_cell_status'],
            'note': row['note'],
            'documents': documents_for(quotes, urls, row['jurisdiction'], column),
        }

    records = {}
    for code in jurisdictions:
        elements = by_state.get(code)
        if elements is None:
            # The nine jurisdictions with no broad-based income tax carry a
            # single start row in the package instead of a method set. The
            # matrix must agree before the dataset repeats the finding.
            cell = (matrix.get(code) or {}).get('START', '')
            if cell != 'NO INCOME TAX':
                raise SystemExit(code + ' has no ST-13 method rows and the matrix does not say NO INCOME TAX')
            records[code] = {
                'topic': TOPIC, 'source_package': 'TAX_DATA_FINAL ' + PACKAGE_VERSION,
                'source_file': 'TAX_DATA_FINAL/tax/ENGINE/base_rule_method_map.csv',
                'tax_year': None, 'has_assumed_elements': False,
                'elements': {'starting_point': {
                    'token': NO_INCOME_TAX_TOKEN, 'tier': 5, 'basis': 'derived',
                    'audited_cell_status': cell,
                    'note': 'No broad-based individual income tax; this does not state the '
                            'treatment of a separate tax on gains or on interest and dividends.',
                    'documents': []}}}
            continue
        if set(elements) != set(ELEMENTS.values()):
            raise SystemExit(code + ' is missing ST-13 elements: '
                             + ', '.join(sorted(set(ELEMENTS.values()) - set(elements))))
        assumed = any(e['tier'] >= ASSUMED_TIER for e in elements.values())
        records[code] = {
            'topic': TOPIC, 'source_package': 'TAX_DATA_FINAL ' + PACKAGE_VERSION,
            'source_file': 'TAX_DATA_FINAL/tax/ENGINE/base_rule_method_map.csv',
            # An assumed cell carries no document and therefore no year; the
            # verified cells all come from the same 2025 reading.
            'tax_year': VERIFIED_TAX_YEAR,
            'has_assumed_elements': assumed,
            'elements': {name: elements[name] for name in sorted(elements)}}
    return records


def deduction_grades(values, code, amounts):
    """Grades of the frozen rows that match the amounts this dataset carries.

    A state may publish its own allowance (South Carolina's SCIAD, tier 1) or
    may simply conform to the federal figure (Colorado, North Dakota and Iowa,
    `document_grade = derived`). Only the second is the same allowance the
    federal taxable-income starting point already contains.
    """
    grades = set()
    unmatched = []
    for status, amount in amounts.items():
        if amount is None:
            continue
        target = float(amount)
        matched = [row for row in values
                   if row['jurisdiction'] == code and row['param'] in DEDUCTION_PARAMS
                   and row['recommended'] == '1' and row['filing_status'] == status
                   and row['value'] and float(row['value']) == target]
        if not matched:
            unmatched.append(status)
            continue
        grades.update(row['document_grade'] for row in matched)
    return grades, unmatched


def apply(data, records, values):
    """Write the derived rules into the loaded dataset. Returns a change log."""
    changes = []
    for code, state in sorted(data['states'].items()):
        record = records[code]
        if state.get('base_rule') != record:
            changes.append(code + '.base_rule')
        state['base_rule'] = record
        token = record['elements']['starting_point']['token']

        if not state['has_individual_income_tax']:
            # The loader refuses a starting point on a jurisdiction that levies
            # no income tax; the token stays inside `base_rule` where it reads
            # as the finding it is.
            if state.get('starting_point') is not None:
                changes.append(code + '.starting_point -> null')
                state['starting_point'] = None
            continue

        if state.get('starting_point') != token:
            changes.append('%s.starting_point %s -> %s' % (code, state.get('starting_point'), token))
            state['starting_point'] = token

        deduction = state.get('standard_deduction') or {}
        previous = deduction.get('already_included_in_starting_point', False)
        included = False
        if token == 'federal_taxable_income' and deduction.get('model') != 'none':
            grades, unmatched = deduction_grades(values, code, deduction.get('amounts') or {})
            included = bool(grades) and grades == {'derived'} and not unmatched
        if deduction:
            if included:
                deduction['already_included_in_starting_point'] = True
            else:
                deduction.pop('already_included_in_starting_point', None)
        if previous != included:
            changes.append('%s.standard_deduction.already_included_in_starting_point -> %s'
                           % (code, included))

        # The placeholder note is now answered by a sourced token, and an
        # assumed cell is a different shortfall that must be stated instead.
        # Other notes belong to other programs (tools/reconcile_current_values.py
        # writes some), so they keep their text *and their position*: rewriting
        # the list wholesale would make the two tools undo each other and each
        # report the other's output as drift.
        existing = list(state.get('unverified') or [])
        assumed = sorted(name for name, cell in record['elements'].items()
                         if cell['tier'] >= ASSUMED_TIER)
        marker = ('base rule (ST-13): assumed, the state\'s own document was not read, for '
                  + ', '.join(assumed)) if assumed else None
        unverified = []
        placed = False
        for note in existing:
            if note == PLACEHOLDER_NOTE:
                continue
            if note.startswith('base rule (ST-13): assumed'):
                if marker and not placed:
                    unverified.append(marker)
                    placed = True
                continue
            unverified.append(note)
        if marker and not placed:
            unverified.append(marker)
        if unverified != existing:
            changes.append(code + '.unverified')
            state['unverified'] = unverified

        notes = state.get('notes') or ''
        replacement = starting_point_sentence(record['elements']['starting_point'])
        if PLACEHOLDER_SENTENCE in notes:
            notes = notes.replace(PLACEHOLDER_SENTENCE, replacement)
        elif replacement not in notes:
            notes = replacement + notes
        if notes != (state.get('notes') or ''):
            changes.append(code + '.notes')
            state['notes'] = notes
    return changes



def write_lf(path, text):
    """Write with LF endings whatever the platform.

    `state_income_tax_2026.json` is hashed to produce `ruleset_id`, and the
    engine's `.gitattributes` stores it with LF. Letting the platform choose
    would make the same content hash differently on Windows and Linux.
    """
    with open(path, 'w', encoding='utf-8', newline='\n') as stream:
        stream.write(text)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true',
                        help='report whether the dataset already matches the package; write nothing')
    args = parser.parse_args(argv)

    if not ENGINE_TABLES.is_dir():
        raise SystemExit('the frozen tax package is not present at ' + str(PACKAGE))
    methods, matrix, quotes, urls = load_package()
    values = read_csv(ENGINE_TABLES / 'current_values.csv')
    original = TARGET.read_text(encoding='utf-8')
    data = json.loads(original)
    records = build_base_rules(methods, matrix, quotes, urls, sorted(data['states']))
    changes = apply(data, records, values)
    # Match tools/build_state_rules.py byte for byte so the two writers cannot
    # fight over formatting and show a whole-file diff on every run.
    rendered = json.dumps(data, indent=1, sort_keys=False) + '\n'

    if args.check:
        if rendered != original:
            print('state_income_tax_2026.json is out of date with TAX_DATA_FINAL:')
            for line in changes[:40]:
                print('  ' + line)
            return 1
        print('state_income_tax_2026.json matches the frozen ST-13 base rules.')
        return 0
    write_lf(TARGET, rendered)
    print('Wrote %s (%d change%s).' % (TARGET.name, len(changes), '' if len(changes) == 1 else 's'))
    for line in changes:
        print('  ' + line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
