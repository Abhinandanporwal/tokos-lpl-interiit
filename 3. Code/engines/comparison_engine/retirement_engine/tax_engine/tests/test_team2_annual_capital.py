"""Annual capital netting against explicit final facts and selected 2026 policy."""
from datetime import date
from decimal import Decimal as D
from pathlib import Path
import unittest

from annual_tax.capital_tax import calculate_capital_year
from annual_tax.policy_catalog import load_policy_bundle


def event(event_id, term, amount, year=2010, scope='return-a'):
    return {'event_id': event_id, 'scope_id': scope, 'date': date(year, 6, 1),
            'character': term, 'adjusted_gain': D(amount)}


class AnnualCapitalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = load_policy_bundle(Path(__file__).resolve().parents[1] /
                                        'docs/team2/federal_2026_p2_06.json')

    def calculate(self, events, **changes):
        values = {'events': events, 'event_year': 2010, 'return_scope_id': 'return-a',
                  'prior_short_loss': D(0), 'prior_long_loss': D(0),
                  'taxable_income': D(10000), 'filing_status': 'single', 'policy': self.policy,
                  'coverage_complete': True, 'wash_adjustments_final': True,
                  'pending_wash_sales': False, 'worksheet_applicability_confirmed': True}
        values.update(changes)
        return calculate_capital_year(**values)

    def test_cross_net_loss_and_deduction(self):
        # ST -5000 + LT 1000 = -4000; 3000 deduction; ST carry = 1000.
        result = self.calculate([event('s', 'short_term', '-5000'), event('l', 'long_term', '1000')])
        self.assertEqual((result['short_net'], result['long_net'], result['net_capital']),
                         (D(-5000), D(1000), D(-4000)))
        self.assertEqual(result['loss_deduction'], D(3000))
        self.assertEqual(result['carryovers'], {'short_term': D(1000), 'long_term': D(0)})
        self.assertEqual((result['event_year'], result['law_year']), (2010, 2026))

    def test_prior_carryovers_and_loss_characters(self):
        # ST: 1000-2000=-1000, LT: -3000-1000=-4000.
        # Deduction 3000 uses ST 1000 then LT 2000; remaining LT 2000.
        result = self.calculate([event('a', 'short_term', '1000'), event('b', 'long_term', '-3000')],
                                prior_short_loss=D(2000), prior_long_loss=D(1000))
        self.assertEqual(result['carryovers'], {'short_term': D(0), 'long_term': D(2000)})

    def test_negative_taxable_income_limits_loss_used(self):
        # Net loss 4000, deduction 3000; worksheet uses max(0,-2000+3000)=1000.
        # ST carry: 5000 - LT gain 1000 - used 1000 = 3000.
        result = self.calculate([event('s', 'short_term', '-5000'), event('l', 'long_term', '1000')],
                                taxable_income=D(-2000))
        self.assertEqual(result['carryovers'], {'short_term': D(3000), 'long_term': D(0)})

    def test_mfs_uses_selected_limit(self):
        # 5000 - selected MFS limit 1500 = 3500 ST loss carried forward.
        result = self.calculate([event('s', 'short_term', '-5000')], filing_status='mfs')
        self.assertEqual((result['loss_deduction'], result['carryovers']['short_term']), (D(1500), D(3500)))

    def test_gains_cross_net_and_empty_complete_year(self):
        result = self.calculate([event('s', 'short_term', '5000'), event('l', 'long_term', '-1000')])
        self.assertEqual((result['ordinary_gain'], result['preferential_gain']), (D(4000), D(0)))
        self.assertEqual(self.calculate([])['carryovers'], {'short_term': D(0), 'long_term': D(0)})

    def test_section_1256_gain_uses_policy_split_before_netting(self):
        # IRC 1256(a)(3): 1000 gain -> 400 ST and 600 LT.
        result = self.calculate([event('s1256', 'section_1256_gain', '1000')])
        self.assertEqual((result['short_net'], result['long_net']), (D(400), D(600)))
        self.assertEqual((result['ordinary_gain'], result['preferential_gain']), (D(400), D(600)))

    def test_section_1256_loss_is_refused_pending_carryback_election(self):
        # A section 1256 net loss may require a carryback-election decision.
        with self.assertRaises(ValueError):
            self.calculate([event('s1256', 'section_1256_gain', '-1000')])

    def test_unknown_or_pending_facts_never_certify_result(self):
        for change in ({'coverage_complete': False}, {'wash_adjustments_final': False},
                       {'pending_wash_sales': True}, {'worksheet_applicability_confirmed': False},
                       {'events': None}, {'prior_short_loss': None}):
            kwargs = {'events': [event('s', 'short_term', '-5000')]}
            kwargs.update(change)
            with self.subTest(change=change):
                result = self.calculate(**kwargs)
                self.assertIsNone(result['carryovers'])
                self.assertNotEqual(result['status'], 'complete')

    def test_missing_taxable_income_defers_only_carryover(self):
        result = self.calculate([event('s', 'short_term', '-5000')], taxable_income=None)
        self.assertEqual(result['loss_deduction'], D(3000))
        self.assertIsNone(result['carryovers'])
        self.assertEqual(result['status'], 'needs_input')

    def test_duplicate_wrong_year_scope_and_unsupported_character_rejected(self):
        for events in ([event('x', 'short_term', '1'), event('x', 'long_term', '2')],
                       [event('x', 'short_term', '1', year=2009)],
                       [event('x', 'short_term', '1', scope='other')],
                       [event('x', 'collectibles', '1')]):
            with self.subTest(events=events):
                with self.assertRaises(ValueError):
                    self.calculate(events)

    def test_rejects_inexact_or_negative_inputs_and_precision_loss(self):
        for change in ({'prior_short_loss': D(-1)}, {'prior_long_loss': float('nan')},
                       {'taxable_income': 1.5}, {'coverage_complete': 1}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    self.calculate([], **change)
        with self.assertRaises(ArithmeticError):
            self.calculate([event('a', 'short_term', '-1e50'), event('b', 'short_term', '-1')])
