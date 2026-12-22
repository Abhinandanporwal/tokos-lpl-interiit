"""Person 3: ledger -> annual federal bridge (annual_tax/event_adapter.py).

GOLDEN: the expected tax is Person 2's own hand-worked vector (tests/test_team2_annual_api.py): short-term -5000,
long-term +1000, single, other income 136000, basic standard deduction, NIIT 210000/20000 applies, other taxes as
below -> bounded federal tax 21934.000. The ledger events below are chosen only so that they produce exactly those
two gains; the expected number is not produced by the adapter or the ledger.
Synthetic mechanics fixtures: this proves wiring and gating, not tax-law correctness.
"""
import copy
import unittest
from decimal import Decimal

from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import build_annual_facts, check_run_context, context_for_engine, is_stale, run_annual_federal

YEAR = 2026
CTX = context_for_engine(AnnualTaxEngine(), YEAR)          # the full TEAM-V1 run context


def lot(lot_id, units, basis, acquired, asset='AAA', account='acct-a'):
    return {'lot_id': lot_id, 'owner_id': 'owner-a', 'account_id': account, 'asset_id': asset, 'units': units,
            'basis': basis, 'acquisition_date': acquired, 'how_acquired': 'purchase'}


def sale(event_id, date, units, proceeds, asset='AAA', account='acct-a'):
    return {'event_id': event_id, 'event_type': 'sale', 'owner_id': 'owner-a', 'account_id': account, 'asset_id': asset,
            'effective_date': date, 'units': units, 'gross_proceeds': proceeds}


def opening():
    return {'lots': [lot('S-LOT', '100', '10000', '2026-01-15', 'SSS'), lot('L-LOT', '10', '4000', '2020-01-01', 'LLL')]}


def events():
    return [sale('sale-a', '2026-06-01', '100', '5000', 'SSS'), sale('sale-b', '2026-07-01', '10', '5000', 'LLL')]


def household(engine):
    return {
        'event_income_disjoint': True, 'return_scope_id': 'return-a', 'filing_status': 'single',
        'coverage': {'start_date': '2026-01-01', 'end_date': '2026-12-31', 'owners': ['owner-a'], 'accounts': ['acct-a'],
                     'income_sources': ['earnings', 'capital'], 'complete': True, 'source_id': 'coverage-attestation'},
        'wash_status': {'coverage_start': '2026-05-02', 'coverage_end': '2026-07-31', 'source_id': 'wash-review'},
        'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'prior-return'},
        'income': {'noncapital_income': '136000', 'adjustments': '0', 'qualified_dividends': '0',
                   'scope_supported': True, 'source_id': 'annual-income'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'deduction-review'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 'worksheet-review'},
        'niit': {'applicability': 'applies', 'magi': '210000', 'investment_income': '20000', 'source_id': 'niit-review'},
        'credits': {'nonrefundable_eligible': '200', 'source_id': 'credits-review'},
        'other_taxes': {'pre_credit': '100', 'post_credit_excluding_niit': '1000', 'complete': True, 'source_id': 'other-taxes-review'},
    }


class EventAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_slice(self, opening_state=None, evs=None, hh=None, ctx=None):
        return run_annual_federal(opening_state or opening(), evs if evs is not None else events(), ctx or CTX,
                                  hh or household(self.engine), self.engine)

    def test_golden_two_sales_match_hand_worked_tax(self):
        res = self.run_slice()
        self.assertEqual(res['status'], 'provisional', res['issues'])
        self.assertEqual(res['annual_federal']['bounded_federal_tax'], '21934.000')
        self.assertIsNone(res['annual_federal']['federal_total'])          # never claimed final
        self.assertEqual(Decimal(res['annual_federal']['capital']['carryovers']['short_term']), 1000)
        self.assertEqual(res['policy_id'], self.engine.policy.selected_federal_bundle.identity)
        self.assertEqual({i['code'] for i in res['issues']}, {'wash_coverage_assumed_complete', 'niit_inputs_must_include_event_income'})

    def test_same_input_twice_is_identical_and_inputs_are_not_mutated(self):
        o, e, h = opening(), events(), household(self.engine)
        before = copy.deepcopy((o, e, h))
        first = run_annual_federal(o, e, CTX, h, self.engine)
        second = run_annual_federal(o, e, CTX, h, self.engine)
        self.assertEqual(first, second)
        self.assertEqual((o, e, h), before)

    def test_duplicate_income_guard_gives_no_total(self):
        h = household(self.engine)
        del h['event_income_disjoint']
        res = self.run_slice(hh=h)
        self.assertEqual(res['status'], 'needs_input')
        self.assertIsNone(res['annual_federal'])
        self.assertIn('possible_duplicate_income', [i['code'] for i in res['issues']])

    def test_invalid_ledger_batch_never_reaches_the_calculator(self):
        res = self.run_slice(evs=[sale('sale-x', '2026-06-01', '101', '5000', 'SSS')])      # sells more than held
        self.assertEqual(res['status'], 'needs_input')
        self.assertIsNone(res['annual_federal'])
        self.assertEqual(res['ledger']['status'], 'invalid')
        self.assertIn('ledger_not_processed', [i['code'] for i in res['issues']])

    def test_loss_fully_disallowed_by_replacement_leaves_no_short_term_loss(self):
        # replacement bought 9 days after the loss sale
        evs = events() + [{'event_id': 'buy-1', 'event_type': 'purchase', 'owner_id': 'owner-a', 'account_id': 'acct-a',
                           'asset_id': 'SSS', 'effective_date': '2026-06-10', 'lot_id': 'S-NEW', 'units': '100', 'gross_amount': '5000'}]
        res = self.run_slice(evs=evs)
        facts = res['annual_federal']
        # the loss was disallowed in full by the replacement (100 of 100 units re-bought within 30 days): no short-term loss
        self.assertEqual(res['ledger']['status'], 'processed')
        self.assertEqual(Decimal(facts['capital']['short_net']), 0)
        self.assertEqual(Decimal(facts['capital']['long_net']), 1000)

    def test_year_end_loss_with_uncovered_window_is_pending_and_gives_no_total(self):
        ctx = dict(CTX, wash_sale_coverage={'owner_ids': ['owner-a'], 'account_ids': ['acct-a'], 'complete_from': '2026-01-01',
                                            'complete_through': '2026-12-31', 'tax_advantaged_purchases_checked': True,
                                            'asserted_by': 'test-caller'})
        o = {'lots': [lot('S1', '100', '10000', '2026-01-15', 'SSS')]}
        h = household(self.engine)
        h['wash_status'].update(coverage_start='2026-11-20', coverage_end='2026-12-31')
        res = self.run_slice(o, [sale('s-dec', '2026-12-20', '100', '5000', 'SSS')], h, ctx)
        self.assertEqual(res['ledger']['finality'], 'provisional')
        self.assertTrue(res['carry_out']['pending_windows'])
        self.assertIn('wash_window_pending', [i['code'] for i in res['issues']])
        self.assertEqual(res['status'], 'needs_input')
        self.assertIsNone(res['annual_federal']['bounded_federal_tax'])

    def test_null_income_stays_null_not_zero(self):
        # return of capital is written off: the record has a null amount and the total must say so
        evs = events() + [{'event_id': 'div-1', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a',
                           'asset_id': 'SSS', 'effective_date': '2026-08-01', 'tax_bucket': 'taxable',
                           'components': [{'character': 'return_of_capital', 'amount': '50'}]}]
        res = self.run_slice(evs=evs)
        self.assertIn('income_amount_unavailable', [i['code'] for i in res['issues']])
        self.assertEqual(res['status'], 'needs_input')
        self.assertIsNone(res['annual_federal']['bounded_federal_tax'])

    def test_qualified_dividend_counts_in_agi_and_in_qualified(self):
        evs = events() + [{'event_id': 'div-2', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a',
                           'asset_id': 'SSS', 'effective_date': '2026-08-01', 'tax_bucket': 'taxable',
                           'components': [{'character': 'qualified_dividend', 'amount': '1000'},
                                          {'character': 'ordinary_dividend', 'amount': '250'}]}]
        from annual_tax.transactions import process_events
        batch = process_events(opening(), evs, CTX, self.engine.policy).to_dict()
        facts, issues, derived = build_annual_facts(batch, household(self.engine), CTX, 'p')
        self.assertEqual(facts['income']['noncapital_income'], '137250')       # 136000 + 1000 qualified + 250 ordinary
        self.assertEqual(facts['income']['qualified_dividends'], '1000')
        self.assertEqual(derived['qualified_dividends_from_events'], '1000')

    def test_capital_gain_distribution_nets_as_long_term_event(self):
        evs = events() + [{'event_id': 'cgd-1', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a',
                           'asset_id': 'SSS', 'effective_date': '2026-12-20', 'tax_bucket': 'taxable',
                           'components': [{'character': 'capital_gain_distribution', 'amount': '300'}]}]
        from annual_tax.transactions import process_events
        batch = process_events(opening(), evs, CTX, self.engine.policy).to_dict()
        facts, _, _ = build_annual_facts(batch, household(self.engine), CTX, 'p')
        mine = [c for c in facts['capital_events'] if c['event_id'] == 'cgd-1']
        self.assertEqual([(c['character'], c['adjusted_gain']) for c in mine], [('long_term', '300')])

    def test_other_year_items_are_reported_not_used(self):
        evs = events() + [{'event_id': 'div-old', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a',
                           'asset_id': 'SSS', 'effective_date': '2027-01-05', 'tax_bucket': 'taxable',
                           'components': [{'character': 'ordinary_dividend', 'amount': '900'}]}]
        res = self.run_slice(evs=evs)
        self.assertIn('other_year_items_excluded', [i['code'] for i in res['issues']])
        self.assertEqual(res['annual_federal']['bounded_federal_tax'], '21934.000')      # the 2027 dividend changed nothing

    def test_event_outside_declared_coverage_is_blocked(self):
        h = household(self.engine)
        h['coverage']['accounts'] = ['some-other-account']
        res = self.run_slice(hh=h)
        self.assertIsNone(res['annual_federal'])
        self.assertIn('event_outside_declared_coverage', [i['code'] for i in res['issues']])

    def test_non_terminating_gain_does_not_crash_the_calculator(self):
        # 1 unit of a 3-unit lot with basis 100 -> basis 33.333... (60 digits in the ledger); the bridge rounds once to 6 places
        o = {'lots': [lot('T1', '3', '100', '2026-02-01', 'TTT')]}
        res = self.run_slice(o, [sale('sale-t', '2026-06-01', '1', '10', 'TTT')])
        self.assertEqual(res['status'], 'provisional', res['issues'])
        self.assertIn('amounts_rounded_to_micro_dollar', [i['code'] for i in res['issues']])
        self.assertEqual(Decimal(res['annual_federal']['capital']['short_net']), Decimal('-23.333333'))    # 10 - 100/3, rounded once

    def test_tax_exempt_interest_is_reported_not_taxed_and_not_flagged(self):
        evs = events() + [{'event_id': 'm1', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a',
                           'asset_id': 'SSS', 'effective_date': '2026-08-01', 'tax_bucket': 'taxable',
                           'components': [{'character': 'tax_exempt_interest', 'amount': '80'}]}]
        res = self.run_slice(evs=evs)
        self.assertEqual(res['annual_federal']['bounded_federal_tax'], '21934.000')
        self.assertEqual(res['event_derived']['tax_exempt_interest_from_events'], '80')
        self.assertNotIn('income_amount_unavailable', [i['code'] for i in res['issues']])

    def test_niit_convention_warning_when_events_add_income(self):
        evs = events() + [{'event_id': 'div-3', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a',
                           'asset_id': 'SSS', 'effective_date': '2026-08-01', 'tax_bucket': 'taxable',
                           'components': [{'character': 'ordinary_dividend', 'amount': '100'}]}]
        self.assertIn('niit_inputs_must_include_event_income', [i['code'] for i in self.run_slice(evs=evs)['issues']])

    def test_retirement_annuity_and_dividend_events_end_to_end(self):
        # same events as tests/fixtures/team1/demo_year.json (IRA pro rata 3144, annuity income-first 1500, dividend 30)
        import json
        path = __import__('pathlib').Path(__file__).resolve().parent / 'fixtures' / 'team1' / 'demo_year.json'
        doc = json.loads(path.read_text(encoding='utf-8'), parse_float=Decimal)
        h = household(self.engine)
        h['coverage'].update(owners=['O1'], accounts=['A1', 'ANN1', 'ALL_TRAD_IRA'])
        h['wash_status'].update(coverage_start='2026-01-01', coverage_end='2026-12-31')
        res = run_annual_federal(doc['opening_state'], doc['events'], context_for_engine(self.engine, doc['run_context']['event_year']), h, self.engine)
        self.assertEqual(res['status'], 'provisional', res['issues'])
        self.assertEqual(Decimal(res['event_derived']['ordinary_income_from_events']), 30 + 1500 + 3144)
        self.assertEqual({b['event_id'] for b in res['event_derived']['additional_tax_bases_not_computed']}, {'N1', 'I1'})

    def test_missing_household_group_is_refused(self):
        h = household(self.engine)
        del h['niit']
        res = self.run_slice(hh=h)
        self.assertIsNone(res['annual_federal'])
        self.assertIn('household_fields', [i['code'] for i in res['issues']])


