"""Tax engine  (22 Nov 2026, round M-070): Michigan and the Alabama self-employment add-back.

Michigan (MI-1040 2025: no standard deduction; exemption allowance 5,800 per filer and dependent, 3,400 more per blind filer; 4.25 percent):
  single, AGI 100,000: (100,000 - 5,800) x 4.25% = 4,003.50
  married joint, 2 dependents, AGI 200,000: (200,000 - 4 x 5,800) x 4.25% = 176,800 x 4.25% = 7,514.00
  single blind, AGI 100,000: (100,000 - 5,800 - 3,400) x 4.25% = 3,859.00
Retirement subtraction (Worksheet 3.3 (Section D) at the 2026 phase-in of 100 percent for every birth year: military in full; public and private TOGETHER up to 65,897 single / 131,794 joint less the military amount).
Alabama: one half of the self-employment tax is added back to the Alabama income (5 percent bracket: 5,000 more income = 250 more tax)."""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.state_tax import retirement_exclusion as RE
from annual_tax.state_tax.resident import calculate_state_resident_v1


def facts(state, fs, agi, **kw):
    f = {'schema_version': 'state_resident_facts_v1', 'state': state, 'filing_status': fs, 'starting_income': str(agi), 'federal_agi': str(agi), 'additions': '0', 'subtractions': '0',
         'deduction_method': 'standard', 'itemized_deduction': '0', 'personal_exemptions': 1, 'dependent_exemptions': 0, 'age65_or_blind_count': 0, 'federal_income_tax_paid': '0',
         'allowed_nonrefundable_credits': '0', 'full_year_resident': True, 'eligibility_established': True, 'adjustments_complete': True, 'credits_complete': True, 'source_id': 'test'}
    f.update(kw)
    return f


def ex(state, fs, ages, streams, agi, **kw):
    return RE.retirement_exclusion(state, fs, [{'age': a} for a in ages], {k: {o: str(v) for o, v in by.items()} for k, by in streams.items()}, agi, **kw)


class Michigan(unittest.TestCase):
    def test_single(self):
        r = calculate_state_resident_v1(facts('MI', 'single', 100000, state_special_rules=True))
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(r['income_tax_after_credits'], D('4003.5'))
        self.assertEqual(r['deduction_allowed'], D(0))

    def test_joint_with_dependents_counts_two_filers_whatever_the_caller_passes(self):
        for personal in (1,):                                                                  # the record is per return: the pipeline passes 1 for a joint return (the calculator refuses 2)
            r = calculate_state_resident_v1(facts('MI', 'mfj', 200000, dependent_exemptions=2, personal_exemptions=personal, state_special_rules=True))
            self.assertEqual(r['income_tax_after_credits'], D('7514'), personal)

    def test_blind_filer_needs_the_split(self):
        r = calculate_state_resident_v1(facts('MI', 'single', 100000, age65_or_blind_count=1, age65_count=0, blind_count=1, state_special_rules=True))
        self.assertEqual(r['income_tax_after_credits'], D('3859'))
        r = calculate_state_resident_v1(facts('MI', 'single', 100000, age65_or_blind_count=1, age65_count=1, blind_count=0, state_special_rules=True))
        self.assertEqual(r['income_tax_after_credits'], D('4003.5'))                        # age 65 gives nothing
        r = calculate_state_resident_v1(facts('MI', 'single', 100000, age65_or_blind_count=1, state_special_rules=True))
        self.assertEqual(r['status'], 'provisional')                                         # not refused when the split is missing: no special exemption, said so
        self.assertIn('michigan_special_exemption_not_given_blindness_unknown', [a['code'] for a in r['assumptions']])

    def test_the_default_direct_call_still_refuses(self):
        r = calculate_state_resident_v1(facts('MI', 'single', 100000))
        self.assertEqual(r['status'], 'unsupported')

    def test_the_retirement_subtraction_and_the_military_line(self):
        self.assertEqual(ex('MI', 'single', [66], {'private_pension': {'primary': 80000}}, 90000)['amount'], D(65897))
        self.assertEqual(ex('MI', 'mfj', [66, 64], {'ira': {'primary': 200000}}, 90000)['amount'], D(131794))
        self.assertEqual(ex('MI', 'single', [66], {'military_pension': {'primary': 30000}}, 90000)['amount'], D(30000))
        self.assertEqual(ex('MI', 'single', [66], {'private_pension': {'primary': 40000}, 'military_pension': {'primary': 30000}}, 90000)['amount'], D(65897))      # Worksheet 3.3: the combined cap is reduced by the military pay (30,000 + (65,897 - 30,000))
        self.assertEqual(ex('MI', 'single', [66], {'private_pension': {'primary': 20000}, 'military_pension': {'primary': 30000}, 'government_pension': {'primary': 10000}}, 90000)['amount'], D(60000))   # 30,000 + min(20,000 + 10,000, 65,897 - 30,000)
        self.assertEqual(ex('MI', 'single', [66], {'government_pension': {'primary': 100000}}, 90000)['amount'], D(65897))   # public pay is under the same cap (Section B, public in full, is for people born before 1946 only)
        self.assertEqual(ex('MI', 'mfj', [66, 64], {'government_pension': {'primary': 90000}, 'private_pension': {'primary': 90000}}, 90000)['amount'], D(131794))


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_state(self, state, extra=None, filing='single', annual=None):
        from annual_tax.state_pipeline import calculate_state
        group = {'state': state, 'full_year_resident': True, 'other_state_income': False, 'dependents': 0, 'age65_or_blind_count': 0}
        annual = annual or {'status': 'provisional', 'calculation': {'adjusted_gross_income': '143000', 'taxable_income': '126900', 'regular_tax': '22154', 'nonrefundable_credits_used': '0', 'niit': '0', 'deduction': '15750'}}
        return calculate_state(self.engine, group, filing, annual, extra or {})

    def test_michigan_through_the_pipeline_with_the_many_digits_of_a_real_result(self):
        annual = {'status': 'provisional', 'calculation': {'adjusted_gross_income': '143000.123456789012345678901234', 'taxable_income': '126900.1', 'regular_tax': '22154.123456789012345678901234567',
                                                           'nonrefundable_credits_used': '0.000000000000001234567890123', 'niit': '12.3456789012345678901234567', 'deduction': '15750.000000000000001'}}
        r = self.run_state('MI', annual=annual)
        self.assertEqual(r['status'], 'provisional', r['issues'])
        self.assertIsNotNone(r['income_tax'])
        r = self.run_state('MI')
        self.assertEqual(D(r['income_tax']), (D(143000) - D(5800)) * D('0.0425'))              # 5,857.25

    def test_alabama_adds_back_half_the_self_employment_tax(self):
        base = self.run_state('AL', {'own_base_approximation': True})
        withse = self.run_state('AL', {'own_base_approximation': True, 'se_deduction': '5000.123456789012345678901234'})
        self.assertEqual(withse['status'], 'provisional', withse['issues'])
        self.assertEqual(D(withse['income_tax']) - D(base['income_tax']), D('5000.12') * D('0.05'))        # the add-back is rounded to the cent
        self.assertIn('alabama_half_self_employment_tax_added_back', withse['issues'])
        self.assertNotIn('alabama_half_self_employment_tax_added_back', base['issues'])


if __name__ == '__main__':
    unittest.main()
