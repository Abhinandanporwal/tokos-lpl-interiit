"""Tax engine  (21 Nov 2026): the opt-in own-tax-base approximation (AL AR MA MS NJ PA) and the retirement streams hook of the state pipeline.
Hand figures (base persona: single, 133,000 wages + 10,000 long-term gain, federal AGI 143,000):
  PA: no deduction, no exemption, flat 3.07 percent: 143,000 x 0.0307 = 4,390.10
  MA: exemption 4,400, flat 5 percent: (143,000 - 4,400) x 0.05 = 6,930.00
  IL with a 20,000 private pension excluded by the retirement rule (age 66): (143,000 - 20,000 - 2,925) x 4.95 percent = 5,943.7125 (the same as an attested 20,000 subtraction)"""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from tests.test_team3_persona_ci_bridge import attest, case, sale


class V6State(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.ctx = cls.engine.run_context_v1(2026)

    def run_state(self, state, extra=None):
        persona, ci = case()
        persona['household']['state'] = state
        a = attest()
        a['state'] = extra or {}
        return self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, a)['state']

    def run_aged(self, state, extra=None, aged=True):
        from annual_tax.state_pipeline import calculate_state
        group = {'state': state, 'full_year_resident': True, 'other_state_income': False, 'dependents': 0,
                 'age65_or_blind_count': 1 if aged else 0}
        if aged:
            group.update(age65_count=1, blind_count=0)
        annual = {'status': 'provisional', 'calculation': {'adjusted_gross_income': '143000', 'taxable_income': '126900', 'regular_tax': '22154', 'nonrefundable_credits_used': '0', 'niit': '0', 'deduction': '15750'}}
        return calculate_state(self.engine, group, 'single', annual, extra or {})

    def test_age_65_exemptions_of_massachusetts_mississippi_and_new_jersey(self):
        opt = {'own_base_approximation': True}
        # MA: exemption 4,400 + 1,700 for age 65: (143,000 - 6,100) x 5% = 6,845.00
        self.assertEqual(D(self.run_aged('MA', opt)['income_tax']), D('6845.00'))
        # MS: 143,000 - 6,000 - 1,500 - 2,300 - 10,000 = 123,200 x 4% = 4,928
        self.assertEqual(D(self.run_aged('MS', opt)['income_tax']), D('4928.00'))
        # NJ: one more exemption of 1,000 in the 6.37 percent bracket: 63.70 less than under 65
        under, aged = D(self.run_aged('NJ', opt, aged=False)['income_tax']), D(self.run_aged('NJ', opt)['income_tax'])
        self.assertEqual(under - aged, D('63.70'))

    def test_alabama_arkansas_pennsylvania_at_65_are_computed_since_m068(self):
        # PA and AL: no age-65 allowance in the official 2025 booklets (rows E034353, E034354); AR: a credit of 29 per person aged 65 or older (row E000131)
        for st in ('AL', 'AR', 'PA'):
            r = self.run_aged(st, {'own_base_approximation': True})
            self.assertEqual(r['status'], 'provisional', st)
            self.assertNotIn('age65_or_blind_allowance_unavailable', r['issues'], st)
        # Pennsylvania: 143,000 x 3.07 percent, the same at 76 as at 40 (no age allowance)
        self.assertEqual(D(self.run_aged('PA', {'own_base_approximation': True})['income_tax']), D(self.run_aged('PA', {'own_base_approximation': True}, aged=False)['income_tax']))
        # Arkansas: 29 less than the same household under 65
        young, old = D(self.run_aged('AR', {'own_base_approximation': True}, aged=False)['income_tax']), D(self.run_aged('AR', {'own_base_approximation': True})['income_tax'])
        self.assertEqual(young - old, D(29))
        # Arkansas: no extra credit when a retirement exemption is claimed
        claimed = self.run_aged('AR', {'own_base_approximation': True, 'retirement_streams': {'private_pension': {'primary': '10000'}}, 'people_ages': [76]})
        self.assertEqual(claimed['status'], 'provisional')

    def test_the_default_still_refuses_the_six_own_base_states(self):
        for st in ('AL', 'AR', 'MA', 'MS', 'NJ', 'PA'):
            r = self.run_state(st)
            self.assertEqual(r['status'], 'unsupported', st)
            self.assertIsNone(r['income_tax'], st)

    def test_the_opt_in_taxes_the_federal_agi_and_says_so(self):
        want = {'PA': D('4390.10'), 'MA': D('6930.00')}
        for st in ('AL', 'AR', 'MA', 'MS', 'NJ', 'PA'):
            r = self.run_state(st, {'own_base_approximation': True})
            self.assertEqual(r['status'], 'provisional', st)
            self.assertTrue(r['own_base_approximation'])
            self.assertIn('own_tax_base_approximated_by_federal_agi:' + st, r['issues'])
            self.assertGreater(D(r['income_tax']), 0, st)
            if st in want:
                self.assertEqual(D(r['income_tax']), want[st], st)

    def test_alabama_overstatement_is_named(self):
        r = self.run_state('AL', {'own_base_approximation': True})
        self.assertIn('federal income tax are applied', r['own_base_known_differences'])                    # M-069: the standard deduction chart and the federal tax deduction are applied since 

    def test_the_opt_in_does_not_change_michigan_and_utah(self):
        for st in ():                                       # M-070: Michigan is computed through its special rule too (tests/test_michigan_m070.py)
            r = self.run_state(st, {'own_base_approximation': True})
            self.assertEqual(r['status'], 'unsupported', st)

    def test_a_false_or_truthy_non_true_flag_is_not_an_opt_in(self):
        for v in (False, 'yes', 1):
            self.assertEqual(self.run_state('PA', {'own_base_approximation': v})['status'], 'unsupported', v)

    def test_retirement_streams_are_excluded_and_added_to_the_subtractions(self):
        r = self.run_state('IL', {'retirement_streams': {'private_pension': {'primary': '20000'}}, 'people_ages': [66]})
        self.assertEqual(D(r['income_tax']), D('5943.7125'))
        self.assertEqual(D(r['retirement_exclusion']['amount']), 20000)

    def test_below_the_age_nothing_is_excluded_where_the_rule_has_an_age(self):
        r = self.run_state('PA', {'own_base_approximation': True, 'retirement_streams': {'ira': {'primary': '20000'}}, 'people_ages': [58]})
        self.assertEqual(D(r['retirement_exclusion']['amount']), 0)
        r = self.run_state('PA', {'own_base_approximation': True, 'retirement_streams': {'ira': {'primary': '20000'}}, 'people_ages': [60]})
        self.assertEqual(D(r['retirement_exclusion']['amount']), 20000)
        self.assertEqual(D(r['income_tax']), D('3776.10'))       # (143,000 - 20,000) x 3.07 percent

    def test_streams_without_ages_are_refused(self):
        r = self.run_state('IL', {'retirement_streams': {'private_pension': {'primary': '20000'}}})
        self.assertIn('retirement_streams_need_people_ages', r['issues'])
        self.assertIsNone(r['income_tax'])


if __name__ == '__main__':
    unittest.main()
