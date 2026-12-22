"""Fresh nested-CI contract tests; all client records here are authorized synthetic.

Expected outcomes derive from supplied CI_SCHEMA.md sections 3-6, its JSON
schema, and Persona schema 0.5.0. No external tax law or market data is used.
"""
from __future__ import annotations
import copy
import unittest
from pathlib import Path
from types import SimpleNamespace

from annual_tax.core import D
from annual_tax.inputs import validate
from annual_tax.new_ci import BUCKET, NEW_CI_SOURCE, is_new_ci, validate_new
from tests.new_ci_fixture import make_account, make_case, reconcile


class NestedCIValidationTests(unittest.TestCase):
    policy = SimpleNamespace(root=Path(__file__).resolve().parents[1] / 'TAX_DATA_STANDARD')

    def run_case(self, persona, ci):
        return validate(persona, ci, self.policy)

    def invalid(self, persona, ci, path=None):
        result = self.run_case(persona, ci)
        self.assertFalse(result.values['structural_valid'], [(i.code, i.path) for i in result.issues])
        if path:
            self.assertTrue(any(i.path == path for i in result.issues), [(i.code, i.path) for i in result.issues])
        return result

    def test_new_contract_dispatch_and_no_legacy_fields(self):
        persona, ci = make_case()
        result = self.run_case(persona, ci)
        self.assertEqual(result.status, 'complete')
        self.assertTrue(result.values['structural_valid'])
        self.assertEqual(result.values['contract_source'], NEW_CI_SOURCE)
        self.assertNotIn('holdings', ci)
        self.assertNotIn('total_market_value', ci)

    def test_unknown_version_cannot_fall_back_to_flat_legacy(self):
        persona, ci = make_case()
        ci['schema_version'] = '0.2.0'      #: 0.1.1 and 0.1.2 are known versions now
        self.assertTrue(is_new_ci(ci))
        self.invalid(persona, ci, '/portfolio/schema_version')
        self.assertTrue(is_new_ci({'schema_version': None}))
        self.assertTrue(is_new_ci({'accounts': []}))
        self.assertTrue(is_new_ci({'ci_id': ''}))
        self.assertFalse(is_new_ci({'ci_portfolio_id': 'CI_P01_001'}))

    def test_every_supplied_account_type_maps_to_its_required_block(self):
        for account_type in BUCKET:
            with self.subTest(account_type=account_type):
                persona, ci = make_case()
                ci['accounts'] = [make_account(account_type)]
                reconcile(persona, ci)
                result = self.run_case(persona, ci)
                self.assertTrue(result.values['structural_valid'], [(i.code, i.path) for i in result.issues])

    def test_account_holding_and_lot_sums_are_all_enforced(self):
        for level in ['account', 'holding', 'lot', 'total']:
            persona, ci = make_case()
            if level == 'account':
                ci['accounts'][0]['value'] += 1
            elif level == 'holding':
                ci['accounts'][0]['holdings'][0]['market_value'] += 1
            elif level == 'lot':
                ci['accounts'][0]['holdings'][0]['lots'][0]['market_value'] += 1
            else:
                ci['total_value'] += 1
            with self.subTest(level=level):
                self.invalid(persona, ci)

    def test_wealth_reconciliation_uses_excluded_value_and_actual_persona(self):
        persona, ci = make_case()
        ci['wealth_reconciliation']['excluded_value'] = D('100')
        reconcile(persona, ci)
        result = self.run_case(persona, ci)
        self.assertTrue(result.values['structural_valid'])
        self.assertEqual(result.status, 'unsupported')
        self.assertTrue(any(i.code == 'excluded_wealth_tax_gap' for i in result.issues))
        ci['wealth_reconciliation']['persona_investable_wealth'] += 1
        self.invalid(persona, ci)

    def test_reconciliation_difference_pass_and_tolerance_not_trusted(self):
        for field, bad in [('difference', 1), ('pass', False)]:
            persona, ci = make_case()
            ci['wealth_reconciliation'][field] = bad
            with self.subTest(field=field):
                self.invalid(persona, ci, '/portfolio/wealth_reconciliation/' + field)

    def test_unknown_excluded_zero_is_not_a_confirmed_zero(self):
        persona, ci = make_case()
        ci['unknown_fields'] = ['/wealth_reconciliation/excluded_value']
        result = self.invalid(persona, ci, '/portfolio/wealth_reconciliation/excluded_value')
        self.assertEqual(result.values['field_states']['/portfolio/wealth_reconciliation/excluded_value'], 'unknown')

    def test_scope_values_include_held_away_and_restricted_accounts(self):
        persona, ci = make_case()
        ci['accounts'].extend([make_account('traditional_ira', 'HELD', D('200'), scope='held_away'), make_account('education_529', 'RESTRICTED', D('300'), scope='restricted')])
        reconcile(persona, ci)
        self.assertTrue(self.run_case(persona, ci).values['structural_valid'])
        ci['value_by_scope']['held_away'] = 0
        self.invalid(persona, ci, '/portfolio/value_by_scope/held_away')

    def test_scope_and_bucket_must_follow_account_table(self):
        persona, ci = make_case()
        ci['accounts'][0]['tax_bucket'] = 'tax_free'
        self.invalid(persona, ci, '/portfolio/accounts/0/tax_bucket')
        persona, ci = make_case()
        ci['accounts'][0]['scope'] = 'restricted'
        reconcile(persona, ci)
        self.invalid(persona, ci, '/portfolio/accounts/0/scope')

    def test_account_holding_lot_identifiers_unique_across_all_accounts(self):
        for level in ['account_id', 'holding_id', 'lot_id']:
            persona, ci = make_case()
            second = make_account(account_id='A_OTHER')
            if level == 'account_id':
                second['account_id'] = ci['accounts'][0]['account_id']
            elif level == 'holding_id':
                second['holdings'][0]['holding_id'] = ci['accounts'][0]['holdings'][0]['holding_id']
            else:
                second['holdings'][0]['lots'][0]['lot_id'] = ci['accounts'][0]['holdings'][0]['lots'][0]['lot_id']
            ci['accounts'].append(second)
            reconcile(persona, ci)
            with self.subTest(level=level):
                self.invalid(persona, ci)

    def test_owner_relationship_and_trust_owner_preservation(self):
        for owner in ['spouse', 'joint']:
            persona, ci = make_case()
            ci['accounts'][0]['owner'] = owner
            with self.subTest(owner=owner):
                self.invalid(persona, ci, '/portfolio/accounts/0/owner')
        persona, ci = make_case()
        ci['accounts'][0]['owner'] = 'trust'
        ci['accounts'][0]['registration'] = 'trust'
        before = copy.deepcopy(ci)
        self.assertTrue(self.run_case(persona, ci).values['structural_valid'])
        self.assertEqual(ci, before)
        self.assertEqual(ci['accounts'][0]['owner'], 'trust')

    def test_undefined_actions_and_extra_holding_fields_rejected(self):
        persona, ci = make_case()
        ci['actions'] = []
        self.invalid(persona, ci)
        persona, ci = make_case()
        ci['accounts'][0]['holdings'][0]['sale_proceeds'] = 0
        self.invalid(persona, ci)

    def test_required_account_facts_and_inapplicable_blocks(self):
        persona, ci = make_case()
        ci['accounts'] = [make_account('traditional_ira')]
        reconcile(persona, ci)
        ci['accounts'][0]['account_facts']['retirement'] = None
        self.invalid(persona, ci)
        persona, ci = make_case()
        ci['accounts'][0]['account_facts']['bank'] = make_account('bank_deposit')['account_facts']['bank']
        self.invalid(persona, ci, '/portfolio/accounts/0/account_facts/bank')

    def test_basis_status_and_unknown_basis_are_preserved_without_imputation(self):
        persona, ci = make_case()
        lot = ci['accounts'][0]['holdings'][0]['lots'][0]
        lot.update(basis_status='unknown', basis_total=None)
        path = '/accounts/0/holdings/0/lots/0/basis_total'
        ci['unknown_fields'].append(path)
        result = self.run_case(persona, ci)
        self.assertTrue(result.values['structural_valid'])
        self.assertEqual(result.status, 'needs_input')
        self.assertEqual(result.values['field_states']['/portfolio' + path], 'unknown')
        self.assertIsNone(lot['basis_total'])
        lot['basis_total'] = 0
        self.invalid(persona, ci)

    def test_non_taxable_lot_basis_and_single_lot_rule(self):
        persona, ci = make_case()
        ci['accounts'] = [make_account('roth_ira')]
        reconcile(persona, ci)
        holding = ci['accounts'][0]['holdings'][0]
        holding['lots'][0]['basis_total'] = 0
        self.invalid(persona, ci)
        holding['lots'][0]['basis_total'] = None
        holding['lots'].append(copy.deepcopy(holding['lots'][0]))
        holding['lots'][1]['lot_id'] += '_TWO'
        for lot in holding['lots']:
            lot['market_value'] = D(str(holding['market_value'])) / 2
            lot['units'] = D('50')
        self.invalid(persona, ci, '/portfolio/accounts/0/holdings/0/lots')

    def test_unknown_pointer_aliases_and_unknown_parent_are_rejected(self):
        for path in ['/accounts/-1/value', '/accounts/00/value', '/accounts/0', '/accounts/0/holdings', '/accounts/0/account_facts']:
            persona, ci = make_case()
            ci['unknown_fields'] = [path]
            with self.subTest(path=path):
                self.invalid(persona, ci)

    def test_unknown_nonzero_default_requires_documented_provenance(self):
        persona, ci = make_case()
        ci['unknown_fields'] = ['/accounts/0/value']
        self.invalid(persona, ci)

    def test_derived_unset_and_inapplicable_basis_have_distinct_states(self):
        persona, ci = make_case()
        ci['accounts'] = [make_account('roth_ira')]
        reconcile(persona, ci)
        result = self.run_case(persona, ci)
        states = result.values['field_states']
        self.assertEqual(states['/portfolio/derived/embedded_gain_long_term'], 'intentionally_unset')
        self.assertEqual(states['/portfolio/accounts/0/holdings/0/lots/0/basis_total'], 'not_applicable')
        self.assertEqual(states['/portfolio/accounts/0/account_facts/retirement'], 'not_applicable')

    def test_nonfinite_money_bad_dates_and_units_fail_safely(self):
        persona, ci = make_case()
        ci['accounts'][0]['value'] = D('NaN')
        self.invalid(persona, ci, '/portfolio/accounts/0/value')
        persona, ci = make_case()
        ci['accounts'][0]['holdings'][0]['lots'][0]['acquisition_date'] = '2026-02-30'
        self.invalid(persona, ci)
        persona, ci = make_case()
        ci['accounts'][0]['holdings'][0]['lots'][0]['units'] = D('99')
        self.invalid(persona, ci, '/portfolio/accounts/0/holdings/0/units')

    def test_future_lot_and_exit_schedule_relationships(self):
        persona, ci = make_case()
        ci['accounts'][0]['holdings'][0]['lots'][0]['acquisition_date'] = '2027-01-01'
        self.invalid(persona, ci)
        persona, ci = make_case()
        terms = ci['accounts'][0]['holdings'][0]['exit_terms']
        terms.update(kind='redemption_fee', applies_to='sale', anchor_date='2026-01-01', end_date='2025-01-01', schedule=[{'from_year': 2, 'rate': D('.01')}, {'from_year': 1, 'rate': D('.01')}])
        self.invalid(persona, ci)

    def test_income_shares_and_proxy_requirements(self):
        persona, ci = make_case()
        income = ci['accounts'][0]['holdings'][0]['income']
        income.update(ordinary_interest=D('.6'), qualified_dividend=D('.6'))
        self.invalid(persona, ci, '/portfolio/accounts/0/holdings/0/income')
        persona, ci = make_case()
        ci['accounts'][0]['holdings'][0]['performance_source']['proxy_reason'] = None
        self.invalid(persona, ci)

    def test_deposit_rate_cap_never_mistaken_for_national_rate(self):
        persona, ci = make_case()
        ci['accounts'] = [make_account('bank_deposit')]
        reconcile(persona, ci)
        ci['accounts'][0]['holdings'][0]['performance_source']['series_ref'] = 'Savings | Rate Cap'
        self.invalid(persona, ci)

    def test_advisory_fee_account_must_exist(self):
        persona, ci = make_case()
        ci['accounts'][0]['advisory_fee']['paid_from_account_id'] = 'ABSENT'
        self.invalid(persona, ci, '/portfolio/accounts/0/advisory_fee/paid_from_account_id')

    def test_annuity_wrapper_and_qualification(self):
        persona, ci = make_case()
        ci['accounts'][0]['holdings'][0]['product_type'] = 'fixed_annuity'
        self.invalid(persona, ci)
        persona, ci = make_case()
        ci['accounts'] = [make_account('annuity_qualified')]
        reconcile(persona, ci)
        ci['accounts'][0]['account_facts']['annuity']['qualified'] = False
        self.invalid(persona, ci)

    def test_roth_taxable_part_cannot_exceed_actual_reported_amount(self):
        persona, ci = make_case()
        ci['accounts'] = [make_account('roth_ira')]
        reconcile(persona, ci)
        ci['accounts'][0]['account_facts']['roth']['distributions_this_year'] = {'amount': 0, 'taxable_part': 1}
        self.invalid(persona, ci, '/portfolio/accounts/0/account_facts/roth/distributions_this_year/taxable_part')

    def test_prior_year_aggregate_includes_ira_across_scopes_excludes_plans(self):
        persona, ci = make_case()
        ci['accounts'] = [make_account('traditional_ira', 'IRA_A', 100), make_account('sep_ira', 'IRA_B', 200, scope='held_away'), make_account('plan_401k_traditional', 'PLAN', 300)]
        reconcile(persona, ci)
        self.assertEqual(ci['aggregates']['prior_year_end_traditional_balance']['primary'], D('300'))
        self.assertTrue(self.run_case(persona, ci).values['structural_valid'])
        ci['aggregates']['prior_year_end_traditional_balance']['primary'] = 600
        self.invalid(persona, ci, '/portfolio/aggregates/prior_year_end_traditional_balance/primary')

    def test_mismatched_dollars_and_annual_counter_year_are_explicit(self):
        persona, ci = make_case()
        ci['dollar_basis'] = '2025_usd'
        result = self.invalid(persona, ci)
        self.assertTrue(any(i.code == 'unsupported_dollar_basis' for i in result.issues))
        persona, ci = make_case()
        persona['tax_year'] = ci['tax_year'] = 2025
        result = self.run_case(persona, ci)
        self.assertTrue(any(i.code == 'annual_fact_year_ambiguous' for i in result.issues))

    def test_error_messages_do_not_echo_input_values(self):
        persona, ci = make_case()
        private_marker = 'DO_NOT_ECHO_PRIVATE_VALUE'
        ci['accounts'][0]['account_type'] = private_marker
        result = self.invalid(persona, ci)
        self.assertFalse(any(private_marker in issue.message for issue in result.issues))


if __name__ == '__main__':
    unittest.main()
