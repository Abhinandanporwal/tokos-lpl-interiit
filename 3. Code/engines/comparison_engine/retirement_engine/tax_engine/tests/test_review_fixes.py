"""Regression tests for the fixes made after the independent review (independent_review/REPORT.md).

Every expected value below was worked by hand from the supplied tables BEFORE the fix was written; none was taken from the engine.
Owner of the code under test is named in each class docstring.
"""
import copy
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import context_for_engine, run_annual_federal
from tests.new_ci_fixture import make_case
from tests.test_team3_event_adapter import household


def lot(i, asset, units, basis, acq, **kw):
    d = {'lot_id': i, 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': asset, 'units': str(units), 'basis': str(basis),
         'acquisition_date': acq, 'how_acquired': 'purchase'}
    d.update(kw)
    return d


def sale(i, asset, units, proceeds, date):
    return {'event_id': i, 'event_type': 'sale', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': asset,
            'effective_date': date, 'units': str(units), 'gross_proceeds': str(proceeds)}


def buy(i, asset, units, amount, date):
    return {'event_id': i, 'event_type': 'purchase', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': asset,
            'effective_date': date, 'lot_id': 'N' + i, 'units': str(units), 'gross_amount': str(amount)}


def hh(engine, year=2026, noncap='100000', **patch):
    h = household(engine)
    h['coverage'].update({'start_date': f'{year}-01-01', 'end_date': f'{year}-12-31'})
    h['wash_status'].update({'coverage_start': f'{year - 1}-12-01', 'coverage_end': f'{year + 1}-01-31'})
    h['income'].update({'noncapital_income': noncap, 'qualified_dividends': '0'})
    h['niit'] = {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'n'}
    h['credits']['nonrefundable_eligible'] = '0'
    h['other_taxes'].update({'pre_credit': '0', 'post_credit_excluding_niit': '0'})
    for k, v in patch.items():
        h[k] = v
    return h


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_year(self, lots, events, year=2026, **kw):
        ctx = context_for_engine(self.engine, year, law_year=2026, dollar_basis='nominal_usd')
        return run_annual_federal({'lots': lots}, events, ctx, hh(self.engine, year, **kw), self.engine)


class CostDataAbsent(Base):
    """C0. Owner: Person 3 (engine.py)."""

    def test_missing_cost_data_does_not_crash_the_tax_result(self):
        persona, ci = make_case()
        engine = AnnualTaxEngine()

        def missing():
            raise FileNotFoundError('simulated: ASSET_DATA_V2 absent')
        engine._cost_data = missing
        result = engine.calculate(persona, ci)
        self.assertIsNone(result['portfolio_costs'])
        self.assertIs(result['cost_data_available'], False)
        self.assertIn('cost_data_unavailable', [a.get('code') for a in result['assumptions'] if isinstance(a, dict)])
        self.assertIn('finality_status', result)

    def test_scenario_method_names_the_missing_data(self):
        persona, ci = make_case()
        engine = AnnualTaxEngine()

        def missing():
            raise FileNotFoundError('simulated')
        engine._cost_data = missing
        with self.assertRaises(FileNotFoundError):
            engine.calculate_portfolio_scenario_v1(persona, ci, {'event_year': 2026, 'return_scope_id': persona['persona_id']},
                                                   {'event_year': 2026})


class MultiYearChain(Base):
    """C3. Owner: Person 1 (lot_ledger.py)."""

    def test_carry_out_is_accepted_unchanged_as_next_years_opening_state(self):
        # Year 1: lot bought 2026-01-15 (basis 10000) sold at a loss, re-bought 9 days later (wash): replacement lot holding tacked to 2026-01-15.
        y1 = self.run_year([lot('P', 'SSS', 100, 10000, '2026-01-15')],
                           [sale('s', 'SSS', 100, 5000, '2026-06-01'), buy('b', 'SSS', 100, 5000, '2026-06-10')])
        self.assertEqual(y1['status'], 'provisional')
        carried = y1['carry_out']['remaining_lots']
        self.assertEqual(carried[0]['holding_start'], '2026-01-15')
        # Year 2: the emitted lots go in UNCHANGED. Sale 2027-01-20 for 13000 against adjusted basis 10000: gain 3000, long-term only because of the tack.
        y2 = self.run_year(carried, [sale('s2', 'SSS', 100, 13000, '2027-01-20')], year=2027)
        self.assertEqual(y2['status'], 'provisional', y2['issues'])
        cap = y2['annual_federal']['capital']
        self.assertEqual((D(cap['short_net']), D(cap['long_net'])), (0, 3000))

    def test_a_flagged_lot_still_refuses_after_the_round_trip(self):
        # 30 units sold at a loss, 100 re-bought: the replacement lot is only partly matched -> holding period unsupported (flag).
        y1 = self.run_year([lot('L', 'SSS', 100, 10000, '2025-01-01')],
                           [sale('s', 'SSS', 30, 1500, '2026-06-01'), buy('b', 'SSS', 100, 5000, '2026-06-10')])
        carried = y1['carry_out']['remaining_lots']
        flagged = [l for l in carried if l['holding_flag']]
        self.assertTrue(flagged, carried)
        units = sum(D(l['units']) for l in carried)
        y2 = self.run_year(carried, [sale('s2', 'SSS', units, 9000, '2027-02-01')], year=2027)
        self.assertEqual(y2['status'], 'needs_input')
        self.assertIn('term_not_established', [i['code'] for i in y2['issues']])

    def test_holding_flag_must_be_text_or_null(self):
        bad = self.run_year([lot('L', 'SSS', 100, 1000, '2020-01-01', holding_flag=5)], [])
        self.assertEqual(bad['status'], 'needs_input')


