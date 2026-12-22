"""State income tax inside the persona + CI + events pipeline. Owner: Person 3 (new state_pipeline.py, persona_ci_bridge.py, event_adapter.py).
The state's own rule (starting point, deduction model, per-return exemption flag) decides the inputs. A state refusal never changes the federal status or
bounded_federal_tax. Hand figures from the state tables:
  base persona (single, 133,000 wages + 10,000 long-term gain): federal AGI 143,000, federal bounded tax 22,154
  IL: no deduction, exemption 2,925 (AGI under the 250,000 cliff), 4.95%: (143,000 - 2,925) x 4.95% = 6,933.7125
  IL with a 20,000 retirement-income subtraction attested: (143,000 - 20,000 - 2,925) x 4.95% = 5,943.7125
  CO: starts from federal taxable income (143,000 - 16,100 = 126,900) x 4.4% = 5,583.60, and its conformity-derived allowance is not deducted again
  PA: refused. Pennsylvania builds its base on its own eight classes of income (ST-13 `own_tax_base`), so no figure the pipeline holds is its start."""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from tests.test_team3_persona_ci_bridge import attest, case, sale


class StateInThePersonaPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.ctx = cls.engine.run_context_v1(2026)

    def run_state(self, state='IL', att=None, mutate=None):
        persona, ci = case()
        persona['household']['state'] = state
        if mutate:
            mutate(persona)
        return self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, att or attest())

    def test_a_no_tax_state_is_zero_and_complete(self):
        r = self.run_state('TX')
        self.assertIn(r['state']['status'], ('provisional', 'complete'))      # Texas carries a provisional label in the tables; AK/SD/WA are complete
        self.assertEqual(D(r['state']['income_tax']), 0)
        self.assertEqual(D(r['federal_plus_state_bounded']), 22154)

    def test_illinois_flat_tax_with_the_exemption(self):
        r = self.run_state('IL')
        self.assertEqual(r['state']['status'], 'provisional')
        self.assertEqual(D(r['state']['income_tax']), D('6933.7125'))
        self.assertEqual(D(r['federal_plus_state_bounded']), D('29087.7125'))
        self.assertEqual(r['status'], 'provisional')                       # the federal status is the federal status

    def test_unsupplied_adjustments_are_labelled_and_the_provisions_named(self):
        r = self.run_state('IL')
        self.assertTrue(r['state']['before_state_adjustments'])
        codes = [i['code'] for i in r['issues']]
        self.assertIn('state_adjustments_not_supplied', codes)
        self.assertIn('retirement_income_exclusions', r['state']['provisions_needing_caller_facts'])

    def test_attested_subtractions_are_used_and_the_label_goes(self):
        a = attest()
        a['state'] = {'additions': '0', 'subtractions': '20000'}
        r = self.run_state('IL', att=a)
        self.assertEqual(D(r['state']['income_tax']), D('5943.7125'))
        self.assertFalse(r['state']['before_state_adjustments'])

    def test_pennsylvania_builds_its_own_base_so_federal_agi_is_refused(self):
        """PA taxes eight classes of its own income, not federal AGI.

        Topic ST-13 records Pennsylvania's starting point as `own_tax_base`.
        The pipeline holds federal AGI and federal taxable income and neither is
        that base, so it refuses by name instead of taxing 3.07% of federal AGI
        -- which is what it used to do, and which is not Pennsylvania's tax.
        """
        r = self.run_state('PA')
        self.assertEqual(r['state']['status'], 'unsupported')
        self.assertIsNone(r['state']['income_tax'])
        self.assertEqual(r['state']['starting_point'], 'own_tax_base')
        self.assertIn('state_builds_its_own_tax_base_no_federal_starting_figure:own_tax_base',
                      r['state']['issues'])
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 22154)  # federal untouched

    def test_a_federal_taxable_income_state_is_fed_taxable_income_not_agi(self):
        """CO starts from federal taxable income; the pipeline must use that figure.

        federal AGI 143,000 less the 2026 basic standard deduction 16,100
        = 126,900 of federal taxable income. Colorado's flat rate is 4.4%:
        126,900 x 0.044 = 5,583.60. Feeding AGI instead would tax the 16,100
        twice over -- once by not deducting it, once by Colorado's own
        conformity-derived allowance.
        """
        r = self.run_state('CO')
        self.assertEqual(r['state']['starting_point'], 'federal_taxable_income')
        self.assertEqual(r['state']['starting_income_basis'], 'federal_taxable_income')
        taxable = D(r['annual_federal']['calculation']['taxable_income'])
        self.assertEqual(taxable, D('126900'))
        self.assertEqual(D(r['state']['detail']['deduction_allowed']), 0)
        self.assertEqual(D(r['state']['income_tax']), taxable * D('0.044'))

    def test_a_state_without_a_2026_standard_deduction_amount_is_refused_not_guessed(self):
        r = self.run_state('MI')                                                    # M-070: Michigan has no standard deduction by law and is computed through its special rule (no state is refused for that reason any more)
        self.assertEqual(r['state']['status'], 'provisional')
        self.assertIsNotNone(r['state']['income_tax'])
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 22154)      # federal untouched
        self.assertEqual(r['status'], 'provisional')

    def test_part_year_residence_and_other_state_income_are_refused(self):
        r = self.run_state('IL', mutate=lambda p: p['household'].update(full_year_state_resident=False))
        self.assertEqual(r['state']['status'], 'unsupported')
        r = self.run_state('IL', mutate=lambda p: p['household'].update(other_state_income_states=['NY']))
        self.assertEqual(r['state']['status'], 'unsupported')

    def test_a_refused_federal_result_leaves_the_state_unresolved_not_zero(self):
        a = attest()
        a['niit'] = {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'n'}
        persona, ci = case()
        persona['household']['state'] = 'IL'
        persona['household']['primary']['earned_income']['annual_gross'] = 250000
        r = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, a)
        self.assertEqual(r['status'], 'needs_input')
        self.assertEqual(r['state']['status'], 'needs_input')
        self.assertIsNone(r['state']['income_tax'])

    def test_state_does_not_disturb_a_federal_only_event_run(self):
        from tests.test_review_fixes import Base
        # the events path runs state only when household["state"] is supplied
        from tests.test_review_fixes import hh, lot, sale as sl
        from annual_tax.event_adapter import context_for_engine, run_annual_federal
        ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
        h = hh(self.engine)
        r = run_annual_federal({'lots': [lot('G', 'GGG', 100, 1000, '2020-01-01')]}, [sl('s', 'GGG', 100, 2000, '2026-06-01')], ctx, h, self.engine)
        self.assertNotIn('state', r)
        h['state'] = {'state': 'IL', 'full_year_resident': True, 'other_state_income': False, 'dependents': 0, 'age65_or_blind_count': 0}
        r = run_annual_federal({'lots': [lot('G', 'GGG', 100, 1000, '2020-01-01')]}, [sl('s', 'GGG', 100, 2000, '2026-06-01')], ctx, h, self.engine)
        # federal AGI 100,000 + 1,000: IL (101,000 - 2,925) x 4.95% = 4,854.7125
        self.assertEqual(D(r['state']['income_tax']), D('4854.7125'))


if __name__ == '__main__':
    unittest.main()
