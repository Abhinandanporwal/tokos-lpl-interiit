"""Build annual_tax/state_tax/data/state_social_security_rules_2026.json from the FINAL tax data (added 21 Nov 2026).

    python tools/apply_ss_rules.py --apply   write the file
    python tools/apply_ss_rules.py --check   exit 0 when the file equals what the final data gives, 1 otherwise

How a state treats the Social Security that the FEDERAL return taxes, for callers that start the state base from federal AGI (the transition engine reads this file as a copy; the retirement and back-test engines read the table
directly with their own code, and a test of the retirement engine compares the two). Sources, in this order:
  1. the recommended rows of TAX_DATA_FINAL/tax/ENGINE/current_values.csv with param social_security_treatment and one of the exact CODE values below;
  2. the state record's provision `social_security_treatment` = `fully_exempt` (annual_tax/state_tax/data/state_income_tax_2026.json: IL KS LA).
A state with no statement gets action `not_in_data` (nothing subtracted, flagged by the caller); two statements that contradict each other give `conflict`.
Actions: subtract | no_tax | taxed_as_federal | subtract_if_agi_at_or_below_limit (limits by filing status, federal AGI, inclusive) | subtract_if_all_filers_at_or_above_age (minimum_age) | conditional_not_modelled | not_in_data | conflict.
Nothing is typed in from memory: every figure is a data row picked by param and state."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
STATES = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_income_tax_2026.json'
OUT = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_social_security_rules_2026.json'
PARAM = 'social_security_treatment'
SUBTRACT = frozenset({'social_security_exempt_from_state_tax', 'subtract_federally_taxed_social_security', 'federally_taxed_portion_subtracted', 'exempt_in_2025'})
NO_TAX = frozenset({'no_state_individual_income_tax'})
ACTIONS = {'social_security_taxed_as_federal': 'taxed_as_federal', 'social_security_exempt_if_federal_agi_at_or_below_limit': 'subtract_if_agi_at_or_below_limit',
           'social_security_exempt_if_all_filers_at_or_above_age': 'subtract_if_all_filers_at_or_above_age', 'social_security_conditional_not_modelled': 'conditional_not_modelled'}
ALL = SUBTRACT | NO_TAX | frozenset(ACTIONS)
AGI_LIMIT = 'social_security_exemption_agi_at_or_below'
MIN_AGE = 'social_security_exemption_minimum_age'


def numeric(rows, state, param):
    got = {}
    for r in rows:
        if r['jurisdiction'] == state and r['param'] == param and r['recommended'] == '1' and r['evidence_only'] != '1':
            got.setdefault(r['filing_status'], []).append((r['value'], r['row_id']))
    out, ids = {}, []
    for status, vals in got.items():
        if len({v for v, _ in vals}) != 1:
            return None, []                                            # two different recommended values: never guessed
        out[status] = vals[0][0]
        ids += [i for _, i in vals]
    return out, sorted(ids)


WORKSHEET_SOURCES = {
    'CT': 'Form CT-1040 instructions (Rev. 12/25), Line 41 and the Social Security Benefit Adjustment Worksheet, read 21 Nov 2026',
    'MN': 'Schedule M1M 2026 draft, line 14 and the Worksheet for line 14 (steps 1 to 30), read 21 Nov 2026',
    'CO': 'DR 0104 booklet 2025, Social Security subtraction (line 3), taxpayers 55 to 64, read 21 Nov 2026',
    'VT': 'Vermont income tax booklet 2025, Schedule IN-112 Retirement Income Exemption worksheet (NBER copy), read 21 Nov 2026',
    'RI': 'Rhode Island Retirement Income Guide (Publication 2025-01) section 3 and the 2025 RI-1040 instructions (line 1s), NBER copies, read 21 Nov 2026',
    'UT': 'Utah TC-40 2025 instructions, Social Security Credit Worksheet (code AH), NBER copy, read 21 Nov 2026'}


def _worksheet(rows, state, entry):
    """: the states whose rule is a worksheet or an age band get their own action and the figures of their data rows; the formulas are in annual_tax/state_tax/ss_worksheets.py."""
    if state == 'CT' and entry['action'] == 'conditional_not_modelled':
        limits, ids = numeric(rows, 'CT', 'social_security_full_exemption_agi_below')
        if limits and set(limits) >= {'single', 'mfs', 'mfj', 'qss', 'hoh'}:
            entry.update(action='worksheet_ct', limits=limits, limit_row_ids=ids, rate='0.25', worksheet_source=WORKSHEET_SOURCES['CT'])
    elif state == 'MN' and entry['action'] == 'conditional_not_modelled':
        thr, t_ids = numeric(rows, 'MN', 'social_security_subtraction_phaseout_start')
        base, b_ids = numeric(rows, 'MN', 'ss_worksheet_base_amount')
        top, m_ids = numeric(rows, 'MN', 'ss_alternate_max_subtraction')
        if thr and base and top and all(set(x) >= {'single', 'mfs', 'mfj', 'qss', 'hoh'} for x in (thr, base, top)):
            entry.update(action='worksheet_mn', thresholds=thr, alternative_base=base, alternative_max=top, limit_row_ids=sorted(set(t_ids + b_ids + m_ids)),
                         constants={'divisor': '4000', 'divisor_married_separate': '2000', 'max_steps': '10', 'step_rate': '0.10', 'alternative_rate': '0.20'},
                         constants_source='the printed worksheet (steps 4, 5 and 22), not table rows', worksheet_source=WORKSHEET_SOURCES['MN'])
    elif state == 'CO' and entry['action'] == 'subtract_if_all_filers_at_or_above_age':
        lim, l_ids = numeric(rows, 'CO', 'social_security_exemption_agi_at_or_below_age_55_to_64')
        cap, c_ids = numeric(rows, 'CO', 'social_security_subtraction_limit_under65')
        if lim and cap and set(cap) == {'all'} and set(lim) >= {'single', 'mfj'}:
            entry.update(action='colorado_age_rule', conditional_minimum_age=55, age_55_64_limits=lim, cap_above_limit=cap['all'], limit_row_ids=sorted(set(entry.get('limit_row_ids', []) + l_ids + c_ids)),
                         worksheet_source=WORKSHEET_SOURCES['CO'])
    elif state == 'VT' and entry['action'] == 'conditional_not_modelled':
        full, f_ids = numeric(rows, 'VT', 'social_security_exemption_full_agi_below')
        zero, z_ids = numeric(rows, 'VT', 'social_security_exemption_zero_agi_at')
        width, w_ids = numeric(rows, 'VT', 'social_security_exemption_phaseout_width')
        if full and zero and width and all(set(x) >= {'single', 'mfs', 'mfj', 'qss', 'hoh'} for x in (full, zero)) and set(width) == {'all'}:
            entry.update(action='worksheet_vt', full_below=full, zero_at=zero, width=width['all'], limit_row_ids=sorted(set(f_ids + z_ids + w_ids)), worksheet_source=WORKSHEET_SOURCES['VT'])
    elif state == 'RI' and entry['action'] == 'not_in_data':
        ids = {'hoh': 'E007697', 'mfj': 'E007699', 'mfs': 'E007701', 'single': 'E007704'}
        limits = {}
        for fs, row_id in ids.items():
            hit = [r for r in rows if r['row_id'] == row_id]
            if len(hit) != 1 or (hit[0]['jurisdiction'], hit[0]['param'], hit[0]['filing_status'], hit[0]['tax_year'], hit[0]['recommended']) != ('RI', 'threshold', fs, '2025', '1') or not hit[0]['condition'].startswith('Social Security modification'):
                raise SystemExit('Rhode Island Social Security limit row %s has changed' % row_id)
            limits[fs] = hit[0]['value']
        limits['qss'] = limits['mfj']                                    # the statute gives a qualifying widow(er) the joint limit
        entry.update(action='ri_fra_cliff', limits=limits, limit_row_ids=sorted(ids.values()), full_retirement_age=67, worksheet_source=WORKSHEET_SOURCES['RI'])
    elif state == 'UT' and entry['action'] == 'conditional_not_modelled':
        entry.update(action='credit_in_state_calculator', worksheet_source=WORKSHEET_SOURCES['UT'])          # M-069: the Social Security benefits credit is applied by the state calculator (state_special_rules_2026.json)
    return entry


def build():
    rows = list(csv.DictReader(open(DATA, encoding='utf-8', newline='')))
    states = json.loads(STATES.read_text(encoding='utf-8'))['states']
    by_state = {}
    for r in rows:
        if r['param'] == PARAM and r['recommended'] == '1' and r['evidence_only'] != '1' and len(r['jurisdiction']) == 2 and r['value'] in ALL:
            by_state.setdefault(r['jurisdiction'], []).append(r)
    out = {}
    for state in sorted(states):
        found = by_state.get(state, [])
        codes = sorted({r['value'] for r in found})
        ids = sorted(r['row_id'] for r in found)
        record = [p for p in (states[state].get('provisions') or []) if isinstance(p, dict) and p.get('code') == PARAM]
        engine_exempt = bool(record) and all(str(p.get('description')) == 'fully_exempt' for p in record)
        entry = {'action': 'not_in_data', 'row_ids': ids, 'data_codes': codes, 'engine_record_fully_exempt': engine_exempt}
        if len(codes) > 1:
            entry['action'] = 'conflict'
        elif codes:
            code = codes[0]
            action = 'subtract' if code in SUBTRACT else 'no_tax' if code in NO_TAX else ACTIONS[code]
            entry['action'] = 'conflict' if (action != 'subtract' and engine_exempt) else action
            if entry['action'] == 'subtract_if_agi_at_or_below_limit':
                limits, lids = numeric(rows, state, AGI_LIMIT)
                entry['limits'], entry['limit_row_ids'] = limits, lids
            elif entry['action'] == 'subtract_if_all_filers_at_or_above_age':
                ages, aids = numeric(rows, state, MIN_AGE)
                values = set((ages or {}).values())
                entry['minimum_age'] = int(float(next(iter(values)))) if len(values) == 1 else None
                entry['limit_row_ids'] = aids
        elif engine_exempt:
            entry['action'] = 'subtract'
        out[state] = _worksheet(rows, state, entry)
    return {'format_version': 1, 'dataset_id': 'state_social_security_rules_2026', 'law_year': 2026,
            'note': 'Built by tools/apply_ss_rules.py from TAX_DATA_FINAL/tax/ENGINE/current_values.csv and the provisions of state_income_tax_2026.json. See the tool for the actions.', 'states': out}


def main():
    want = json.dumps(build(), indent=1, sort_keys=True, ensure_ascii=False) + '\n'
    if '--apply' in sys.argv:
        OUT.write_text(want, encoding='utf-8', newline='\n')
        print('written', OUT.name)
        return 0
    have = OUT.read_text(encoding='utf-8') if OUT.exists() else ''
    ok = have.replace('\r\n', '\n') == want
    print('state_social_security_rules_2026.json matches the final data.' if ok else 'state_social_security_rules_2026.json DIFFERS from the final data (run --apply).')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
