"""Person 3: persona + CI snapshot -> lots and household facts -> annual federal slice (annual_tax/persona_ci_bridge.py).

Synthetic fixtures only (tests/new_ci_fixture.py). Expected numbers are worked by hand in the comments; they prove the wiring
and the gates, not tax-law correctness. The snapshot is dated 2026-11-07, so every event below is dated after it.
"""
import copy
import unittest
from decimal import Decimal

from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import context_for_engine
from annual_tax.persona_ci_bridge import _lots, asset_id_for, build_from_persona_ci, run_persona_ci
from tests.new_ci_fixture import make_case, reconcile

CTX = context_for_engine(AnnualTaxEngine(), 2026)


def case(units='100'):
    persona, ci = make_case()
    ci['accounts'][0]['holdings'][0]['product_ref']['ticker'] = 'AAA'
    return persona, ci


def two_lot_case():
    """Lot 1: 100 units, basis 100000 (2020). Lot 2: 50 units, basis 50000 (2026-10-25, 13 days before the snapshot)."""
    persona, ci = case()
    holding = ci['accounts'][0]['holdings'][0]
    holding['units'], holding['market_value'] = Decimal('150'), 150000
    holding['lots'].append({'lot_id': 'A_NEW_H1_L2', 'acquisition_date': '2026-10-25', 'units': Decimal('50'), 'market_value': 50000,
                            'basis_total': 50000, 'basis_status': 'known', 'how_acquired': 'purchase', 'donor_basis': None,
                            'gift_date_value': None, 'date_of_death_value': None})
    holding['lots'][0]['market_value'] = 100000
    ci['accounts'][0]['value'] = 150000
    reconcile(persona, ci)
    return persona, ci


def sale(event_id, date, units, proceeds, asset='AAA'):
    return {'event_id': event_id, 'event_type': 'sale', 'owner_id': 'primary', 'account_id': 'A_NEW', 'asset_id': asset,
            'effective_date': date, 'units': units, 'gross_proceeds': proceeds}


def attest(**over):
    base = {
        'coverage': {'complete': True, 'income_sources': ['earnings', 'capital'], 'source_id': 'coverage-attestation'},
        'wash_status': {'coverage_start': '2026-10-01', 'coverage_end': '2027-01-31', 'source_id': 'wash-review'},
        'income': {'scope_supported': True, 'source_id': 'annual-income'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'deduction-review'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 'worksheet-review'},
        'niit': {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'niit-review'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'credits-review'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True, 'source_id': 'other-taxes-review'},
    }
    base.update(over)
    return base


def codes(res, blocking=None):
    return [i['code'] for i in res['issues'] if blocking is None or i['blocking'] is blocking]


