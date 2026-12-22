"""Connecticut, Minnesota and Colorado (ages 55 to 64) Social Security rules (tax engine, 21 Nov 2026): hand-worked figures from the official worksheets and the compiled file."""
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.state_tax import ss_worksheets as W

FILE = Path(__file__).resolve().parents[1] / 'annual_tax' / 'state_tax' / 'data' / 'state_social_security_rules_2026.json'
S = json.loads(FILE.read_text(encoding='utf-8'))['states']


class Connecticut(unittest.TestCase):
    e = S['CT']

    def test_the_entry_carries_the_data_rows(self):
        self.assertEqual(self.e['action'], 'worksheet_ct')
        self.assertEqual(self.e['limits'], {'single': '75000.0', 'mfs': '75000.0', 'mfj': '100000.0', 'qss': '100000.0', 'hoh': '100000.0'})
        self.assertIn('E034332', self.e['limit_row_ids'])

    def test_below_the_limit_everything_federally_taxed_is_subtracted(self):
        self.assertEqual(W.connecticut(self.e, 'single', D(30000), D(25500), D(74999), D(99500), D(25000)), (D(25500), 'subtracted'))
        self.assertEqual(W.connecticut(self.e, 'mfj', D(30000), D(25500), D(99999), D(99500), D(32000)), (D(25500), 'subtracted'))

    def test_at_the_limit_the_worksheet_applies(self):
        # AGI 110,000 includes 25,500 taxable benefits of 30,000: AGI before the benefits 84,500, provisional income 84,500 + 15,000 = 99,500;
        # A = 30,000; B = 99,500 - 25,000 = 74,500; C = 30,000; D = 7,500; E = 25,500; F = 18,000
        self.assertEqual(W.connecticut(self.e, 'single', D(30000), D(25500), D(110000), D(99500), D(25000)), (D(18000), 'partial'))
        self.assertEqual(W.connecticut(self.e, 'single', D(30000), D(25500), D(75000), D(99500), D(25000))[1], 'partial')          # "below 75,000" is the free case: 75,000 itself is not

    def test_the_lesser_of_the_benefits_and_line_b_is_used(self):
        # B = 4,000 only: D = 1,000, F = 24,500
        self.assertEqual(W.connecticut(self.e, 'single', D(30000), D(25500), D(110000), D(29000), D(25000)), (D(24500), 'partial'))

    def test_nothing_taxed_means_nothing_to_subtract_and_missing_inputs_are_named(self):
        self.assertEqual(W.connecticut(self.e, 'single', D(0), D(0), D(110000), D(99500), D(25000)), (D(0), 'nothing_taxed_federally'))
        self.assertEqual(W.connecticut(self.e, 'single', None, D(25500), D(110000), None, None), (D(0), 'worksheet_inputs_missing'))

    def test_the_worksheet_never_subtracts_more_than_was_taxed(self):
        for agi in (75000, 90000, 140000, 400000):
            amount, _ = W.connecticut(self.e, 'single', D(30000), D(25500), D(agi), D(agi), D(25000))
            self.assertLessEqual(amount, D(25500))
            self.assertGreaterEqual(amount, 0)