def buy(event_id, date, units, amount, lot_id, asset='SSS'):
    return {'event_id': event_id, 'event_type': 'purchase', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': asset,
            'effective_date': date, 'lot_id': lot_id, 'units': units, 'gross_amount': amount}


class InteractionTests(unittest.TestCase):
    """Losses, wash adjustments, carryovers and stale results. Expected values are hand-worked in the comments."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def go(self, evs, hh=None, ctx=None, o=None):
        return run_annual_federal(o or opening(), evs, ctx or CTX, hh or household(self.engine), self.engine)

    def test_wash_adjustment_feeds_netting_before_carryover(self):
        # ST loss: 2000 - 10000 = -8000; LT gain +1000; single-filer loss limit 3000.
        no_wash = self.go([sale('sale-a', '2026-06-01', '100', '2000', 'SSS'), sale('sale-b', '2026-07-01', '10', '5000', 'LLL')])
        cap = no_wash['annual_federal']['capital']
        self.assertEqual((Decimal(cap['short_net']), Decimal(cap['long_net'])), (-8000, 1000))
        self.assertEqual(Decimal(cap['carryovers']['short_term']), 4000)           # 8000 - 3000 deducted - 1000 offset by the LT gain
        # re-buy 50 of the 100 units 9 days later: 8000 x 50/100 = 4000 disallowed, so ST = -4000, net -3000
        washed = self.go([sale('sale-a', '2026-06-01', '100', '2000', 'SSS'), sale('sale-b', '2026-07-01', '10', '5000', 'LLL'),
                          buy('buy-1', '2026-06-10', '50', '2500', 'S-NEW')])
        cap = washed['annual_federal']['capital']
        self.assertEqual((Decimal(cap['short_net']), Decimal(cap['long_net'])), (-4000, 1000))
        self.assertEqual(Decimal(cap['carryovers']['short_term']), 0)              # 4000 - 3000 - 1000 = 0
        self.assertEqual(Decimal(cap['loss_deduction']), 3000)
        new_lot = [l for l in washed['carry_out']['remaining_lots'] if l['lot_id'] == 'S-NEW'][0]
        self.assertEqual(Decimal(new_lot['basis']), 2500 + 4000)                   # disallowed loss added to the replacement basis

    def test_replacement_bought_after_year_end_removes_the_year_loss(self):
        o = {'lots': [lot('S1', '100', '10000', '2026-01-15', 'SSS')]}
        h = household(self.engine)
        h['wash_status'].update(coverage_start='2026-11-20', coverage_end='2027-01-31')
        base = [sale('s-dec', '2026-12-20', '100', '5000', 'SSS')]
        without = self.go(base, h, o=o)
        self.assertEqual(Decimal(without['annual_federal']['capital']['short_net']), -5000)
        with_rebuy = self.go(base + [buy('b-jan', '2027-01-10', '100', '5000', 'S-JAN')], h, o=o)     # 21 days after the sale
        self.assertEqual(Decimal(with_rebuy['annual_federal']['capital']['short_net']), 0)             # loss fully disallowed in 2026
        jan = [l for l in with_rebuy['carry_out']['remaining_lots'] if l['lot_id'] == 'S-JAN'][0]
        self.assertEqual(Decimal(jan['basis']), 10000)                                                  # 5000 paid + 5000 disallowed

    def test_same_event_twice_is_refused_not_double_counted(self):
        e1 = sale('sale-a', '2026-06-01', '100', '5000', 'SSS')
        res = self.go([e1, dict(e1)])
        self.assertEqual(res['ledger']['status'], 'invalid')
        self.assertIsNone(res['annual_federal'])

    def test_stale_result_is_detected(self):
        o, e, h = opening(), events(), household(self.engine)
        res = run_annual_federal(o, e, CTX, h, self.engine)
        self.assertFalse(is_stale(res, o, e, CTX, h, self.engine))
        later = e + [sale('sale-c', '2026-09-01', '1', '10', 'SSS')]
        self.assertTrue(is_stale(res, o, later, CTX, h, self.engine))                     # a later event
        o2 = copy.deepcopy(o); o2['lots'][0]['basis'] = '10001'
        self.assertTrue(is_stale(res, o2, e, CTX, h, self.engine))                        # different opening state
        h2 = copy.deepcopy(h); h2['income']['noncapital_income'] = '1'
        self.assertTrue(is_stale(res, o, e, CTX, h2, self.engine))                        # different household facts
        self.assertTrue(is_stale(dict(res, policy_id='another-policy'), o, e, CTX, h, self.engine))   # different policy


class RunContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_with(self, ctx):
        return run_annual_federal(opening(), events(), ctx, household(self.engine), self.engine)

    def test_minimal_context_is_refused_with_named_fields(self):
        res = self.run_with({'event_year': 2026, 'law_year': 2026})
        self.assertEqual(res['status'], 'needs_input')
        self.assertIsNone(res['annual_federal'])
        self.assertIsNone(res['ledger'])                                   # the ledger was not even run
        self.assertTrue({'dollar_basis', 'policy_id', 'supported_scope', 'interface_version'} <= {i['path'] for i in res['issues']})

    def test_other_policy_law_year_and_scope_are_refused(self):
        for key, bad, code in (('policy_id', 'some-other-policy', 'policy_id_mismatch'), ('law_year', 2025, 'law_year_mismatch'),
                               ('supported_scope', ['state'], 'scope_not_supported')):
            with self.subTest(key=key):
                res = self.run_with(dict(CTX, **{key: bad}))
                self.assertIn(code, [i['code'] for i in res['issues']])
                self.assertIsNone(res['annual_federal'])

    def test_context_builder_fills_the_engine_identity_and_defaults(self):
        ctx = context_for_engine(self.engine, 2030, dollar_basis='real_2026_usd')
        self.assertEqual((ctx['event_year'], ctx['law_year'], ctx['dollar_basis']), (2030, 2026, 'real_2026_usd'))    # a historic or future event uses the engine's law
        self.assertEqual(ctx['policy_id'], self.engine.policy.selected_federal_bundle.identity)
        self.assertEqual(check_run_context(ctx, self.engine), [])

    def test_result_reports_the_contract_and_policy_identity(self):
        res = self.run_with(CTX)
        self.assertEqual((res['contract_version'], res['policy_id']), ('team-v1', CTX['policy_id']))
        self.assertEqual(res['status'], 'provisional')


if __name__ == '__main__':
    unittest.main()
