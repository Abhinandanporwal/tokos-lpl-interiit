"""Reconcile the state allowance amounts against the frozen `current_values.csv`.

`TAX_DATA_FINAL/tax/ENGINE/current_values.csv` is the merged view of the three
source streams, with one flag that matters more than any other: `recommended`.
A row that is **not** recommended because `superseded_by` names a better one is,
in the package's own words, never to be used. Where the engine's dataset carries
such a value it is carrying a number its own source has withdrawn.

This program finds those, and only those. Each difference is classified:

| Class | Meaning | Action |
|---|---|---|
| `agrees` | the dataset value is a recommended row | none |
| `superseded` | the dataset value matches **only** rows the package withdrew, and a recommended row exists | replaced (`--apply`) |
| `conformity_to_federal` | the package's own rows say the state's allowance *is* the federal one, and the dataset carries the federal 2026 amount while the package read the state's booklet a year earlier | kept, relabelled (`--apply`) |
| `newer_in_dataset` | the dataset value is not in the package but is a later tax year, typically a conformity figure the package read a year earlier | reported, not changed |
| `absent` | the package has no row for that jurisdiction, parameter and filing status | reported, not changed |
| `fill_candidate` | the dataset records no amount for a filing status the package does cover | filled (`--apply`), with its tax year recorded |

`newer_in_dataset` is the one class left alone: which law year governs is a
judgement, and where the dataset already holds a later figure than the package
read, overwriting it would walk the data backwards.

**Filling an empty cell carries a tax year with it.** The package's convention,
stated in its own limitations file, is "2026 where an official 2026 document
exists, otherwise the latest earlier year, flagged". Most of these cells are
2025 figures. Each one filled therefore writes a note naming the year and the
evidence, so a result that rests on an older-year allowance says so rather than
reading as a 2026 figure. The alternative -- refusing -- is not neutral: it
leaves whole jurisdictions and filing statuses with no answer at all when an
official figure exists.

    python -I tools/reconcile_current_values.py             # report
    python -I tools/reconcile_current_values.py --apply     # replace withdrawn values, fill empty cells
    python -I tools/reconcile_current_values.py --check     # fail if either is outstanding
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
TARGET = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_income_tax_2026.json'

#: dataset block -> the parameter names the package files the same fact under.
#: The loop and the tax team name things differently; these pairs are the ones
#: the package's crosswalk confirms, and no other name is matched.
GROUPS = {
    'standard_deduction': ('standard_deduction', 'state_standard_deduction'),
    'personal_exemption': ('personal_exemption', 'state_personal_exemption',
                           'personal_exemption_amount'),
}


FEDERAL_BUNDLE = ROOT / 'docs' / 'team2' / 'federal_2026_p2_06.json'
#: The sentence a state's own booklet uses when its allowance simply is the
#: federal one. Only a row the package itself carries this on can be treated as
#: conforming; it is never inferred from two numbers happening to match.
CONFORMITY_PHRASE = 'standard deduction are the same amounts'


def federal_standard_deduction():
    """The 2026 basic standard deduction, by filing status, from the engine's bundle."""
    bundle = json.loads(FEDERAL_BUNDLE.read_text(encoding='utf-8'))
    return {fact[2]: fact[4] for group in bundle['groups'] for fact in group['facts']
            if fact[0] == 'standard_deduction_basic' and fact[1] == 'FED'}


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def load_table():
    with TABLE.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    index = defaultdict(list)
    for row in rows:
        if row['evidence_only'] == '1':
            continue
        index[(row['jurisdiction'], row['param'], row['filing_status'])].append(row)
    return index


def rows_for(index, code, names, status):
    out = []
    for name in names:
        out += index[(code, name, status)]
    if out:
        return out
    for name in names:
        out += index[(code, name, 'all')]
    return out


def best_recommended(rows):
    """Lowest tier wins; within a tier the newest stated tax year wins."""
    recommended = [r for r in rows if r['recommended'] == '1']
    if not recommended:
        return None
    def rank(row):
        year = int(row['tax_year']) if row['tax_year'].isdigit() else 0
        return (int(row['tier']), -year)
    return sorted(recommended, key=rank)[0]