class Minnesota(unittest.TestCase):
    e = S['MN']

    def test_the_entry_carries_the_data_rows(self):
        self.assertEqual(self.e['action'], 'worksheet_mn')
        self.assertEqual(self.e['thresholds'], {'single': '86410.0', 'hoh': '86410.0', 'mfj': '110780.0', 'qss': '110780.0', 'mfs': '55390.0'})
        self.assertEqual(self.e['alternative_base']['single'], '69250.0')
        self.assertEqual(self.e['alternative_max']['mfj'], '5840.0')

    def test_below_the_threshold_all_is_subtracted(self):
        self.assertEqual(W.minnesota(self.e, 'single', D(25500), D(86409), D(80000)), (D(25500), 'subtracted'))

    def test_the_simplified_method(self):
        # AGI 100,000: (100,000 - 86,410) / 4,000 = 3.3975 -> 4 steps -> 40 percent: 25,500 - 10,200 = 15,300; the alternative gives 510
        self.assertEqual(W.minnesota(self.e, 'single', D(25500), D(100000), D(89500)), (D(15300.0), 'partial'))

    def test_the_alternative_method_when_it_is_greater(self):
        # taxable 1,000, AGI 87,000: simplified 1 step -> 900; alternative: provisional 86,600 - 69,250 = 17,350 x 20% = 3,470; 4,560 - 3,470 = 1,090; min with 1,000 = 1,000
        self.assertEqual(W.minnesota(self.e, 'single', D(1000), D(87000), D(86600)), (D(1000), 'subtracted'))

    def test_the_cap_of_ten_steps_and_the_married_separate_divisor(self):
        self.assertEqual(W.minnesota(self.e, 'single', D(25500), D(140000), D(129500))[0], D(0))
        # married separate: divisor 2,000: (60,000 - 55,390) / 2,000 = 2.305 -> 3 steps -> 30 percent: 10,000 - 3,000 = 7,000; the alternative gives 583
        self.assertEqual(W.minnesota(self.e, 'mfs', D(10000), D(60000), D(56000)), (D(7000.0), 'partial'))

    def test_never_more_than_taxed(self):
        for agi in (86410, 90000, 120000, 300000):
            amount, _ = W.minnesota(self.e, 'single', D(25500), D(agi), D(agi))
            self.assertLessEqual(amount, D(25500))


class RealDollars(unittest.TestCase):
    def test_limits_and_steps_shrink_with_the_price_level(self):
        ct, mn, co = S['CT'], S['MN'], S['CO']
        # Connecticut: the limit 75,000 is 37,500 real at level 2
        self.assertEqual(W.connecticut(ct, 'single', D(30000), D(25500), D(37499), D(99500), D(12500), limit_divisor=D(2))[1], 'subtracted')
        self.assertEqual(W.connecticut(ct, 'single', D(30000), D(25500), D(37500), D(49750), D(12500), limit_divisor=D(2))[1], 'partial')
        # Minnesota: threshold 86,410 -> 43,205, step 4,000 -> 2,000: AGI 50,000 real: (50,000 - 43,205) / 2,000 = 3.4 -> 4 steps -> 40 percent
        self.assertEqual(W.minnesota(mn, 'single', D(10000), D(50000), D(40000), limit_divisor=D(2))[0], D(6000))
        # Colorado: 75,000 -> 37,500; the cap 20,000 -> 10,000
        self.assertEqual(W.colorado(co, 'single', D(30000), D(37501), [60], limit_divisor=D(2)), (D(10000), 'partial'))


class Colorado(unittest.TestCase):
    e = S['CO']

    def test_the_entry(self):
        self.assertEqual(self.e['action'], 'colorado_age_rule')
        self.assertEqual((self.e['minimum_age'], self.e['conditional_minimum_age']), (65, 55))
        self.assertEqual(self.e['age_55_64_limits'], {'single': '75000.0', 'mfj': '95000.0'})
        self.assertEqual(self.e['cap_above_limit'], '20000.0')

    def test_65_and_over_all_is_subtracted_without_a_limit(self):
        self.assertEqual(W.colorado(self.e, 'single', D(30000), D(500000), [66]), (D(30000), 'subtracted'))

    def test_55_to_64_below_the_limit_all_above_it_the_cap(self):
        self.assertEqual(W.colorado(self.e, 'single', D(30000), D(75000), [60]), (D(30000), 'subtracted'))
        self.assertEqual(W.colorado(self.e, 'single', D(30000), D(75001), [60]), (D(20000), 'partial'))
        self.assertEqual(W.colorado(self.e, 'mfj', D(50000), D(95001), [60, 58]), (D(40000), 'partial'))

    def test_under_55_and_mixed_ages_are_not_split(self):
        self.assertEqual(W.colorado(self.e, 'single', D(30000), D(50000), [54]), (D(0), 'age_condition_not_met'))
        self.assertEqual(W.colorado(self.e, 'mfj', D(30000), D(50000), [66, 60]), (D(0), 'age_condition_not_met'))

    def test_a_status_without_a_limit_row_is_named_not_guessed(self):
        self.assertEqual(W.colorado(self.e, 'hoh', D(30000), D(50000), [60]), (D(0), 'limit_missing'))


if __name__ == '__main__':
    unittest.main()
