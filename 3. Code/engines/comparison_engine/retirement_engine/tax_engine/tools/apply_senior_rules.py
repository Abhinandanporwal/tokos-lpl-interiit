"""Build annual_tax/state_tax/data/state_senior_rules_2026.json from the FINAL tax data (added 18 Nov 2026).

    python tools/apply_senior_rules.py --apply   write the file
    python tools/apply_senior_rules.py --check   exit 0 when the file equals what the final data gives, 1 otherwise

The seven states whose age-65 (or blindness) allowance does not fit the one-slot "additional amount per box" model of the state records (AZ MT NM OH SC WV KY) get a small RULE each, in a file of their own. EVERY figure is a row of
TAX_DATA_FINAL/tax/ENGINE/current_values.csv picked by its row id and checked by state, parameter name and tax year; the file carries the row id, source id, tax year and tier of every figure. Nothing is typed in from memory: a row that
is missing or has changed stops the tool. The rule SHAPES (what the figure multiplies, what it reduces) are the code's reading of each row's own description, quoted in `reading`.
"""
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
OUT = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_senior_rules_2026.json'

# state -> (parameter name, row id, tax year as the row states it)
SINGLE = {
    'AZ_age65': ('AZ', 'exemption_age65_amount', 'E000269', '2025'),
    'AZ_blind': ('AZ', 'exemption_blind_amount', 'E000271', '2025'),
    'MT_age65': ('MT', 'age65_subtraction', 'E005500', '2025'),
    'OH_credit': ('OH', 'senior_citizen_credit_amount', 'E007017', '2025'),
    'OH_limit': ('OH', 'retirement_and_senior_credit_magi_limit', 'E006991', '2025'),
    'SC_age65': ('SC', 'age65_deduction', 'E008835', '2025'),
    'WV_age65': ('WV', 'senior_citizen_deduction_cap', 'E009923', '2024'),
    'KY_credit': ('KY', 'credit_amount_age65', 'E004063', 'undated'),
}
NM_PARAM = 'age65_or_blind_exemption_amount'
NONE_BY_LAW = {'CT': 'E034343', 'NC': 'E034342', 'NY': 'E034344', 'PA': 'E034353', 'AL': 'E034354', 'LA': 'E034355', 'RI': 'E034356'}      # state -> row id of param age65_or_blind_allowance_in_income_tax (21 Nov 2026)
NM_COLUMNS = {'single': 'Single column', 'mfs': 'Married Filing Separately column', 'mfj': 'Married Filing Jointly, Head of Household, Surviving Spouse column',
              'hoh': 'Married Filing Jointly, Head of Household, Surviving Spouse column', 'qss': 'Married Filing Jointly, Head of Household, Surviving Spouse column'}


def pick(rows, state, param, row_id, year):
    hits = [r for r in rows if r['row_id'] == row_id]
    if len(hits) != 1:
        raise SystemExit('row %s not found' % row_id)
    r = hits[0]
    if (r['jurisdiction'], r['param'], r['tax_year'], r['recommended']) != (state, param, year, '1') or r['evidence_only'] == '1':
        raise SystemExit('row %s is not %s %s %s (recommended) any more: %s' % (row_id, state, param, year, (r['jurisdiction'], r['param'], r['tax_year'], r['recommended'])))
    return {'value': r['value'], 'row_id': r['row_id'], 'source_id': r['source_id'], 'tax_year': r['tax_year'], 'tier': r['tier'], 'unit': r['unit'], 'condition': r['condition'][:160]}