def amounts_of(state, block_name):
    if block_name == 'standard_deduction':
        block = state.get('standard_deduction') or {}
        return block, block.get('amounts')
    block = state.get('exemptions') or {}
    return block, block.get('personal')


#: Two shapes occur in which a figure that looks like a general allowance is
#: not one, and neither is caught by comparing amounts:
#:  * Michigan's only standard-deduction rows are the Tier 2 and Tier 3
#:    deductions, which a filer qualifies for by **birth year**. Taken as a
#:    general allowance they would hand every Michigan filer $20,000.
#:  * Utah's row is the federal standard deduction *as entered in the qualified
#:    exempt taxpayer worksheet* -- an input to Utah's taxpayer credit, not a
#:    deduction from income. Subtracting it would relieve the same income twice
#:    and in the wrong place.
RESTRICTIVE_CONDITION = ('born ', 'tier 2 ', 'tier 3 ', 'qualified exempt taxpayer')


def unrestricted(rows):
    """True when no row makes the allowance conditional on who the filer is."""
    return not any(marker in (r['condition'] or '').lower()
                   for r in rows for marker in RESTRICTIVE_CONDITION)


def single_amount(rows):
    """True when the recommended rows for one cell agree on one amount.

    Several rows mean a schedule, not an allowance. Nebraska's head-of-household
    figure runs 12,600 / 14,600 / 16,600 by the number of age and blindness
    boxes checked; Ohio's exemption steps down by modified adjusted gross
    income; Michigan's only rows are the Tier 2 and Tier 3 deductions a filer
    qualifies for by birth year, and North Carolina's separate-return figure is
    12,750 or zero depending on what the spouse does. Picking one row out of
    such a set would be choosing a taxpayer's circumstances for them.
    """
    values = {number(r['value']) for r in rows}
    return len(values) == 1 and None not in values


def provenance_of(index, code, names, amounts):
    """(tax_year, document_grade) of the package rows behind the amounts held.

    An allowance table must come from one reading of one document. Returns the
    set of provenances found, and whether every amount was traceable; an
    untraceable amount means the record got it somewhere this program cannot
    see, so nothing may be filled alongside it.
    """
    found, traceable, any_amount = set(), True, False
    for status, value in (amounts or {}).items():
        if value is None:
            continue
        any_amount = True
        target = number(value)
        matched = [r for r in rows_for(index, code, names, status)
                   if r['recommended'] == '1' and number(r['value']) == target]
        if not matched:
            traceable = False
            continue
        found.update((r['tax_year'], r['document_grade']) for r in matched)
    return found, traceable, any_amount


