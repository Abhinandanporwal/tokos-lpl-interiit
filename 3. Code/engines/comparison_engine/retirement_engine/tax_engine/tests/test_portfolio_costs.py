"""Hand-calculated vectors against the supplied cost and asset DATA releases."""
from copy import deepcopy
from decimal import Decimal as D, localcontext
from pathlib import Path
import unittest
from unittest.mock import patch

from annual_tax.cost_catalog import CostCatalog, CostDataError
from annual_tax.engine import AnnualTaxEngine
from annual_tax.portfolio_costs import calculate_costs, fund_ratio
from annual_tax.reporting import summarize
from tests.new_ci_fixture import make_case as ci_case, make_account, reconcile
from tests.runtime_data import needs_asset_data

ROOT = Path(__file__).resolve().parents[1]


def make_case():
    persona, ci = ci_case()
    holding = ci['accounts'][0]['holdings'][0]
    holding.update(product_type='stock', data_domain='equities_and_indices')
    holding['product_ref']['ticker'] = 'AAPL'
    return persona, ci


def facts(**updates):
    value = {'schema_version': 'portfolio_cost_facts_v1', 'event_year': 2026, 'complete': True,
             'trades': [], 'recurring': [], 'account_events': [], 'exit_events': []}
    value.update(updates)
    return value


def trade(ci, **updates):
    account = ci['accounts'][0]
    value = {'id': 'SELL', 'date': '2026-12-01', 'account_id': account['account_id'],
             'holding_id': account['holdings'][0]['holding_id'], 'product_id': 'AAPL',
             'side': 'sell', 'notional': '10000', 'route': 'sam', 'quote_basis': 'midpoint',
             'commission_included': False, 'erisa': False, 'load_class': False,
             'source_id': 'synthetic-action'}
    value.update(updates)
    return value


def recurring(ci, **updates):
    value = {'id': 'ANNUAL', 'account_id': ci['accounts'][0]['account_id'],
             'side': 'proposed', 'program': 'sam', 'average_value': '20000',
             'fee_assessment_value': '20000', 'year_fraction': '1',
             'conventions': {'advisory': 'gross', 'account': 'gross', 'annuity': 'gross'},
             'source_id': 'synthetic-balance'}
    value.update(updates)
    return value