def build():
    rows = list(csv.DictReader(open(DATA, encoding='utf-8', newline='')))
    one = {k: pick(rows, *v) for k, v in SINGLE.items()}
    nm_bands = {}
    nm_rows = [r for r in rows if r['jurisdiction'] == 'NM' and r['param'] == NM_PARAM and r['recommended'] == '1' and r['evidence_only'] != '1' and r['tax_year'] == '2025']
    for status, column in NM_COLUMNS.items():
        table = []
        for r in nm_rows:
            if r['filing_status'] != status or not r['condition'].startswith(column):
                continue
            m = re.search(r'not over ([\d,]+)', r['condition'])
            upper = int(m.group(1).replace(',', '')) if m else None
            table.append((upper, r))
        table.sort(key=lambda x: (x[0] is None, x[0] or 0))
        if len(table) != 9 or table[-1][0] is not None or any(x[0] is None for x in table[:-1]):
            raise SystemExit('New Mexico %s: expected 8 bounded bands and one open band, got %d' % (status, len(table)))
        nm_bands[status] = [{'federal_agi_not_over': None if u is None else str(u), 'amount_per_person': r['value'], 'row_id': r['row_id'], 'source_id': r['source_id']} for u, r in table]
    states = {
        'AZ': {'kind': 'separate_amounts', 'effect': 'base_reduction', 'needs_split': True,
               'age65_amount': one['AZ_age65'], 'blind_amount': one['AZ_blind'],
               'reading': 'Form 140 lines 38 and 39: an exemption from Arizona AGI of the age-65 amount for each person aged 65 and the blind amount for each blind person (a person who is both gets both)'},
        'MT': {'kind': 'age_amount', 'effect': 'base_reduction', 'needs_split': True, 'age65_amount': one['MT_age65'], 'blindness': 'no_amount_in_data',
               'reading': 'a subtraction per taxpayer aged 65 or older (the table label is "65 and over exemption"); the data holds no blindness amount'},
        'NM': {'kind': 'banded_by_federal_agi', 'effect': 'base_reduction', 'needs_split': False, 'income_basis': 'federal_agi', 'bands': nm_bands,
               'reading': 'one deduction per person aged 65 or older OR blind (a person who is both still gets one), by federal AGI band and filing-status column; above the last band nothing'},
        'OH': {'kind': 'credit_per_return_with_limit', 'effect': 'credit', 'needs_split': True, 'credit': one['OH_credit'], 'magi_limit': one['OH_limit'], 'income_basis': 'state_agi_less_exemptions', 'blindness': 'no_amount_in_data',
               'reading': 'a credit per return when a filer is 65 or older at year end and modified AGI less exemptions is not over the limit; modified AGI is taken as the state income base (the engine holds no other)'},
        'SC': {'kind': 'age_amount_reduced_by_retirement_deduction', 'effect': 'base_reduction', 'needs_split': True, 'age65_amount': one['SC_age65'], 'blindness': 'no_amount_in_data',
               'reading': 'a deduction per taxpayer aged 65 or older, REDUCED by the retirement-income deductions the same taxpayer claims (IRA, military): the two together never exceed the amount'},
        'WV': {'kind': 'age_amount_capped_by_income', 'effect': 'base_reduction', 'needs_split': True, 'age65_amount': one['WV_age65'], 'blindness': 'no_amount_in_data',
               'reading': 'a deduction of up to the cap per taxpayer aged 65 or older (or certified disabled), never more than the income there is to deduct from; the cap year is 2024'},
        'KY': {'kind': 'credit_per_person', 'effect': 'credit', 'needs_split': True, 'credit': one['KY_credit'], 'blindness': 'no_amount_in_data',
               'reading': 'a credit per individual aged 65 or older reported on the return; the page is undated (captured 2025)'},
    }
    # 21 Nov 2026: Massachusetts grants separate exemptions, 1,700 for each person aged 65 or older and 2,200 for each legally blind person (rows of 2025; the 700 of 2024 is superseded)
    ma_age, ma_blind = pick(rows, 'MA', 'additional_exemption_age65', 'E004261', '2025'), pick(rows, 'MA', 'additional_exemption_blind', 'E004263', '2025')
    states['MA'] = {'kind': 'separate_amounts', 'effect': 'base_reduction', 'needs_split': True, 'age65_amount': ma_age, 'blind_amount': ma_blind,
                    'reading': 'Form 1 lines 2c and 2d: an exemption of 1,700 for each person aged 65 or older before 1 January 2026 and of 2,200 for each legally blind taxpayer or spouse (a person who is both gets both)'}
    # 21 Nov 2026 (M-068): Hawaii: an additional exemption of 1,144 for each taxpayer or spouse aged 65 or over (row E034357, derived from the 2025 N-11 instructions)
    hi_age = pick(rows, 'HI', 'age65_only_additional_exemption', 'E034357', '2025')
    states['HI'] = {'kind': 'age_amount', 'effect': 'base_reduction', 'needs_split': True, 'age65_amount': hi_age, 'blindness': 'no_amount_in_data',
                    'reading': 'an additional exemption of 1,144 for each taxpayer or spouse aged 65 or over (Form N-11 line 6a and 6b ovals); a blind, deaf or totally disabled person may take the 7,000 disability exemption instead: not modelled'}
    # 21 Nov 2026 (M-068): Arkansas: a personal tax credit of 29 for each taxpayer or spouse aged 65 or older (line 7A box; the 2025 figure); not available to a filer who claims the retirement income exemption on line 18 (the row says so)
    ar_credit = pick(rows, 'AR', 'personal_tax_credit_amount', 'E000131', '2025')
    states['AR'] = {'kind': 'credit_per_person', 'effect': 'credit', 'needs_split': True, 'credit': ar_credit, 'blindness': 'no_amount_in_data', 'unless_retirement_claimed': True,
                    'reading': 'a personal tax credit of 29 per taxpayer or spouse aged 65 or older (Form AR1000F line 7A box); the extra credit is not available when the retirement income exemption is claimed on line 18; blindness has the same 29 but is not passed'}
    # 21 Nov 2026: states whose income tax has NO age-65 or blindness allowance by law (a claim is accepted and adds nothing); each is a data row quoting the official document
    for state, row_id in NONE_BY_LAW.items():
        evidence = pick(rows, state, 'age65_or_blind_allowance_in_income_tax', row_id, '2025')
        if evidence['value'] != 'none_by_law':
            raise SystemExit('row %s does not say none_by_law' % row_id)
        states[state] = {'kind': 'none_by_law', 'effect': 'none', 'needs_split': False, 'evidence': evidence,
                         'reading': 'the state income tax grants no additional allowance, deduction, exemption or credit for age 65 or older or for blindness (the official instructions of tax year 2025)'}
    return {'format_version': 1, 'dataset_id': 'state_senior_rules_2026', 'law_year': 2026,
            'note': 'Built by tools/apply_senior_rules.py from TAX_DATA_FINAL/tax/ENGINE/current_values.csv. Every figure is a data row (row_id, source_id, tax_year, tier). The year of each figure is NOT 2026 law where it says so.',
            'states': states}


def main():
    want = json.dumps(build(), indent=1, sort_keys=True, ensure_ascii=False) + '\n'
    if '--apply' in sys.argv:
        OUT.write_text(want, encoding='utf-8', newline='\n')
        print('written', OUT.name)
        return 0
    have = OUT.read_text(encoding='utf-8') if OUT.exists() else ''
    ok = have.replace('\r\n', '\n') == want
    print('state_senior_rules_2026.json matches the final data.' if ok else 'state_senior_rules_2026.json DIFFERS from the final data (run --apply).')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