def classify(data, index):
    findings = []
    federal = federal_standard_deduction()
    for code, state in sorted(data['states'].items()):
        if not state['has_individual_income_tax']:
            continue
        for block_name, names in sorted(GROUPS.items()):
            block, amounts = amounts_of(state, block_name)
            if amounts is None:
                continue
            held, traceable, any_amount = provenance_of(index, code, names, amounts)
            for status, value in sorted(amounts.items()):
                rows = rows_for(index, code, names, status)
                recommended = best_recommended(rows)
                if value is None:
                    if recommended is None or number(recommended['value']) is None:
                        continue
                    # A per-return allowance already covers both spouses on a
                    # joint return, while the package states most exemptions per
                    # person. Taking a per-person figure into an mfj cell of a
                    # per-return record would halve it, so that one is reported
                    # rather than filled.
                    per_return = block.get('per_return', True) if block_name == 'personal_exemption' else True
                    candidate = (recommended['tax_year'], recommended['document_grade'])
                    reason = None
                    if block_name == 'personal_exemption' and per_return and status == 'mfj':
                        reason = ('the package states this allowance per person and this record '
                                  'states it per return')
                    elif not single_amount([r for r in rows if r['recommended'] == '1']):
                        reason = ('the package\'s rows for this cell are a schedule, not one '
                                  'allowance, so no single amount can be taken from them')
                    elif not unrestricted([r for r in rows if r['recommended'] == '1']):
                        reason = ('every row for this cell makes the allowance conditional on who '
                                  'the filer is, so it is not a general allowance')
                    elif any_amount and not traceable:
                        reason = ('the amounts this record already holds do not match any row of '
                                  'the package, so the figure that would join them cannot be '
                                  'shown to describe the same allowance')
                    elif any_amount and candidate not in held:
                        reason = ('the record\'s other amounts come from %s, and this figure comes '
                                  'from %s; one allowance table must come from one reading of one '
                                  'document, or an exemption worth 5,900 for one filer is worth '
                                  '5,800 for the next'
                                  % (' / '.join(sorted('%s %s' % pair for pair in held)),
                                     '%s %s' % candidate))
                    if reason:
                        findings.append({'kind': 'fill_needs_a_convention', 'state': code,
                                         'block': block_name, 'status': status, 'dataset': None,
                                         'package': recommended['value'], 'tier': recommended['tier'],
                                         'year': recommended['tax_year'], 'reason': reason})
                        continue
                    findings.append({'kind': 'fill_candidate', 'state': code, 'block': block_name,
                                     'status': status, 'dataset': None,
                                     'package': recommended['value'], 'tier': recommended['tier'],
                                     'year': recommended['tax_year'],
                                     'condition': recommended['condition'],
                                     'evidence_ref': recommended['evidence_ref'],
                                     'source_id': recommended['source_id']})
                    continue
                if not rows:
                    findings.append({'kind': 'absent', 'state': code, 'block': block_name,
                                     'status': status, 'dataset': value, 'package': None,
                                     'tier': None, 'year': None})
                    continue
                target = number(value)
                matched = [r for r in rows if number(r['value']) == target]
                if any(r['recommended'] == '1' for r in matched):
                    findings.append({'kind': 'agrees', 'state': code, 'block': block_name,
                                     'status': status, 'dataset': value, 'package': value,
                                     'tier': None, 'year': None})
                elif (matched and recommended is not None and block_name == 'standard_deduction'
                      and CONFORMITY_PHRASE in (recommended['caveat'] or '').lower()
                      and number(federal.get(status)) == target):
                    # The state's own booklet says its allowance is the federal
                    # one. The package read that booklet a year before the law
                    # year, so its figure is the older federal amount; the
                    # dataset's is this year's. Conformity, not a stale value.
                    findings.append({'kind': 'conformity_to_federal', 'state': code,
                                     'block': block_name, 'status': status, 'dataset': value,
                                     'package': recommended['value'], 'tier': recommended['tier'],
                                     'year': recommended['tax_year'],
                                     'caveat': recommended['caveat'],
                                     'evidence_ref': recommended['evidence_ref'],
                                     'source_id': recommended['source_id']})
                elif matched and recommended is not None:
                    findings.append({'kind': 'superseded', 'state': code, 'block': block_name,
                                     'status': status, 'dataset': value,
                                     'package': recommended['value'], 'tier': recommended['tier'],
                                     'year': recommended['tax_year'],
                                     'superseded_by': matched[0]['superseded_by'],
                                     'withdrawn_tier': matched[0]['tier'],
                                     'source_id': recommended['source_id'],
                                     'evidence_ref': recommended['evidence_ref']})
                else:
                    findings.append({'kind': 'newer_in_dataset', 'state': code, 'block': block_name,
                                     'status': status, 'dataset': value,
                                     'package': recommended['value'] if recommended else None,
                                     'tier': recommended['tier'] if recommended else None,
                                     'year': recommended['tax_year'] if recommended else None})
    return findings


def decimal_string(value):
    """Keep the dataset's unpadded Decimal-string convention."""
    text = str(value)
    if text.endswith('.0'):
        text = text[:-2]
    return text


def note_once(state, prefix, note):
    """Replace any earlier note this program wrote for the same cell."""
    notes = [n for n in state.get('unverified') or [] if not n.startswith(prefix)]
    notes.append(note)
    state['unverified'] = notes


