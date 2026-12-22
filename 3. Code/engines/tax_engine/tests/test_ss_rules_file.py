"""state_social_security_rules_2026.json (21 Nov 2026): how each state treats the Social Security that the federal return taxes, built from the final data by tools/apply_ss_rules.py.
The file equals what the final data gives; the expected actions of the states are worked from the rows of 20 and 21 Nov 2026."""
from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_social_security_rules_2026.json'


def tool():
    spec = importlib.util.spec_from_file_location('apply_ss_rules', ROOT / 'tools' / 'apply_ss_rules.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.states = json.loads(FILE.read_text(encoding='utf-8'))['states']

    def test_the_file_equals_what_the_final_data_gives(self):
        want = json.dumps(tool().build(), indent=1, sort_keys=True, ensure_ascii=False) + '\n'
        self.assertEqual(FILE.read_text(encoding='utf-8').replace('\r\n', '\n'), want)

    def test_every_jurisdiction_has_an_entry_and_none_is_a_conflict(self):
        self.assertEqual(len(self.states), 51)
        self.assertEqual([s for s, v in self.states.items() if v['action'] == 'conflict'], [])

    def test_the_actions_of_the_states(self):
        def of(action):
            return sorted(s for s, v in self.states.items() if v['action'] == action)
        self.assertEqual(of('no_tax'), ['AK', 'FL', 'NH', 'NV', 'SD', 'TN', 'TX', 'WA', 'WY'])
        self.assertEqual(of('taxed_as_federal'), ['MT'])
        self.assertEqual(of('subtract_if_agi_at_or_below_limit'), ['NM'])
        self.assertEqual(of('colorado_age_rule'), ['CO'])
        self.assertEqual(of('conditional_not_modelled'), [])                          # M-069: Utah's credit is applied by the state calculator
        self.assertEqual(of('credit_in_state_calculator'), ['UT'])
        self.assertEqual(of('worksheet_ct'), ['CT'])
        self.assertEqual(of('worksheet_mn'), ['MN'])
        self.assertEqual(of('not_in_data'), [])
        self.assertEqual(of('ri_fra_cliff'), ['RI'])                                  # M-069: Rhode Island's full-retirement-age rule
        self.assertEqual(of('worksheet_vt'), ['VT'])                                  # M-068: the Vermont worksheet
        self.assertEqual(len(of('subtract')), 34)                         # 33 in the table and Kansas from the state record

    def test_new_mexico_and_colorado_carry_their_figures(self):
        self.assertEqual(self.states['NM']['limits'], {'single': '100000.0', 'mfs': '75000.0', 'mfj': '150000.0', 'hoh': '150000.0', 'qss': '150000.0'})
        self.assertEqual(self.states['CO']['minimum_age'], 65)
        for state in ('NM', 'CO'):
            self.assertTrue(self.states[state]['limit_row_ids'], state)

    def test_kansas_illinois_and_louisiana_come_from_the_state_record_or_the_table(self):
        self.assertEqual(self.states['KS']['action'], 'subtract')
        self.assertTrue(self.states['KS']['engine_record_fully_exempt'])
        self.assertEqual(self.states['KS']['row_ids'], [])
        for state in ('IL', 'LA'):
            self.assertEqual(self.states[state]['action'], 'subtract')


if __name__ == '__main__':
    unittest.main()
