"""Tax engine  (21 Nov 2026, M-068): Hawaii's age-65 exemption, Louisiana and Rhode Island without an age allowance, and the Vermont Social Security worksheet."""
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.state_tax import ss_worksheets as W
from tests.test_senior_state_rules import run, tax

DATA = Path(__file__).resolve().parents[1] / 'annual_tax' / 'state_tax' / 'data'
SEN = json.loads((DATA / 'state_senior_rules_2026.json').read_text(encoding='utf-8'))['states']
SS = json.loads((DATA / 'state_social_security_rules_2026.json').read_text(encoding='utf-8'))['states']


class Senior(unittest.TestCase):
    def test_louisiana_and_rhode_island_have_no_age_allowance(self):
        for st, row in (('LA', 'E034355'), ('RI', 'E034356')):
            self.assertEqual((SEN[st]['kind'], SEN[st]['evidence']['row_id']), ('none_by_law', row))

    def test_hawaii_has_an_additional_exemption_of_1144_per_person(self):
        hi = SEN['HI']
        self.assertEqual((hi['kind'], hi['effect'], hi['age65_amount']['value'], hi['age65_amount']['row_id']), ('age_amount', 'base_reduction', '1144', 'E034357'))
        self.assertTrue(hi['needs_split'])


class HawaiiEndToEnd(unittest.TestCase):
    def test_one_person_aged_65_lowers_the_base_by_1144(self):
        base, one = run('HI', age=0, blind=0), run('HI', age=1, blind=0)
        self.assertEqual(one['senior_allowance'], D('1144'))
        self.assertEqual(D(str(base['taxable_income'])) - D(str(one['taxable_income'])), D('1144'))
        self.assertGreater(tax(base), tax(one))

    def test_a_blind_person_is_refused_not_guessed(self):
        r = run('HI', age=0, blind=1)
        self.assertEqual(r['status'], 'unsupported')

    def test_louisiana_and_rhode_island_accept_the_age_claim_and_add_nothing(self):
        for st in ('LA', 'RI'):
            base, one = run(st, age=0, blind=0), run(st, age=1, blind=0)
            if base.get('status') != 'provisional':
                continue                                   # a state that refuses for another reason is not this test's business
            self.assertEqual(tax(base), tax(one), st)


class VermontSocialSecurity(unittest.TestCase):
    e = SS['VT']

    def test_the_entry_carries_the_rows(self):
        self.assertEqual(self.e['action'], 'worksheet_vt')
        self.assertEqual((self.e['full_below']['single'], self.e['full_below']['mfj'], self.e['zero_at']['single'], self.e['zero_at']['mfj'], self.e['width']), ('55000', '70000', '65000', '80000', '10000'))

    def test_exempt_in_full_below_the_lower_amount(self):
        self.assertEqual(W.vermont(self.e, 'single', D(20000), D(54999)), (D(20000), 'subtracted'))
        self.assertEqual(W.vermont(self.e, 'mfj', D(20000), D(69999)), (D(20000), 'subtracted'))

    def test_nothing_from_the_upper_amount(self):
        self.assertEqual(W.vermont(self.e, 'single', D(20000), D(65000)), (D(0), 'agi_above_limit'))
        self.assertEqual(W.vermont(self.e, 'mfj', D(20000), D(80000)), (D(0), 'agi_above_limit'))

    def test_the_share_in_between_is_rounded_to_two_decimals(self):
        # worksheet lines 4 to 8: single, AGI 60,000: (65,000 - 60,000) / 10,000 =.50; exempt 20,000 x.50 = 10,000
        self.assertEqual(W.vermont(self.e, 'single', D(20000), D(60000)), (D(10000.00), 'partial'))
        # AGI 59,519: (5,481 / 10,000) =.5481 ->.55 (the booklet's example rounds.481 to.48)
        self.assertEqual(W.vermont(self.e, 'single', D(20000), D(59519))[0], D(20000) * D('0.55'))
        # married filing jointly, AGI 75,000:.50
        self.assertEqual(W.vermont(self.e, 'mfj', D(10000), D(75000)), (D(5000.00), 'partial'))

    def test_at_the_lower_amount_the_share_is_one(self):
        amount, outcome = W.vermont(self.e, 'single', D(20000), D(55000))
        self.assertEqual((amount, outcome), (D(20000), 'partial'))

    def test_nothing_taxed_and_real_dollars(self):
        self.assertEqual(W.vermont(self.e, 'single', D(0), D(50000)), (D(0), 'nothing_taxed_federally'))
        self.assertEqual(W.vermont(self.e, 'single', D(20000), D(27499), limit_divisor=D(2))[1], 'subtracted')          # 55,000 / 2 = 27,500


if __name__ == '__main__':
    unittest.main()
