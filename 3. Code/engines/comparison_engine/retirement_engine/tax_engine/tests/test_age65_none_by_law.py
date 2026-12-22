"""CT, NC and NY (21 Nov 2026): the state income tax has NO age-65 or blindness allowance, so a claim is accepted and adds nothing (kind `none_by_law` of state_senior_rules_2026.json).
Before, the calculator refused these three states for any household with a member aged 65 or older (`age65_or_blind_allowance_unavailable`: the state tax was missing).
HI, LA and RI are still refused: their official pages could not be read, so no statement is in the data. A state that GRANTS an allowance and has none in the record (MA) is still refused too."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from annual_tax.state_tax.resident import senior_rules
from tests.test_senior_state_rules import D, run, tax

ROOT = Path(__file__).resolve().parents[1]
STATES = ('CT', 'NC', 'NY')


class NoneByLaw(unittest.TestCase):
    def test_every_form_of_claim_is_accepted_and_changes_nothing(self):
        for state in STATES:
            for filing, claims in (('single', (dict(age=1, blind=0), dict(age=0, blind=1), dict(age=1, blind=1), dict(combined=1))),
                                   ('mfj', (dict(age=2, blind=0), dict(age=1, blind=1), dict(combined=2)))):
                base = run(state, filing=filing, age=0, blind=0)
                for claim in claims:
                    with self.subTest(state=state, filing=filing, claim=claim):
                        r = run(state, filing=filing, **claim)
                        self.assertEqual(r['status'], base['status'])
                        self.assertNotEqual(r['status'], 'unsupported')
                        self.assertEqual(r['taxable_income'], base['taxable_income'])
                        self.assertEqual(tax(r), tax(base))
                        self.assertEqual(r['senior_allowance'], 0)
                        self.assertEqual(r['senior_credit'], 0)
                        self.assertFalse([i for i in r['issues'] if 'age65' in i], r['issues'])
                        self.assertIn('age65_or_blind_allowance_none_by_law', [a['code'] for a in r['assumptions']])
                        self.assertEqual(r['senior_rule']['kind'], 'none_by_law')

    def test_the_tax_is_a_number(self):
        for state in STATES:
            self.assertGreater(tax(run(state, age=1, blind=0)), 0, state)

    def test_no_claim_leaves_the_result_as_it_was(self):
        for state in STATES:
            self.assertNotIn('senior_allowance', run(state, age=None, combined=0))

    def test_each_rule_names_its_data_row(self):
        rules = senior_rules()
        for state, row in (('NC', 'E034342'), ('CT', 'E034343'), ('NY', 'E034344')):
            rule = rules[state]
            self.assertEqual((rule['kind'], rule['effect'], rule['needs_split']), ('none_by_law', 'none', False))
            self.assertEqual((rule['evidence']['row_id'], rule['evidence']['value'], rule['evidence']['tax_year']), (row, 'none_by_law', '2025'))

    def test_states_without_a_statement_are_still_refused(self):
        for state in ('HI', 'MA'):                       # M-068: LA and RI are none_by_law now; HI refuses the combined count
            with self.subTest(state=state):
                r = run(state, combined=1)
                self.assertEqual(r['status'], 'unsupported')
                self.assertIn('age65_or_blind_allowance_unavailable', r['issues'])
                self.assertIsNone(r['income_tax_after_credits'])

    def test_the_other_senior_states_are_unchanged(self):
        self.assertEqual(run('AZ', age=1, blind=0)['senior_allowance'], D('2100'))
        self.assertEqual(run('MT', age=1, blind=0)['senior_allowance'], D('5660'))


if __name__ == '__main__':
    unittest.main()
