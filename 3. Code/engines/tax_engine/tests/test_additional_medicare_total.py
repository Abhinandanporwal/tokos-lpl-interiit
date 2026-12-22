"""Additional Medicare Tax (Form 8959) inside the annual federal total (18 Nov 2026).

Every expected figure is worked by hand from two sourced facts: the rate 0.9% and the threshold of the filing status (2026, tier 1 rows FED-11 and LAW-04:
single 200,000, married joint 250,000, married separate 125,000, head of household 200,000, qualifying surviving spouse 200,000).
    Part I   0.9% x (Medicare wages - threshold) when positive
    Part II  SE net earnings (a loss counts as 0), reduced by max(0, threshold - wages), times 0.9%
The tax is Schedule 2 Part II: it is added AFTER the nonrefundable credits, so a credit never reduces it.
"""
import unittest
from decimal import Decimal as D

from annual_tax.annual_return import AnnualReturnError, calculate_annual_return_v1
from annual_tax.engine import AnnualTaxEngine
from annual_tax.federal_taxes.additional_medicare import AdditionalMedicareError, additional_medicare_tax_v1
from tests.test_annual_return import annual_facts, self_employment_facts


def am(wages='0', se='0', rrta='0', **over):
    rec = {'schema_version': 'additional_medicare_facts_v1', 'tax_year': 2026, 'medicare_wages': wages, 'se_net_earnings': se, 'railroad_compensation': rrta}
    rec.update(over)
    return rec


