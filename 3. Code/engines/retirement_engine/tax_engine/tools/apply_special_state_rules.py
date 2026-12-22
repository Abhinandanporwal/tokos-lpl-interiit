"""Build annual_tax/state_tax/data/state_special_rules_2026.json from the FINAL tax data (added 21 Nov 2026, tax engine, round M-069).

    python tools/apply_special_state_rules.py --apply   write the file
    python tools/apply_special_state_rules.py --check   exit 0 when the file equals what the final data gives, 1 otherwise

Alabama (sliding standard deduction, dependent exemption by Alabama AGI, federal income tax deduction) and Utah (taxpayer tax credit, Social Security, retirement and military credits; no deduction and no exemption against income) cannot be written in the one-slot records of
state_income_tax_2026.json. Every figure is a row of TAX_DATA_FINAL/tax/ENGINE/current_values.csv, found by state, parameter, filing status and tax year (the new rows E034370 and following) or by the id of an existing verified row; the file carries the row id, tier and tax
year of every figure. A row that is missing, doubled or changed stops the tool: nothing is typed in from memory.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
OUT = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_special_rules_2026.json'
_ROWS = None


def rows():
    global _ROWS
    if _ROWS is None:
        _ROWS = list(csv.DictReader(open(DATA, encoding='utf-8', newline='')))
    return _ROWS


def figure(r):
    return {'value': r['value'], 'row_id': r['row_id'], 'source_id': r['source_id'], 'tax_year': r['tax_year'], 'tier': r['tier'], 'unit': r['unit']}


def one(state, param, filing='all', year='2025'):
    hits = [r for r in rows() if r['jurisdiction'] == state and r['param'] == param and r['filing_status'] == filing and r['tax_year'] == year and r['recommended'] == '1' and r['evidence_only'] != '1']
    if len(hits) != 1:
        raise SystemExit('expected exactly one recommended row for %s %s %s %s, found %d' % (state, param, filing, year, len(hits)))
    return figure(hits[0])


def rid(state, row_id, param, year, filing=None):
    """a figure by the id of an EXISTING row (verified loop rows of earlier rounds): the row must still be the recommended row of that state, parameter, tax year and filing status"""
    hits = [r for r in rows() if r['row_id'] == row_id]
    if len(hits) != 1:
        raise SystemExit('row %s not found' % row_id)
    r = hits[0]
    if (r['jurisdiction'], r['param'], r['tax_year'], r['recommended'], r['evidence_only']) != (state, param, year, '1', '0') or (filing is not None and r['filing_status'] != filing):
        raise SystemExit('row %s is not the recommended %s %s %s %s any more' % (row_id, state, param, year, filing))
    return figure(r)


def ids_by_status(state, param, year, mapping):
    return {fs: rid(state, row_id, param, year, fs) for fs, row_id in mapping.items()}


def build():
    al_cols = {}
    for fs in ('single', 'mfj', 'mfs', 'hoh'):
        al_cols[fs] = {'maximum': one('AL', 'standard_deduction_chart_maximum', fs), 'floor': one('AL', 'standard_deduction_chart_floor', fs), 'flat_up_to_agi': one('AL', 'standard_deduction_chart_flat_up_to_agi', fs),
                       'agi_step': one('AL', 'standard_deduction_chart_agi_step', fs), 'reduction_per_step': one('AL', 'standard_deduction_chart_reduction_per_step', fs)}
    fed = one('AL', 'federal_income_tax_deduction')
    if fed['value'] != 'full_tax_after_credits_worksheet':
        raise SystemExit('Alabama federal income tax deduction row has changed')
    dep = [rid('AL', 'E000029', 'dependent_exemption_amount', '2025'), rid('AL', 'E000030', 'dependent_exemption_amount', '2025'), rid('AL', 'E000031', 'dependent_exemption_amount', '2025')]
    if [d['value'] for d in dep] != ['1000.0', '500.0', '300.0']:
        raise SystemExit('Alabama dependent exemption rows have changed')
    al = {'kind': 'alabama',
          'federal_income_tax_deduction': {'allowed': True, 'cap': None, 'evidence': fed,
                                           'reading': 'Form 40 line 12: the federal income tax of Form 1040 line 22 plus the net investment income tax, less the refundable credits; no cap is printed'},
          'standard_deduction': {'kind': 'chart_by_state_agi', 'by_status': al_cols, 'qss': one('AL', 'standard_deduction_chart_filing_status_qss', 'qss'),
                                 'reading': 'Form 40 page 9: the maximum up to the flat Alabama AGI, then one reduction per AGI step, never below the floor; four columns (joint, separate, head of family, single)'},
          'dependent_exemption_by_state_agi': [{'agi_not_over': '50000', 'amount': dep[0]['value'], 'row': dep[0]}, {'agi_not_over': '100000', 'amount': dep[1]['value'], 'row': dep[1]}, {'agi_not_over': None, 'amount': dep[2]['value'], 'row': dep[2]}]}
    ut = {'kind': 'utah', 'deduction_against_income': 'none', 'exemption_against_income': 'none',
          'taxpayer_credit': {'rate': rid('UT', 'E009026', 'tax_credit_rate', '2025'), 'phaseout_rate': rid('UT', 'E008997', 'phaseout_rate', '2025'),
                              'phaseout_base': ids_by_status('UT', 'phaseout_start', '2025', {'hoh': 'E009000', 'mfj': 'E009002', 'mfs': 'E009004', 'qss': 'E009006', 'single': 'E009008'}),
                              'dependent_exemption': rid('UT', 'E008992', 'dependent_exemption_amount', '2025')},
          'qualified_exempt_standard_deduction': ids_by_status('UT', 'standard_deduction', '2025', {'hoh': 'E009019', 'mfj': 'E009020', 'mfs': 'E009021', 'qss': 'E009022', 'single': 'E009023'}),
          'social_security_credit': {'rate': rid('UT', 'E034346', 'social_security_credit_percentage', '2025'), 'reduction_rate': rid('UT', 'E034347', 'social_security_credit_phaseout_percentage', '2025'),
                                    'income_threshold': ids_by_status('UT', 'social_security_credit_phaseout_start', '2025', {'mfs': 'E034348', 'mfj': 'E034349', 'single': 'E034350', 'hoh': 'E034351', 'qss': 'E034352'})},
          'retirement_credit': {'maximum_per_person': rid('UT', 'E009039', 'retirement_credit_max_per_person', '2025'), 'birth_year_not_after': one('UT', 'retirement_credit_birth_year_not_after'),
                                'reduction_rate': rid('UT', 'E009040', 'retirement_credit_phaseout_rate', '2025'),
                                'income_threshold': {**ids_by_status('UT', 'retirement_credit_phaseout_start', '2025', {'hoh': 'E009041', 'mfj': 'E009042', 'mfs': 'E009043', 'single': 'E009045'}),
                                                     'qss': rid('UT', 'E009044', 'retirement_credit_phaseout_start', '2021', 'qss')}},
          'military_retirement_credit': {'rate': rid('UT', 'E009038', 'military_retirement_credit_rate', '2025')},
          'reading': 'TC-40 2025: tax = the rate of the state record (4.5 percent) of the Utah taxable income; minus the taxpayer tax credit; minus the larger of the retirement credit and the Social Security plus military credits'}
    mi = {'kind': 'michigan', 'deduction_against_income': 'none', 'standard_deduction': one('MI', 'standard_deduction_none_by_law'), 'exemption_per_person': rid('MI', 'E004855', 'personal_exemption_amount', '2025'),
          'special_exemption': rid('MI', 'E004858', 'special_exemption_amount', '2025'), 'tax_rate': rid('MI', 'E004836', 'income_tax_rate', '2026'),
          'reading': 'MI-1040 2025: no standard deduction; 4.25 percent of (AGI + additions - subtractions - exemptions); exemptions = the exemption allowance per filer and dependent plus the special exemption per blind filer'}
    al['se_tax_deduction'] = one('AL', 'self_employment_tax_deduction_not_allowed')
    return {'format_version': 1, 'dataset_id': 'state_special_rules_2026', 'law_year': 2026,
            'note': 'Built by tools/apply_special_state_rules.py from TAX_DATA_FINAL/tax/ENGINE/current_values.csv. Every figure is a data row (row_id, source_id, tax_year, tier); all are tax year 2025 figures except the Utah retirement credit threshold of a qualifying surviving spouse (tax year 2021, the same 32,000 as head of household and joint), flagged by the callers.',
            'states': {'AL': al, 'MI': mi, 'UT': ut}}


def main():
    want = json.dumps(build(), indent=1, sort_keys=True, ensure_ascii=False) + '\n'
    if '--apply' in sys.argv:
        OUT.write_text(want, encoding='utf-8', newline='\n')
        print('written', OUT.name)
        return 0
    have = OUT.read_text(encoding='utf-8') if OUT.exists() else ''
    ok = have.replace('\r\n', '\n') == want
    print('state_special_rules_2026.json matches the final data.' if ok else 'state_special_rules_2026.json DIFFERS from the final data (run --apply).')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
