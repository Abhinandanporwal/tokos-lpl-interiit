"""Independent source-based helper checks; these are not complete returns.

2026 rate schedules and gain thresholds: IRS Rev. Proc. 2025-32,
sections 3.01 and 3.03, https://www.irs.gov/irb/2025-45_IRB.
NIIT: IRC 1411 and https://www.irs.gov/individuals/net-investment-income-tax.
Sources provide the rates and thresholds; the arithmetic below is hand-derived.
"""
from decimal import Decimal as D
from pathlib import Path
import unittest

from annual_tax.core import Component
from annual_tax.federal import (bracket_tax, niit_from_tax_bases,
                                ordinary_schedule, parameter, preferential_tax)
from annual_tax.policy import Policy


class OfficialGoldenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = Policy(Path(__file__).resolve().parents[1] / 'TAX_DATA_STANDARD')

    def test_2026_single_ordinary_marginal_schedule(self):
        # IRS Table 3: 12,400 * 10% = 1,240; next dollar * 12%.
        # At 50,400: 1,240 + (50,400 - 12,400) * 12% = 5,800.
        # At 105,700: 5,800 + (105,700 - 50,400) * 22% = 17,966.
        # Rate-schedule result only; it is not the under-$100k tax table.
        schedule = ordinary_schedule(self.policy, 'single')
        for income, expected in (('12400', '1240'), ('12401', '1240.12'),
                                 ('50400', '5800'), ('105700', '17966')):
            with self.subTest(taxable_income=income):
                self.assertEqual(bracket_tax(D(income), schedule), D(expected))

    def test_2026_single_gain_stack_crosses_both_thresholds(self):
        result = Component()
        low = parameter(self.policy, result, ['ltcg_zero_rate_max_taxable_income'], 'single', 'usd')
        high = parameter(self.policy, result, ['ltcg_fifteen_rate_max_taxable_income'], 'single', 'usd')
        rates = [parameter(self.policy, result, [name], 'not_applicable', 'fraction')
                 for name in ('qdcg_worksheet_line9_rate', 'qdcg_worksheet_line18_rate',
                              'qdcg_worksheet_line21_rate')]
        self.assertEqual((low, high), (D('49450'), D('545500')))
        # Ordinary 49,449 + preferential 2: 1 at 0%, 1 at 15% = 0.15.
        first = preferential_tax(D('49449'), D('2'), low, high, *rates)
        self.assertEqual(first['tax'], D('0.15'))
        self.assertEqual((first['zero_rate_amount'], first['fifteen_rate_amount']), (D(1), D(1)))
        # Ordinary 545,499 + preferential 2: 1 at 15%, 1 at 20% = 0.35.
        second = preferential_tax(D('545499'), D('2'), low, high, *rates)
        self.assertEqual(second['tax'], D('0.35'))
        self.assertEqual((second['fifteen_rate_amount'], second['twenty_rate_amount']), (D(1), D(1)))

    def test_niit_uses_smaller_of_investment_income_and_magi_excess(self):
        # Single threshold 200,000, rate 3.8%: min(20,000, 10,000) *.038 = 380.
        # MFJ threshold 250,000: min(5,000, 20,000) *.038 = 190.
        # MFS threshold 125,000: min(20,000, 0) *.038 = 0.
        for filing, magi, investment, expected in (
            ('single', '210000', '20000', '380'),
            ('mfj', '270000', '5000', '190'),
            ('mfs', '125000', '20000', '0'),
        ):
            with self.subTest(filing=filing):
                result = niit_from_tax_bases(D(magi), D(investment), filing, self.policy)
                self.assertEqual(result.values['tax'], D(expected))


if __name__ == '__main__':
    unittest.main()