class GainOnlySaleNeedsNoWashCoverage(Base):
    """M1. Owner: Person 2 (annual_federal_v1.py) and Person 3 (event_adapter.py)."""

    def short_window(self, evs, lots, year=2026):
        return self.run_year(lots, evs, year=year, wash_status={'coverage_start': f'{year}-01-01', 'coverage_end': f'{year}-12-31', 'source_id': 'w'})

    def test_a_gain_on_december_31_is_not_refused(self):
        # gain 1000: a gain cannot be a wash sale, so no replacement window is needed.
        r = self.short_window([sale('s', 'TTT', 100, 2000, '2026-12-31')], [lot('L', 'TTT', 100, 1000, '2020-01-01')])
        self.assertEqual(r['status'], 'provisional', r['annual_federal'] and r['annual_federal']['issues'])
        # hand: taxable 100000 + 1000 - 16100 = 84900; ordinary 83900 -> 13170; LT 1000 at 15% = 150 -> 13320
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 13320)

    def test_a_gain_on_january_2_is_not_refused(self):
        r = self.short_window([sale('s', 'TTT', 100, 2000, '2026-01-02')], [lot('L', 'TTT', 100, 1000, '2020-01-01')])
        self.assertEqual(r['status'], 'provisional')

    def test_a_loss_on_december_20_is_still_refused_without_january_coverage(self):
        r = self.short_window([sale('s', 'SSS', 100, 5000, '2026-12-20')], [lot('L', 'SSS', 100, 10000, '2025-01-01')])
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('wash_sale_window_coverage_incomplete', r['annual_federal']['issues'])

    def test_a_wash_adjusted_loss_labelled_no_loss_still_needs_january_coverage(self):
        # Case A in miniature: S2 sells 60 units at a loss and 30 are re-bought, so the replacement lot carries a 900 basis adjustment.
        # Selling 20 of it on 2026-12-20 for 1,300 looks like a gain (raw basis 1,000) but the adjusted basis is 1,600: a LOSS of 300.
        lots = [lot('B1', 'BBB', 60, 6000, '2025-01-10')]
        evs = [sale('S2', 'BBB', 60, 4200, '2026-09-10'), buy('P1', 'BBB', 30, 1500, '2026-09-25'), sale('S3', 'BBB', 20, 1300, '2026-12-20')]
        r = self.short_window(evs, lots)
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('wash_sale_window_coverage_incomplete', r['annual_federal']['issues'])

    def test_a_caller_cannot_exempt_a_loss_by_setting_the_flag(self):
        from tests.test_review_senior import annual_facts
        ev = [{'event_id': 'e', 'scope_id': 'r', 'owner_id': 'primary', 'account_id': 'A1', 'date': '2026-12-20', 'character': 'short_term',
               'adjusted_gain': '-300', 'source_id': 's', 'wash_not_applicable': True}]
        f = annual_facts(self.engine, 'single', '50000', events=ev)
        f['wash_status'].update(coverage_start='2026-01-01', coverage_end='2026-12-31')
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('wash_sale_window_coverage_incomplete', r['issues'])

    def test_one_gain_lot_and_one_loss_lot_in_one_sale_still_needs_coverage(self):
        lots = [lot('G', 'SSS', 100, 1000, '2020-01-01'), lot('Lo', 'SSS', 100, 9000, '2021-01-01')]
        r = self.short_window([sale('s', 'SSS', 200, 10000, '2026-12-20')], lots)
        self.assertEqual(r['status'], 'needs_input')


if __name__ == '__main__':
    unittest.main()
