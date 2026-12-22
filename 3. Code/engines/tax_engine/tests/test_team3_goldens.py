"""Person 3: hand-worked golden cases (tests/reference/goldens.json) run through the whole slice.

The expected values in the file were worked by hand; this test only compares. Reviewer fields stay empty until a second person signs.
"""
import copy
import hashlib
import json
import unittest
from decimal import Decimal
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import context_for_engine, run_annual_federal
from tests.test_team3_event_adapter import household

FILE = Path(__file__).resolve().parent / 'reference' / 'goldens.json'
SUITE = json.loads(FILE.read_text(encoding='utf-8'))


def patched(base, patch):
    h = copy.deepcopy(base)
    for path, value in patch.items():
        node = h
        *parents, last = path.split('.')
        for key in parents:
            node = node[key]
        node[last] = value
    return h


class Goldens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_every_case_has_the_required_fields(self):
        need = {'case_id', 'scope', 'input', 'expected', 'event_year', 'law_year', 'dollar_basis', 'input_sha256', 'authority',
                'hand_arithmetic', 'assumptions', 'excluded_components', 'reviewer', 'verification_date'}
        for c in SUITE['cases']:
            self.assertLessEqual(need, set(c), c['case_id'])
            self.assertTrue(c['hand_arithmetic'])

    def test_case_inputs_match_their_stored_hash(self):
        for c in SUITE['cases']:
            digest = hashlib.sha256(json.dumps(c['input'], sort_keys=True).encode()).hexdigest()
            self.assertEqual(digest, c['input_sha256'], c['case_id'])

    def test_cases_match_hand_worked_values(self):
        for c in SUITE['cases']:
            with self.subTest(case=c['case_id'], scope=c['scope']):
                i, e = c['input'], c['expected']
                ctx = context_for_engine(self.engine, i['run_context']['event_year'], law_year=i['run_context']['law_year'],
                                         dollar_basis=c['dollar_basis'])       # policy id comes from the engine at run time
                res = run_annual_federal(i['opening_state'], i['events'], ctx,
                                         patched(household(self.engine), i['household_patch']), self.engine)
                self.assertEqual(res['status'], e['status'], res['issues'])
                annual = res['annual_federal'] or {}
                if 'bounded_federal_tax' in e:
                    self.assertEqual(annual.get('bounded_federal_tax'), e['bounded_federal_tax'])
                cap = annual.get('capital')
                if e['status'] == 'provisional':
                    for key in ('short_net', 'long_net', 'loss_deduction'):
                        self.assertEqual(Decimal(cap[key]), Decimal(e[key]), key)
                    self.assertEqual(Decimal(cap['carryovers']['short_term']), Decimal(e['carry_short']))
                    self.assertEqual(Decimal(cap['carryovers']['long_term']), Decimal(e['carry_long']))
                lots = {l['lot_id']: l for l in (res['carry_out']['remaining_lots'] or [])}
                for lot_id, basis in e.get('remaining_basis', {}).items():
                    self.assertEqual(Decimal(lots[lot_id]['basis']), Decimal(basis), lot_id)
                for lot_id, units in e.get('remaining_units', {}).items():
                    self.assertEqual(Decimal(lots[lot_id]['units']), Decimal(units), lot_id)


if __name__ == '__main__':
    unittest.main()
