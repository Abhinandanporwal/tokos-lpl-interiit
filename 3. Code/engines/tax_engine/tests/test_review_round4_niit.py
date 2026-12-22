"""NIIT computed by the engine in one pass (niit.applicability = "computed"). Owners: Person 2 (annual_federal_v1.py), Person 3 (event_adapter.py,
persona_ci_bridge.py). Hand figures from the 2026 tables (NIIT 3.8% of the smaller of MAGI over the threshold and net investment income; thresholds
200,000 single / 250,000 joint). Conventions (ASSUMPTIONS R-18): MAGI is AGI; net capital gain is floored at zero; taxable Social Security raises MAGI
but is not investment income; investment income expenses are not represented."""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from tests.test_review_fixes import Base, lot, sale
from tests.test_review_senior import annual_facts

COMPUTED = {'applicability': 'computed', 'magi': None, 'investment_income': '0', 'source_id': 'n'}


class ComputedAtTheCalculator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def facts(self, income, qd='0', other='0', **kw):
        f = annual_facts(self.engine, 'single', income)
        f['income']['qualified_dividends'] = qd
        f['niit'] = dict(COMPUTED, investment_income=other)
        f.update(kw)
        return f

    def test_qualified_dividends_and_other_investment_income(self):
        # AGI 265,000; NII = 5,000 qualified + 3,000 other = 8,000; excess 65,000 -> 3.8% x 8,000 = 304
        r = self.engine.calculate_annual_federal_v1(self.facts('265000', qd='5000', other='3000'))
        self.assertEqual(r['status'], 'provisional', r['issues'])
        self.assertEqual(D(r['calculation']['niit']), 304)

    def test_the_smaller_of_the_excess_and_the_income(self):
        # AGI 210,000, NII 30,000: excess 10,000 -> 380
        r = self.engine.calculate_annual_federal_v1(self.facts('210000', qd='30000'))
        self.assertEqual(D(r['calculation']['niit']), 380)

    def test_a_gain_counts_and_a_loss_does_not_reduce_it_below_zero(self):
        ev = lambda g: [{'event_id': 'e', 'scope_id': 'r', 'owner_id': 'primary', 'account_id': 'A1', 'date': '2026-06-01', 'character': 'long_term',
                         'adjusted_gain': g, 'source_id': 's'}]
        r = self.engine.calculate_annual_federal_v1(self.facts('150000', capital_events=ev('100000')))
        self.assertEqual(D(r['calculation']['niit']), 1900)             # AGI 250,000: 3.8% x min(100,000, 50,000)
        r = self.engine.calculate_annual_federal_v1(self.facts('250000', capital_events=ev('-5000')))
        self.assertEqual(D(r['calculation']['niit']), 0)                # net gain floored at zero (a 3,000 deduction applies)

    def test_below_the_threshold_it_is_zero_and_says_so(self):
        r = self.engine.calculate_annual_federal_v1(self.facts('150000', qd='5000'))
        self.assertEqual(D(r['calculation']['niit']), 0)

    def test_missing_other_investment_income_is_not_zero(self):
        f = self.facts('265000')
        f['niit']['investment_income'] = None
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'needs_input')

    def test_magi_must_not_be_supplied(self):
        f = self.facts('265000')
        f['niit']['magi'] = '265000'
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'needs_input')

    def test_the_total_matches_an_explicit_applies(self):
        a = self.engine.calculate_annual_federal_v1(self.facts('265000', qd='5000', other='3000'))
        f = self.facts('265000', qd='5000')
        f['niit'] = {'applicability': 'applies', 'magi': '265000', 'investment_income': '8000', 'source_id': 'n'}
        b = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(D(a['bounded_federal_tax']), D(b['bounded_federal_tax']))