class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def build(self, persona, ci, evs, att=None):
        return build_from_persona_ci(persona, ci, evs, CTX, att, self.engine.policy)

    def test_lots_come_from_the_snapshot_with_exact_numbers(self):
        persona, ci = case()
        built = self.build(persona, ci, [], attest())
        lot = built['opening_state']['lots'][0]
        self.assertEqual((lot['owner_id'], lot['account_id'], lot['asset_id'], lot['units'], lot['basis'], lot['acquisition_date']),
                         ('primary', 'A_NEW', 'AAA', '100', '100000', '2020-01-02'))

    def test_nothing_supplied_names_every_missing_attestation_and_calls_no_calculator(self):
        persona, ci = case()
        res = run_persona_ci(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], CTX, None, self.engine)
        self.assertEqual(res['status'], 'needs_input')
        self.assertIsNone(res['annual_federal'])
        missing = [i['path'] for i in res['issues'] if i['code'] == 'attestation_missing']
        for name in ('coverage.complete', 'wash_status.coverage_start', 'deduction.method', 'niit.applicability', 'other_taxes.complete'):
            self.assertIn(name, missing)
        self.assertEqual(res['opening_lot_count'], 1)                      # the lots were still built

    def test_full_run_sale_gain_matches_hand_arithmetic(self):
        persona, ci = case()
        res = run_persona_ci(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], CTX, attest(), self.engine)
        self.assertEqual(res['status'], 'provisional', [i for i in res['issues'] if i['blocking']])
        cap = res['annual_federal']['capital']
        # 40 of 100 units: basis 100000 x 40/100 = 40000; gain 50000 - 40000 = 10000, long term (held since 2020)
        self.assertEqual((Decimal(cap['long_net']), Decimal(cap['short_net'])), (10000, 0))
        remaining = res['carry_out']['remaining_lots'][0]
        self.assertEqual((Decimal(remaining['units']), Decimal(remaining['basis'])), (60, 60000))

    def test_household_income_comes_from_the_persona_ledger_not_the_ci(self):
        persona, ci = case()
        household = self.build(persona, ci, [], attest())['household']
        self.assertEqual(household['income']['noncapital_income'], '133000')          # primary earned income in the fixture
        self.assertEqual(household['filing_status'], 'single')
        self.assertTrue(household['event_income_disjoint'])
        self.assertEqual(household['coverage']['owners'], ['primary'])
        self.assertEqual(household['coverage']['accounts'], ['A_NEW'])
        self.assertEqual(household['prior_carryovers']['short'], '0')

    def test_wash_sale_sees_a_snapshot_lot_bought_before_the_snapshot(self):
        persona, ci = two_lot_case()
        res = run_persona_ci(persona, ci, [sale('e1', '2026-11-20', '100', '80000')], CTX, attest(), self.engine)
        # FIFO sells lot 1: 80000 - 100000 = -20000. Lot 2 (50 units, bought 26 days before the sale) is a replacement:
        # disallowed = 20000 x 50/100 = 10000, so the adjusted loss is -10000 and lot 2 basis becomes 50000 + 10000.
        self.assertEqual(Decimal(res['annual_federal']['capital']['short_net']) + Decimal(res['annual_federal']['capital']['long_net']), -10000)
        lot2 = [l for l in res['carry_out']['remaining_lots'] if l['lot_id'] == 'A_NEW_H1_L2'][0]
        self.assertEqual(Decimal(lot2['basis']), 60000)

    def test_inputs_are_not_mutated_and_runs_repeat(self):
        persona, ci = case()
        evs, att = [sale('e1', '2026-12-01', '40', '50000')], attest()
        before = copy.deepcopy((persona, ci, evs, att))
        first = run_persona_ci(persona, ci, evs, CTX, att, self.engine)
        second = run_persona_ci(persona, ci, evs, CTX, att, self.engine)
        self.assertEqual(first, second)
        self.assertEqual((persona, ci, evs, att), before)


class GateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_it(self, persona, ci, evs, att=None, ctx=None):
        return run_persona_ci(persona, ci, evs, ctx or CTX, att or attest(), self.engine)

    def test_event_on_or_before_the_snapshot_is_blocked(self):
        persona, ci = case()
        for day in ('2026-11-07', '2026-06-01'):
            res = self.run_it(persona, ci, [sale('e1', day, '10', '1000')])
            self.assertIn('event_not_after_snapshot', codes(res, True))
            self.assertIsNone(res['annual_federal'])

    def test_event_year_must_match_the_ci_tax_year(self):
        persona, ci = case()
        res = self.run_it(persona, ci, [sale('e1', '2026-12-01', '10', '1000')], ctx=context_for_engine(self.engine, 2025))
        self.assertIn('event_year_mismatch', codes(res, True))

    def test_missing_asset_identity_excludes_the_lot_and_a_sale_then_fails_in_the_ledger(self):
        persona, ci = make_case()                                            # no ticker, cusip or catalog id
        self.assertIsNone(asset_id_for(ci['accounts'][0]['holdings'][0]))
        quiet = self.run_it(persona, ci, [])
        self.assertIn('asset_identity_missing', codes(quiet, False))
        self.assertEqual(quiet['opening_lot_count'], 0)
        sold = self.run_it(persona, ci, [sale('e1', '2026-12-01', '10', '1000')])        # nothing is held under 'AAA'
        self.assertEqual(sold['ledger']['status'], 'invalid')
        self.assertIsNone(sold['annual_federal'])

    def unknown_basis_case(self):
        persona, ci = case()
        lot = ci['accounts'][0]['holdings'][0]['lots'][0]
        lot['basis_status'], lot['basis_total'] = 'unknown', None
        ci['unknown_fields'] = ['/accounts/0/holdings/0/lots/0/basis_total']
        ci['provenance'].append({'field': '/accounts/0/holdings/0/lots/0/basis_total', 'source_type': 'synthetic', 'confidence': 'low',
                                 'source': 'test', 'note': 'unknown basis'})
        return persona, ci

    def test_unknown_basis_lot_is_excluded_and_never_valued_at_market(self):
        persona, ci = self.unknown_basis_case()
        built = build_from_persona_ci(persona, ci, [], CTX, attest(), self.engine.policy)
        self.assertEqual(built['opening_state'], {'lots': []})
        self.assertIn('lot_basis_unavailable', [i['code'] for i in built['issues'] if not i['blocking']])

    def test_a_sale_from_a_lot_with_unknown_basis_is_blocked(self):
        persona, ci = self.unknown_basis_case()
        res = self.run_it(persona, ci, [sale('e1', '2026-12-01', '10', '1000')])
        self.assertEqual(codes(res, True), ['event_touches_excluded_lot'])
        self.assertIsNone(res['annual_federal'])

    def test_separate_return_with_a_spouse_or_joint_brokerage_account_is_refused(self):
        _, ci = case()
        ci['accounts'][0]['owner'] = 'joint'
        issues = []
        _lots(ci, ('primary',), 'mfs', issues)
        self.assertEqual([i['code'] for i in issues if i['blocking']], ['mfs_account_allocation_unsupported'])

    def test_retirement_and_other_wrappers_hold_no_lots(self):
        _, ci = case()
        ci['accounts'][0]['account_type'] = 'traditional_ira'
        lots, _ = _lots(ci, ('primary',), 'single', [])
        self.assertEqual(lots, [])

    def test_structurally_invalid_snapshot_stops_everything(self):
        persona, ci = case()
        ci['total_value'] = 1                                                # breaks the supplied sums
        res = self.run_it(persona, ci, [])
        self.assertIn('persona_ci_invalid', codes(res, True))
        self.assertIsNone(res['annual_federal'])

    def test_persona_carryover_that_cannot_be_applied_is_refused(self):
        persona, ci = case()
        persona['tax_inputs']['nol_carryover'] = 5000
        res = self.run_it(persona, ci, [])
        self.assertIn('carryover_unsupported', codes(res, True))