@needs_asset_data
class PortfolioCostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = CostCatalog(ROOT)
        cls.engine = AnnualTaxEngine()

    def test_data_catalog_integrity_and_units(self):
        self.assertEqual((len(self.catalog.products), len(self.catalog.rules)), (775, 36))
        self.assertEqual(self.catalog.product('IVV')['spread_full_percent_base'], '0.01')
        self.assertEqual(D(self.catalog.fund_metadata('AGG')['expense_ratio_net']), D('.0003'))
        self.assertTrue(self.catalog.snapshot()['files_sha256'])
        for pid in ('USDT', 'GOLD_PRICE', 'IVV_2', 'USDN'):
            with self.subTest(pid=pid), self.assertRaises(CostDataError):
                self.catalog.product(pid)

    def test_both_legs_half_spread_and_route_replacement(self):
        p, ci = make_case()
        sale = trade(ci, route='sam_transfer')
        buy = trade(ci, id='BUY', side='buy', holding_id=None, product_id='IVV', route='sam')
        result = calculate_costs(ci, facts(trades=[sale, buy]), self.catalog)
        # Favours: AAPL 7+.5, IVV 0+.25 = 7.75.
        # Base: AAPL 7+5.5, IVV 0+.5 = 13.00.
        # Against replaces (not adds to) sale ticket: AAPL 150+9, IVV 9+.75 = 168.75.
        for case, expected in (('favours', '7.75'), ('base', '13'), ('against', '168.75')):
            self.assertEqual(result['cases'][case]['modeled_cost_total'], D(expected))

    def test_execution_prices_and_included_commission_not_charged_again(self):
        _, ci = make_case()
        result = calculate_costs(ci, facts(trades=[trade(ci, quote_basis='execution', commission_included=True)]), self.catalog)
        self.assertEqual(result['cases']['base']['modeled_cost_total'], D(0))
        self.assertEqual(result['cases']['base']['lines'][0]['amount'], D(7))

    def test_erisa_blocks_zero_etf_ticket(self):
        _, ci = make_case()
        for erisa, expected in ((False, '0'), (True, '9'), (None, None)):
            row = trade(ci, product_id='IVV', erisa=erisa, side='buy', holding_id=None)
            result = calculate_costs(ci, facts(trades=[row]), self.catalog)['cases']['base']
            self.assertEqual(result['lines'][0]['amount'], D(expected) if expected is not None else None)
            if erisa is None:
                self.assertIsNone(result['modeled_cost_total'])

    def test_crypto_fee_is_per_leg_and_unsourced_spread_is_flagged(self):
        _, ci = make_case()
        ci['accounts'][0]['holdings'][0].update(product_type='crypto_spot', data_domain='bitcoin_ethereum')
        ci['accounts'][0]['holdings'][0]['product_ref']['ticker'] = 'BTC'
        rows = [trade(ci, product_id='BTC', route='crypto'),
                trade(ci, id='BUY', product_id='BTC', route='crypto', side='buy', holding_id=None)]
        result = calculate_costs(ci, facts(trades=rows), self.catalog)['cases']['base']
        # Two legs * 10000 * 0.1% = 20. No fabricated crypto spread.
        self.assertEqual(result['modeled_cost_total'], D(20))
        self.assertTrue(any(i['code'] == 'unsourced_spread_not_charged' for i in result['issues']))

    def test_small_ira_stacks_and_advisory_band_is_independent(self):
        p, ci = make_case()
        ci['accounts'] = [make_account('traditional_ira', value=20000)]
        reconcile(p, ci)
        result = calculate_costs(ci, facts(recurring=[recurring(ci)]), self.catalog)
        # Base 20000 * 1% + IRA 60 + small-account 40 = 300.
        # Combined against holds advisory at 1%: 200+60+60=320.
        self.assertEqual(result['cases']['base']['modeled_cost_total'], D('300'))
        self.assertEqual(result['cases']['against']['modeled_cost_total'], D('320'))
        band = calculate_costs(ci, facts(recurring=[recurring(ci)], advisory_case='against'), self.catalog)
        self.assertEqual(band['cases']['base']['modeled_cost_total'], D('600'))  # 20000*2.5% + 100.

    def test_assessment_balance_threshold_separate_from_average_assets(self):
        p, ci = make_case()
        ci['accounts'] = [make_account('traditional_ira')]
        row = recurring(ci, average_value='20000', fee_assessment_value='75000')
        result = calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['against']
        self.assertEqual(result['modeled_cost_total'], D('300'))  # 200 + 60 + 40, not 60 alternative.
        row['fee_assessment_value'] = '100000'
        result = calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']
        self.assertEqual(result['modeled_cost_total'], D('260'))  # No small-account fee at boundary.

    def test_fund_own_history_not_charged_gross_proxy_once(self):
        _, ci = make_case()
        row = recurring(ci, average_value='10000', program='outside', side='current',
                        advisory_fraction='0', account_fee='0',
                        fund_exposures=[{'product_id': 'IVV', 'average_value': '10000', 'return_basis': 'own_history'}])
        self.assertEqual(calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']['modeled_cost_total'], D(0))
        row['fund_exposures'][0]['return_basis'] = 'gross_proxy'
        # 10000 * 0.0003 = 3; 12b-1 and other fund costs are not added again.
        self.assertEqual(calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']['modeled_cost_total'], D(3))

    def test_annuity_contract_series_guard(self):
        p, ci = make_case()
        ci['accounts'] = [make_account('annuity_nonqualified')]
        ci['accounts'][0]['account_facts']['annuity']['annual_charges'].update(
            mortality_and_expense=D('.01'), administrative=D('.002'), rider=D('.001'), subaccount=D('.003'))
        row = recurring(ci, side='current', program='outside', average_value='100000',
                        year_fraction='.5', account_fee='0')
        # 100000 * (.01+.002+.001+.003) *.5 = 800.
        self.assertEqual(calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']['modeled_cost_total'], D(800))
        row['conventions']['annuity'] = 'net'
        self.assertEqual(calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']['modeled_cost_total'], D(0))
        row['conventions']['annuity'] = 'unknown'
        self.assertIsNone(calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']['modeled_cost_total'])

    def test_client_exit_schedule_free_remaining_and_signed_mva(self):
        _, ci = make_case()
        holding = ci['accounts'][0]['holdings'][0]
        holding['exit_terms'].update(kind='surrender_charge', applies_to='withdrawal', anchor_date='2020-01-01',
                                    end_date='2027-01-01', market_value_adjustment=True,
                                    schedule=[{'from_year': 1, 'rate': D('.07')}, {'from_year': 7, 'rate': D('.01')}])
        row = {'id': 'EXIT', 'date': '2026-12-01', 'account_id': ci['accounts'][0]['account_id'],
               'holding_id': holding['holding_id'], 'amount': '20000', 'charge_base': '20000',
               'free_remaining': '5000', 'market_value_adjustment': '-100', 'source_id': 'contract-test', 'action': 'withdrawal'}
        # (20000-5000)*.01 - 100 credit = 50.
        result = calculate_costs(ci, facts(exit_events=[row]), self.catalog)['cases']['base']
        self.assertEqual(result['modeled_cost_total'], D(50))

    def test_sensitivity_flag_and_explicit_break_even_inputs(self):
        _, ci = make_case()
        result = calculate_costs(ci, facts(trades=[trade(ci, route='sam_transfer')], benefit_before_costs='100',
                     break_even_inputs={'annual_advantage_before_new_advisory': '1000',
                                        'annual_advisory_billing_value': '100000',
                                        'advantage_before_commission': '200',
                                        'commission_trade_value': '10000'}), self.catalog)
        # Benefit 100 - base 12.5 is positive; 100 - against 159 is negative.
        self.assertTrue(result['verdict_changes_across_cost_cases'])
        self.assertEqual(result['break_even']['advisory_fraction'], D('.01'))
        self.assertEqual(result['break_even']['commission_fraction'], D('.02'))

    def test_duplicate_annual_account_exposure_rejected(self):
        _, ci = make_case()
        with self.assertRaises(ValueError):
            calculate_costs(ci, facts(recurring=[recurring(ci), recurring(ci, id='ANNUAL2')]), self.catalog)

    def test_mwp_and_partial_management_fee_unknown(self):
        _, ci = make_case()
        result = calculate_costs(ci, facts(recurring=[recurring(ci, program='mwp', average_value='100000')]), self.catalog)
        # MWP 1% advisory +.6% manager, no separate account maintenance = 1600.
        self.assertEqual(result['cases']['base']['modeled_cost_total'], D('1600'))
        row = recurring(ci, average_value='100000', program='outside', advisory_fraction='0', account_fee='0',
                        fund_exposures=[{'product_id': 'DBC', 'average_value': '100000', 'return_basis': 'gross_proxy'}])
        self.assertIsNone(calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']['modeled_cost_total'])

    def test_duplicate_closure_and_transfer_rejected(self):
        _, ci = make_case()
        rows = [{'id': str(i), 'date': '2026-12-01', 'account_id': ci['accounts'][0]['account_id'],
                 'kind': kind, 'source_id': 'test'} for i, kind in enumerate(('close', 'transfer_full'))]
        with self.assertRaises(ValueError):
            calculate_costs(ci, facts(account_events=rows), self.catalog)

    def test_no_source_and_unknown_are_not_zero_cost(self):
        _, ci = make_case()
        row = recurring(ci, program='outside')
        result = calculate_costs(ci, facts(recurring=[row]), self.catalog)['cases']['base']
        self.assertIsNone(result['modeled_cost_total'])
        self.assertEqual(result['status'], 'needs_input')
        self.assertIsNone(calculate_costs(ci, facts(complete=None), self.catalog)['cases']['base']['modeled_cost_total'])

    def test_invalid_values_dates_identity_and_flags_rejected(self):
        _, ci = make_case()
        for updates in ({'notional': -1}, {'notional': 0}, {'notional': .1}, {'notional': 'NaN'},
                        {'date': '2025-12-01'}, {'account_id': 'missing'}, {'erisa': 1},
                        {'quote_basis': 'guess'}, {'product_id': 'IVV'}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                calculate_costs(ci, facts(trades=[trade(ci, **updates)]), self.catalog)

    def test_public_engine_summary_and_no_input_mutation(self):
        p, ci = make_case()
        f = facts(trades=[trade(ci)])
        before = deepcopy((p, ci, f))
        with localcontext() as arithmetic:
            arithmetic.prec = 6
            result = self.engine.calculate(p, ci, cost_facts=f)
        self.assertEqual(D(result['portfolio_costs']['cases']['base']['modeled_cost_total']), D('12.5'))
        self.assertEqual(summarize(result)['portfolio_costs'], result['portfolio_costs'])
        self.assertEqual((p, ci, f), before)
        snapshot = self.engine.calculate(p, ci)
        self.assertEqual(snapshot['portfolio_costs']['mode'], 'snapshot_only')
        self.assertIsNone(result['annual_income_tax_total'])

    def test_historical_cost_events_use_same_2026_release(self):
        _, ci = make_case()
        result = calculate_costs(ci, facts(event_year=2010, trades=[trade(ci, date='2010-12-01')]), self.catalog)
        self.assertEqual(result['event_year'], 2010)
        self.assertEqual(result['law_year'], 2026)
        self.assertEqual(result['cases']['base']['modeled_cost_total'], D('12.5'))

    def test_individual_bond_uses_class_rule_and_flags_missing_spread(self):
        _, ci = make_case()
        ci['accounts'][0]['holdings'][0].update(product_type='individual_treasury', data_domain='bonds_nominal_treasuries')
        ci['accounts'][0]['holdings'][0]['product_ref']['ticker'] = 'CLIENT-BOND'
        row = trade(ci, product_id='CLIENT-BOND', asset_class='individual_bond')
        result = calculate_costs(ci, facts(trades=[row]), self.catalog)['cases']['base']
        self.assertEqual(result['modeled_cost_total'], D(50))  # T05 fixed-income ticket.
        self.assertTrue(any(i['code'] == 'unsourced_spread_not_charged' for i in result['issues']))

    def test_override_cannot_put_crypto_in_sam_and_precision_loss_refused(self):
        _, ci = make_case()
        for row in (trade(ci, product_id='BTC', commission_override='0'),
                    trade(ci, notional='1' + '0'*42 + '1')):
            with self.subTest(row=row), self.assertRaises(ValueError):
                calculate_costs(ci, facts(trades=[row]), self.catalog)
        with self.assertRaises(ValueError):
            calculate_costs(ci, facts(trades=[trade(ci)], benefit_before_costs='1e100'), self.catalog)

    def test_manifest_detects_changed_cost_data(self):
        read = Path.read_bytes
        def changed(path):
            payload = read(path)
            if path.name == 'COST_TABLE_BY_PRODUCT.csv':
                return payload.replace(b'7,7,7', b'8,8,8', 1)
            return payload
        with patch.object(Path, 'read_bytes', changed), self.assertRaises(CostDataError):
            CostCatalog(ROOT)

    def test_latest_metadata_uses_earlier_source_without_expired_waiver(self):
        rows = [{'ticker': 'TEST', 'effective_date': '2025-01-01', 'expense_ratio_net': '.01',
                 'expense_ratio_gross': '.02', 'fee_waiver_end_date': '2025-12-31', 'source': 'synthetic'},
                {'ticker': 'TEST', 'effective_date': '2027-01-01', 'expense_ratio_net': '.99',
                 'expense_ratio_gross': '.99', 'fee_waiver_end_date': '', 'source': 'future'}]
        with patch.object(self.catalog, 'fund_rows', rows):
            # The only latest eligible source is 2025; its waiver has expired.
            rate, provenance = fund_ratio(self.catalog, {'product_id': 'TEST'})
        self.assertEqual(rate, D('.02'))
        self.assertIn('2025-01-01', provenance)

    def test_staying_and_switching_are_separate_alternatives(self):
        _, ci = make_case()
        current = recurring(ci, id='STAY', side='current', program='outside',
                            advisory_fraction='0', account_fee='100')
        proposed = recurring(ci, id='SWITCH', average_value='10000', fee_assessment_value='10000')
        result = calculate_costs(ci, facts(trades=[trade(ci)], recurring=[current, proposed],
                                          benefit_before_costs='100'), self.catalog)
        base = result['cases']['base']
        # Stay costs 100. Switch costs 12.5 + 100 advisory + 40 account = 152.5.
        # Incremental cost is 52.5, not 252.5; benefit after costs is 47.5.
        self.assertEqual(base['cost_by_alternative']['stay_recurring'], D(100))
        self.assertEqual(base['cost_by_alternative']['switch_total'], D('152.5'))
        self.assertEqual(base['incremental_switch_cost'], D('52.5'))
        self.assertEqual(result['net_benefit_by_case']['base'], D('47.5'))
        self.assertIsNone(base['modeled_cost_total'])

    def test_current_contract_retirement_account_names_receive_retirement_fee(self):
        for kind in ('plan_401k_traditional', 'plan_401k_roth', 'plan_403b', 'inherited_roth_ira'):
            p, ci = make_case()
            ci['accounts'] = [make_account(kind, value=20000)]
            with self.subTest(kind=kind):
                result = calculate_costs(ci, facts(recurring=[recurring(ci)]), self.catalog)
                self.assertEqual(result['cases']['base']['modeled_cost_total'], D(300))