class AdditionalMedicareTotal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_return(self, record=None, filing='single', se=None, credits='0'):
        facts = annual_facts(self.engine, filing_status=filing)
        facts['credits'] = dict(facts['credits'], nonrefundable_eligible=credits)
        if record is not None:
            facts['additional_medicare'] = record
        if se is not None:
            facts['self_employment'] = se
        return calculate_annual_return_v1(facts, self.engine)

    def tax_of(self, record, filing='single'):
        return additional_medicare_tax_v1(record, self.engine.policy, filing)

    # ------------------------------------------------------------------ the amount, status by status
    def test_single_over_threshold(self):
        # (250,000 - 200,000) x 0.009 = 450
        self.assertEqual(self.tax_of(am('250000'))['additional_medicare_tax'], D('450'))

    def test_each_filing_status_uses_its_own_threshold(self):
        # married joint 300,000 - 250,000 = 50,000 -> 450; married separate 130,000 - 125,000 = 5,000 -> 45; head of household 210,000 - 200,000 = 10,000 -> 90; surviving spouse 205,000 - 200,000 = 5,000 -> 45
        for filing, wages, expected in (('mfj', '300000', '450'), ('mfs', '130000', '45'), ('hoh', '210000', '90'), ('qss', '205000', '45'), ('single', '210000', '90')):
            self.assertEqual(self.tax_of(am(wages), filing)['additional_medicare_tax'], D(expected), filing)

    def test_at_and_below_the_threshold_nothing_is_due(self):
        self.assertEqual(self.tax_of(am('200000'))['additional_medicare_tax'], D('0'))
        self.assertEqual(self.tax_of(am('199999'))['additional_medicare_tax'], D('0'))
        self.assertEqual(self.tax_of(am('0'))['additional_medicare_tax'], D('0'))

    def test_wages_and_self_employment_share_one_threshold(self):
        # wages 150,000 + SE net earnings 100,000: Part II base = 100,000 - (200,000 - 150,000) = 50,000 -> 450 (the same as 250,000 of wages)
        self.assertEqual(self.tax_of(am('150000', '100000'))['additional_medicare_tax'], D('450'))
        # wages over the threshold by 20,000 and SE 100,000: 20,000 + 100,000 = 120,000 -> 1,080
        self.assertEqual(self.tax_of(am('220000', '100000'))['additional_medicare_tax'], D('1080'))
        # SE only, 230,000: (230,000 - 200,000) x 0.009 = 270
        self.assertEqual(self.tax_of(am('0', '230000'))['additional_medicare_tax'], D('270'))

    def test_a_self_employment_loss_is_entered_as_zero(self):
        # Form 8959 line 8: the loss does not reduce the tax on wages. 300,000 wages -> (300,000 - 200,000) x 0.009 = 900 (NOT 450)
        r = self.tax_of(am('300000', '-50000'))
        self.assertEqual(r['additional_medicare_tax'], D('900'))
        self.assertIn('se_loss_counted_as_zero', [a['code'] for a in r['assumptions']])

    # ------------------------------------------------------------------ inside the annual total
    def test_the_total_rises_by_exactly_the_tax(self):
        without = self.run_return()
        with_am = self.run_return(am('250000'))
        self.assertEqual(Decimal_of(with_am['total_tax']) - Decimal_of(without['total_tax']), D('450'))
        self.assertEqual(with_am['components']['additional_medicare_tax']['additional_medicare_tax'], D('450'))
        self.assertEqual(with_am['placement']['additional_medicare_tax'], 'post_credit')

    def test_a_nonrefundable_credit_does_not_reduce_it(self):
        base_c = self.run_return(credits='1000')
        with_c = self.run_return(am('250000'), credits='1000')
        self.assertEqual(Decimal_of(with_c['total_tax']) - Decimal_of(base_c['total_tax']), D('450'))

    def test_joint_return_uses_the_combined_wages(self):
        # two earners with 150,000 each: 300,000 combined over 250,000 -> 450 (neither spouse alone is over 200,000)
        out = self.run_return(am('300000'), filing='mfj')
        self.assertEqual(out['components']['additional_medicare_tax']['additional_medicare_tax'], D('450'))

    def test_net_earnings_can_come_from_the_self_employment_component(self):
        # profit 150,000 x 0.9235 = 138,525 of net earnings; wages 100,000: (100,000 + 138,525 - 200,000) x 0.009 = 346.725
        out = self.run_return(am('100000', 'from_self_employment'), se=self_employment_facts('150000'))
        self.assertEqual(out['components']['additional_medicare_tax']['additional_medicare_tax'], D('346.725'))
        without = self.run_return(se=self_employment_facts('150000'))
        self.assertEqual(Decimal_of(out['total_tax']) - Decimal_of(without['total_tax']), D('346.725'))

    def test_absent_record_changes_nothing(self):
        # no 'additional_medicare' key = the caller asserts the tax does not arise: the total is what it was before this component existed
        out = self.run_return()
        self.assertNotIn('additional_medicare_tax', out['components'])
        self.assertIsNotNone(out['total_tax'])

    # ------------------------------------------------------------------ refusals: a null is never a zero
    def test_unknown_inputs_block_the_total(self):
        for rec in (am(None), am('250000', None)):
            out = self.run_return(rec)
            self.assertIsNone(out['total_tax'], rec)
            self.assertEqual(out['status'], 'needs_input')
            self.assertIsNone(out['components']['additional_medicare_tax']['additional_medicare_tax'])

    def test_from_self_employment_without_that_component_blocks(self):
        out = self.run_return(am('100000', 'from_self_employment'))
        self.assertIsNone(out['total_tax'])

    def test_railroad_compensation_is_not_supported(self):
        out = self.run_return(am('250000', '0', '1000'))
        self.assertIsNone(out['total_tax'])
        self.assertEqual(out['components']['additional_medicare_tax']['status'], 'unsupported')

    # ------------------------------------------------------------------ the record itself
    def test_malformed_records_are_rejected(self):
        for bad in (am(wages=250000.5), am(wages=True), am(tax_year=2025), am(wages='-1'), {**am(), 'extra': 1}, {**am(), 'schema_version': 'other'}, 'not a dict'):
            with self.assertRaises(AdditionalMedicareError, msg=str(bad)):
                additional_medicare_tax_v1(bad, self.engine.policy, 'single')

    def test_a_non_decimal_amount_is_refused_by_the_assembly_too(self):
        facts = annual_facts(self.engine)
        facts['additional_medicare'] = am(wages='abc')
        with self.assertRaises(AdditionalMedicareError):
            calculate_annual_return_v1(facts, self.engine)


def Decimal_of(x):
    return D(str(x))


if __name__ == '__main__':
    unittest.main()
