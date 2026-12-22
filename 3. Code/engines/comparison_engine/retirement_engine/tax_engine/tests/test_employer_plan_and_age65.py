"""Tax engine  (21 Nov 2026, round M-068): the employer_plan kind of the retirement rules and the age-65 rules of PA, AL and AR."""
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.state_tax import retirement_exclusion as RE

ROOT = Path(__file__).resolve().parents[1]
SEN = json.loads((ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_senior_rules_2026.json').read_text(encoding='utf-8'))['states']


def amount(state, fs, ages, streams, agi, **kw):
    return RE.retirement_exclusion(state, fs, [{'age': a} for a in ages], {k: {o: str(v) for o, v in by.items()} for k, by in streams.items()}, agi, **kw)['amount']


class EmployerPlan(unittest.TestCase):
    def test_the_kind_is_in_the_file_and_every_ira_layer_covers_it(self):
        for st, rule in RE.rules().items():
            for lay in rule['layers']:
                if 'ira' in lay['covers']:
                    self.assertIn('employer_plan', lay['covers'], (st, lay['id']))

    def test_connecticut_treats_a_401k_as_a_pension_at_100_percent(self):
        s = {'employer_plan': {'primary': 20000}, 'ira': {'primary': 40000}}
        self.assertEqual(amount('CT', 'single', [66], s, 90000), D(20000) + D(30000))            # 20,000 at 100 percent, 75 percent of the IRA
        self.assertEqual(amount('CT', 'single', [66], {'ira': {'primary': 60000}}, 90000), D(45000))      # the same 60,000 as an IRA: 75 percent

    def test_a_state_that_exempts_pensions_only_gives_a_401k_the_ira_treatment(self):
        self.assertEqual(amount('AL', 'single', [70], {'employer_plan': {'primary': 30000}}, 80000), D(6000))      # the 6,000 of Schedule RS, not the full defined-benefit exemption
        self.assertEqual(amount('AL', 'single', [70], {'private_pension': {'primary': 30000}}, 80000), D(30000))
        self.assertEqual(amount('MS', 'single', [55], {'employer_plan': {'primary': 20000}}, 60000), D(0))         # early distributions are not exempt
        self.assertEqual(amount('MS', 'single', [60], {'employer_plan': {'primary': 20000}}, 60000), D(20000))


class Age65(unittest.TestCase):
    def test_pennsylvania_and_alabama_have_no_age_allowance_by_law(self):
        for st, row in (('PA', 'E034353'), ('AL', 'E034354')):
            self.assertEqual(SEN[st]['kind'], 'none_by_law', st)
            self.assertEqual(SEN[st]['evidence']['row_id'], row, st)

    def test_arkansas_has_a_credit_per_person_with_its_row(self):
        ar = SEN['AR']
        self.assertEqual((ar['kind'], ar['effect'], ar['credit']['value'], ar['credit']['row_id'], ar['credit']['tax_year']), ('credit_per_person', 'credit', '29.0', 'E000131', '2025'))
        self.assertTrue(ar['unless_retirement_claimed'])


if __name__ == '__main__':
    unittest.main()