class IncomePathTests(unittest.TestCase):
    """T3-8: the CI supplies state; events supply investment income. Persona investment streams need an explicit say."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def with_stream(self, kind, amount):
        persona, ci = case()
        persona['retirement']['other_income'] = [{
            'type': kind, 'owner': 'primary', 'annual_amount': amount, 'start_age': 18, 'end_age': None, 'inflation_indexed': False,
            'taxable_fraction': 1, 'after_tax_basis': None, 'source_state': 'TX', 'foreign_source_country': None, 'sponsor_type': None,
            'material_participation': None, 'personal_use_days': None, 'qualified': None, 'state_exempt': None, 'withholding': 0}]
        return persona, ci

    def household(self, persona, ci, mode=None):
        att = attest(**({'persona_investment_streams': mode} if mode else {}))
        return build_from_persona_ci(persona, ci, [], CTX, att, self.engine.policy)

    def test_undeclared_persona_dividend_stream_blocks_the_run(self):
        persona, ci = self.with_stream('ordinary_dividends', 1000)
        built = self.household(persona, ci)
        self.assertIsNone(built['household'])
        self.assertIn('persona_investment_streams_undeclared', [i['code'] for i in built['issues'] if i['blocking']])

    def test_stream_covered_by_events_is_left_out_of_household_income(self):
        persona, ci = self.with_stream('ordinary_dividends', 1000)
        built = self.household(persona, ci, 'covered_by_events')
        self.assertEqual(built['household']['income']['noncapital_income'], '133000')          # earned income only

    def test_use_persona_adds_the_stream_and_its_qualified_part(self):
        persona, ci = self.with_stream('qualified_dividends', 500)
        income = self.household(persona, ci, 'use_persona')['household']['income']
        self.assertEqual((income['noncapital_income'], income['qualified_dividends']), ('133500', '500'))   # 133000 + 500; 500 also preferential

    def test_no_persona_investment_stream_needs_no_declaration(self):
        persona, ci = case()
        self.assertIsNotNone(self.household(persona, ci)['household'])

    def test_ci_income_shares_never_enter_household_income(self):
        persona, ci = case()
        holding = ci['accounts'][0]['holdings'][0]
        holding['income'].update(trailing_yield=Decimal('0.05'), ordinary_dividend=Decimal('0.03'), qualified_dividend=Decimal('0.02'))
        income = self.household(persona, ci)['household']['income']
        self.assertEqual((income['noncapital_income'], income['qualified_dividends']), ('133000', '0'))


class CarryoverAndOverlapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def stream(self, persona, kind, amount):
        persona['retirement']['other_income'] = [{
            'type': kind, 'owner': 'primary', 'annual_amount': amount, 'start_age': 18, 'end_age': None, 'inflation_indexed': False,
            'taxable_fraction': 1, 'after_tax_basis': None, 'source_state': 'TX', 'foreign_source_country': None, 'sponsor_type': None,
            'material_participation': None, 'personal_use_days': None, 'qualified': False, 'state_exempt': None, 'withholding': 0}]

    def test_a_persona_capital_loss_carryover_is_applied_not_blocked(self):
        persona, ci = case()
        persona['tax_inputs']['capital_loss_carryover_short_term'] = 5000
        household = build_from_persona_ci(persona, ci, [], CTX, attest(), self.engine.policy)['household']
        self.assertEqual((household['income']['noncapital_income'], household['prior_carryovers']['short']), ('133000', '5000'))
        res = run_persona_ci(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], CTX, attest(), self.engine)
        # short-term carryover loss -5000 offsets the +10000 long-term gain: net long-term gain 5000.
        # AGI 133000 + 5000 = 138000; taxable 138000 - 16100 = 121900; 5000 preferential, 116900 ordinary:
        # ordinary tax 20654 (10%x12400 + 12%x38000 + 22%x55300 + 24%x11200) + 15% x 5000 = 750  ->  21404
        self.assertEqual(res['status'], 'provisional', [i for i in res['issues'] if i['blocking']])
        self.assertEqual(Decimal(res['annual_federal']['bounded_federal_tax']), 21404)

    def test_an_unknown_carryover_still_leaves_income_unresolved(self):
        persona, ci = case()
        persona['unknown_fields'] = ['/tax_inputs/capital_loss_carryover_short_term']
        persona['provenance'].append({'field': '/tax_inputs/capital_loss_carryover_short_term', 'source_type': 'synthetic', 'confidence': 'low',
                                      'source': 'test', 'note': 'unknown'})
        built = build_from_persona_ci(persona, ci, [], CTX, attest(), self.engine.policy)
        self.assertIsNone(built['household']['prior_carryovers']['short'])             # unknown stays null, never zero
        self.assertIsNone(built['household']['income']['noncapital_income'])

    def div_event(self):
        return {'event_id': 'd1', 'event_type': 'distribution', 'owner_id': 'primary', 'account_id': 'A_NEW', 'asset_id': 'AAA',
                'effective_date': '2026-12-15', 'tax_bucket': 'taxable', 'components': [{'character': 'ordinary_dividend', 'amount': '100'}]}

    def test_use_persona_streams_plus_dividend_events_would_double_count_and_is_blocked(self):
        persona, ci = case()
        self.stream(persona, 'ordinary_dividends', 1000)
        built = build_from_persona_ci(persona, ci, [self.div_event()], CTX, attest(persona_investment_streams='use_persona'), self.engine.policy)
        self.assertIsNone(built['household'])
        self.assertIn('persona_investment_stream_overlaps_events', [i['code'] for i in built['issues'] if i['blocking']])
        ok = build_from_persona_ci(persona, ci, [self.div_event()], CTX, attest(persona_investment_streams='covered_by_events'), self.engine.policy)
        self.assertIsNotNone(ok['household'])                                          # the events are the source: no overlap

    def ann_event(self):
        return {'event_id': 'n1', 'event_type': 'annuity_withdrawal', 'owner_id': 'primary', 'account_id': 'ANN1', 'effective_date': '2026-12-15'}

    def test_persona_annuity_stream_plus_annuity_event_is_blocked_unless_declared_disjoint(self):
        persona, ci = case()
        self.stream(persona, 'annuity', 12000)
        blocked = build_from_persona_ci(persona, ci, [self.ann_event()], CTX, attest(), self.engine.policy)
        self.assertIn('persona_retirement_stream_overlaps_events', [i['code'] for i in blocked['issues'] if i['blocking']])
        declared = build_from_persona_ci(persona, ci, [self.ann_event()], CTX,
                                         attest(persona_retirement_streams_disjoint_from_events=True), self.engine.policy)
        self.assertNotIn('persona_retirement_stream_overlaps_events', [i['code'] for i in declared['issues']])

    def test_persona_pension_stream_with_no_retirement_events_is_fine(self):
        persona, ci = case()
        self.stream(persona, 'pension', 12000)
        built = build_from_persona_ci(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], CTX, attest(), self.engine.policy)
        self.assertNotIn('persona_retirement_stream_overlaps_events', [i['code'] for i in built['issues']])

    def test_blocked_bridge_result_has_the_same_shape_as_a_blocked_adapter_result(self):
        persona, ci = case()
        res = run_persona_ci(persona, ci, [sale('e1', '2026-06-01', '10', '1000')], CTX, attest(), self.engine)       # before the snapshot
        self.assertEqual((res['status'], res['contract_version'], res['bridge_version']), ('needs_input', 'team-v1', 'team3-persona-ci-v1'))
        self.assertIn('input_hash', res)


class CrossOwnerWashTests(unittest.TestCase):
    """A joint return: a purchase by the spouse, or by the joint owner, replaces a loss sale by the primary owner (any account)."""

    def test_replacement_by_another_owner_or_account_disallows_the_loss(self):
        engine = AnnualTaxEngine()
        from annual_tax.transactions import process_events
        opening_lots = {'lots': [{'lot_id': 'L1', 'owner_id': 'primary', 'account_id': 'A1', 'asset_id': 'AAA', 'units': '100', 'basis': '10000',
                                  'acquisition_date': '2020-01-02', 'how_acquired': 'purchase'}]}
        loss = {'event_id': 's', 'event_type': 'sale', 'owner_id': 'primary', 'account_id': 'A1', 'asset_id': 'AAA',
                'effective_date': '2026-12-01', 'units': '100', 'gross_proceeds': '8000'}
        for owner in ('primary', 'spouse', 'joint'):
            for account in ('A1', 'A2'):
                with self.subTest(owner=owner, account=account):
                    rebuy = {'event_id': 'b', 'event_type': 'purchase', 'owner_id': owner, 'account_id': account, 'asset_id': 'AAA',
                             'effective_date': '2026-12-10', 'lot_id': 'N', 'units': '100', 'gross_amount': '8000'}
                    sale_row = process_events(opening_lots, [loss, rebuy], CTX, engine.policy).to_dict()['realized_sales'][0]
                    self.assertEqual(Decimal(sale_row['disallowed_loss']), 2000)             # all 100 units replaced: the whole 2000 loss


if __name__ == '__main__':
    unittest.main()