def apply(data, findings):
    changes = []
    for item in findings:
        if item['kind'] == 'conformity_to_federal':
            state = data['states'][item['state']]
            prefix = '%s %s: conformity' % (item['block'], item['status'])
            note_once(state, prefix,
                      '%s to the federal amount: the state\'s own booklet says the two are the same '
                      '("%s"), so the figure applied here is the federal %s of the engine\'s 2026 '
                      'bundle. TAX_DATA_FINAL read that booklet for tax year %s and carries %s. '
                      'If the state decoupled for 2026 this overstates the deduction.'
                      % (prefix, CONFORMITY_PHRASE, item['dataset'], item['year'], item['package']))
            changes.append('%s.%s.%s kept %s, relabelled as federal conformity'
                           % (item['state'], item['block'], item['status'], item['dataset']))
            continue
        if item['kind'] == 'fill_candidate':
            state = data['states'][item['state']]
            block, amounts = amounts_of(state, item['block'])
            filled = decimal_string(item['package'])
            amounts[item['status']] = filled
            prefix = '%s %s: filled from' % (item['block'], item['status'])
            current = item['year'] == '2026'
            note_once(state, prefix,
                      '%s TAX_DATA_FINAL with the official value %s of tax year %s (tier %s, %s).%s'
                      % (prefix, filled, item['year'], item['tier'],
                         item['evidence_ref'] or item['source_id'],
                         '' if current else ' No 2026 figure was found, so an answer that uses '
                                            'this allowance is not 2026 law; the year travels with '
                                            'the result.'))
            changes.append('%s.%s.%s (empty) -> %s [tax year %s]'
                           % (item['state'], item['block'], item['status'], filled, item['year']))
            continue
        if item['kind'] != 'superseded':
            continue
        state = data['states'][item['state']]
        block, amounts = amounts_of(state, item['block'])
        replacement = decimal_string(item['package'])
        amounts[item['status']] = replacement
        note = ('%s %s: the project tables carried %s, which TAX_DATA_FINAL withdraws '
                '(tier %s, superseded by %s); replaced with the recommended official value '
                '%s of tax year %s (tier %s, %s)'
                % (item['block'], item['status'], item['dataset'], item['withdrawn_tier'],
                   item['superseded_by'] or 'a better row', replacement, item['year'],
                   item['tier'], item['evidence_ref'] or item['source_id']))
        note_once(state, '%s %s: the project tables carried' % (item['block'], item['status']), note)
        changes.append('%s.%s.%s %s -> %s' % (item['state'], item['block'], item['status'],
                                              item['dataset'], replacement))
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
    parser.add_argument('--apply', action='store_true', help='replace withdrawn values')
    parser.add_argument('--check', action='store_true',
                        help='exit non-zero if any withdrawn value is still in the dataset')
    args = parser.parse_args(argv)

    if not TABLE.is_file():
        raise SystemExit('the frozen tax package is not present at ' + str(TABLE))
    data = json.loads(TARGET.read_text(encoding='utf-8'))
    findings = classify(data, load_table())
    counts = defaultdict(int)
    for item in findings:
        counts[item['kind']] += 1
    print('agrees %d | superseded %d | conformity_to_federal %d | newer_in_dataset %d | '
          'absent %d | fill_candidate %d | fill_needs_a_convention %d'
          % (counts['agrees'], counts['superseded'], counts['conformity_to_federal'],
             counts['newer_in_dataset'], counts['absent'], counts['fill_candidate'],
             counts['fill_needs_a_convention']))

    for kind in ('superseded', 'conformity_to_federal', 'newer_in_dataset',
                 'fill_needs_a_convention', 'fill_candidate'):
        chosen = [f for f in findings if f['kind'] == kind]
        if not chosen:
            continue
        print('\n%s (%d):' % (kind.upper(), len(chosen)))
        for item in chosen:
            print('  %-3s %-19s %-7s dataset=%-10s package=%-10s tier=%-4s year=%s'
                  % (item['state'], item['block'], item['status'], item['dataset'],
                     item['package'], item['tier'], item['year']))

    if args.check:
        return 1 if counts['superseded'] or counts['fill_candidate'] else 0
    if args.apply:
        changes = apply(data, findings)
        if changes:
            write_lf(TARGET, json.dumps(data, indent=1, sort_keys=False) + '\n')
        print('\nApplied %d replacement%s.' % (len(changes), '' if len(changes) == 1 else 's'))
        for line in changes:
            print('  ' + line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