class ComputedOnTheEventsPath(Base):
    def run_computed(self, lots, evs, noncap, extra=None):
        niit = dict(COMPUTED)
        niit.update(extra or {})
        return self.run_year(lots, evs, noncap=noncap, niit=niit)

    def test_one_pass_gain_plus_event_dividends(self):
        # the review's example: wages 240,000 + 20,000 long-term gain + 5,000 ordinary dividends: AGI 265,000, NII 25,000, excess 65,000 -> 950
        d = {'event_id': 'd', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': 'SSS', 'effective_date': '2026-06-15',
             'tax_bucket': 'taxable', 'components': [{'character': 'ordinary_dividend', 'amount': '5000'}]}
        lots = [lot('L', 'SSS', 100, 1000, '2020-01-01'), lot('G', 'GGG', 100, 1000, '2020-01-01')]
        r = self.run_computed(lots, [d, sale('s', 'GGG', 100, 21000, '2026-06-01')], '240000')
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        self.assertEqual(D(r['annual_federal']['calculation']['niit']), 950)

    def test_the_700k_scenario_in_one_pass(self):
        # wages 150,000 + S&P sale gain 150,000 + annuity surrender gain 50,000 + Roth conversion 50,000: AGI 400,000; NII = 150,000 + 50,000
        evs = [sale('s', 'SPX', 1000, 400000, '2026-03-01'),
               {'event_id': 'a', 'event_type': 'annuity_surrender', 'owner_id': 'owner-a', 'account_id': 'ANN', 'effective_date': '2026-03-02',
                'amount_received': '200000', 'investment_in_contract_before': '150000'},
               {'event_id': 'r', 'event_type': 'ira_distribution', 'owner_id': 'owner-a', 'account_id': 'IRA', 'effective_date': '2026-03-03',
                'distributions': '0', 'conversions': '50000', 'year_end_value': '50000', 'basis': '0'}]
        from tests.test_review_fixes import hh
        from annual_tax.event_adapter import context_for_engine, run_annual_federal
        h = hh(self.engine, noncap='150000')
        h['coverage']['accounts'] = ['acct-a', 'ANN', 'IRA']
        h['niit'] = dict(COMPUTED)
        h['wash_status'].update(coverage_start='2026-01-01', coverage_end='2027-01-31')
        ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
        r = run_annual_federal({'lots': [lot('SP', 'SPX', 1000, 250000, '2018-01-01')]}, evs, ctx, h, self.engine)
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        self.assertEqual(D(r['annual_federal']['calculation']['niit']), 7600)        # 3.8% x min(200,000, 400,000 - 200,000)
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 81404)      # 73,804 regular + 7,600

    def test_a_qualified_annuity_can_be_excluded_by_event_id(self):
        evs = [{'event_id': 'a', 'event_type': 'annuity_surrender', 'owner_id': 'owner-a', 'account_id': 'ANN', 'effective_date': '2026-03-02',
                'amount_received': '60000', 'investment_in_contract_before': '10000'}]
        from tests.test_review_fixes import hh
        from annual_tax.event_adapter import context_for_engine, run_annual_federal
        ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
        for qualified, expected in ((False, 1520), (True, 0)):        # gain 50,000 on AGI 220,000: excess 20,000 -> min(50,000, 20,000) x 3.8% = 760... see below
            h = hh(self.engine, noncap='170000')
            h['coverage']['accounts'] = ['acct-a', 'ANN']
            h['niit'] = dict(COMPUTED, **({'qualified_annuity_events': ['a']} if qualified else {}))
            r = run_annual_federal({'lots': []}, evs, ctx, h, self.engine)
            self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
            # AGI 220,000, excess over 200,000 = 20,000; NII 50,000 -> 3.8% x 20,000 = 760
            self.assertEqual(D(r['annual_federal']['calculation']['niit']), 0 if qualified else 760)

    def test_explicit_not_applicable_is_still_refused_over_the_threshold(self):
        r = self.run_year([lot('G', 'GGG', 100, 1000, '2020-01-01')], [sale('s', 'GGG', 100, 101000, '2026-06-01')], noncap='150000')
        self.assertEqual(r['status'], 'needs_input')


class ComputedThroughThePersonaPath(unittest.TestCase):
    def test_persona_streams_feed_the_computation(self):
        import json
        from pathlib import Path
        from tests.test_team3_persona_ci_bridge import attest
        engine = AnnualTaxEngine()
        root = Path(__file__).resolve().parents[1] / 'examples' / 'scenario_matrix' / '02'
        persona = json.loads((root / 'persona.json').read_text(encoding='utf-8'), parse_float=D)
        ci = json.loads((root / 'ci.json').read_text(encoding='utf-8'), parse_float=D)
        a = attest(persona_investment_streams='use_persona')
        a['niit'] = dict(COMPUTED)
        a['wash_status'] = {'coverage_start': '2026-10-01', 'coverage_end': '2027-01-31', 'source_id': 'w'}
        r = engine.calculate_persona_ci_annual_federal_v1(persona, ci, [], engine.run_context_v1(2026), a)
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        # income 140,000 + 80,000 wages + 2,000 interest + 40,000 qualified dividends = 262,000 (joint threshold 250,000):
        # NII = 40,000 qualified + 2,000 interest = 42,000; excess 12,000 -> 3.8% x 12,000 = 456; regular tax 37,180
        self.assertEqual(D(r['annual_federal']['calculation']['niit']), 456)
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 37636)


if __name__ == '__main__':
    unittest.main()
