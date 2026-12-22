"""Tax engine  (22 Nov 2026, round M-071): Rhode Island's Social Security modification by person (RI-1040 Schedule M line 1s worksheet, steps 8 to 12), hand-worked.
  married joint, ages 70 and 60 (full retirement age 67 in the data: only the 70-year-old is eligible), taxable benefits 20,000, federal AGI 100,000 (below the joint limit 133,750):
    equal split (before):               20,000 x 1/2 = 10,000
    benefits 30,000 (70) and 10,000 (60): line 10 = 30,000 / 40,000 = 0.75 -> 15,000
    benefits 10,000 (70) and 30,000 (60): 0.25 -> 5,000
    the person at full retirement age has no benefit: nothing"""
import unittest
from decimal import Decimal as D

from annual_tax.state_tax import ss_worksheets as W
from annual_tax.state_tax.special import special_rules


class RhodeIslandByPerson(unittest.TestCase):
    ENTRY = {'full_retirement_age': 67, 'limits': {'single': [{'value': '107000'}], 'mfj': [{'value': '133750'}], 'mfs': [{'value': '107000'}], 'hoh': [{'value': '107000'}], 'qss': [{'value': '133750'}]}}

    def run_ri(self, benefits, ages=(70, 60)):
        return W.rhode_island(self.ENTRY_REAL, 'mfj', D(20000), D(100000), list(ages), benefits_by_person=benefits)

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from annual_tax.state_tax import ss_worksheets
        rules = json.loads((Path(ss_worksheets.__file__).parent / 'data' / 'state_social_security_rules_2026.json').read_text(encoding='utf-8'))
        cls.ENTRY_REAL = rules['states']['RI'] if 'states' in rules else rules['RI']

    def test_equal_split_without_the_benefits(self):
        self.assertEqual(self.run_ri(None), (D(10000), 'partial'))

    def test_the_real_shares(self):
        self.assertEqual(self.run_ri([D(30000), D(10000)]), (D(15000), 'partial'))
        self.assertEqual(self.run_ri([D(10000), D(30000)]), (D(5000), 'partial'))

    def test_the_eligible_person_has_no_benefit(self):
        self.assertEqual(self.run_ri([D(0), D(30000)]), (D(0), 'age_condition_not_met'))

    def test_both_eligible_or_single_is_unchanged(self):
        self.assertEqual(W.rhode_island(self.ENTRY_REAL, 'mfj', D(20000), D(100000), [70, 69], benefits_by_person=[D(1), D(9)]), (D(20000), 'subtracted'))
        self.assertEqual(W.rhode_island(self.ENTRY_REAL, 'single', D(20000), D(100000), [70], benefits_by_person=[D(25000)]), (D(20000), 'subtracted'))


if __name__ == '__main__':
    unittest.main()
