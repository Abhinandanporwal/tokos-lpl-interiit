"""CI field-only fragments and CAP parameter-derived boundaries; no supplied record claim."""
from copy import deepcopy
from datetime import date
from pathlib import Path
import unittest
from annual_tax.core import Component, Context, D
from annual_tax.policy import Policy
from annual_tax.account_events import determine, holding_period, field_state

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'TAX_DATA_STANDARD'

def account_fragment(policy):
    """Not a valid external record: only fields consumed by this unit are represented.

    USD amount derived from supplied capital-loss limit. Test-only dates exercise
    the one-year CAP rule around the current CI_SCHEMA.md date, 12 Nov 2026;
    they are constructed boundary choices, not supplied portfolio records.
    """
    amount=D(policy.find(fact_id='L-B0025-V00003')[0]['value_std'])
    lot={'lot_id':'L_test','acquisition_date':'2025-11-12','units':D('1'),
        'market_value':amount,'basis_total':amount/2,'basis_status':'known',
        'how_acquired':'purchase','donor_basis':None,'gift_date_value':None,'date_of_death_value':None}
    holding={'holding_id':'H_test','product_type':'stock','market_value':amount,
        'tax_flags':{'purchased_within_30_days':False},'income':{'character_source':'unknown'},'lots':[lot]}
    facts={k:None for k in ('retirement','roth','annuity','bank','hsa','education_or_custodial','inherited_ira','equity_compensation')}
    account={'account_id':'A_test','owner':'primary','account_type':'taxable_brokerage',
        'tax_bucket':'taxable','scope':'in_scope','value':amount,'registration':'individual',
        'account_facts':facts,'holdings':[holding]}
    return {'schema_version':'0.1.0','valuation_date':'2026-11-12','tax_year':2026,
        'accounts':[account],'unknown_fields':[],'provenance':[],
        'aggregates':{'prior_year_end_traditional_balance':{'primary':D('0'),'spouse':None}}}

class AccountEventsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.policy=Policy(DATA)

    def context(self,portfolio):
        return Context({'household':{'state':'TX'},'tax_inputs':{}},portfolio,self.policy,
            validation=Component('complete',{'structural_valid':True}))

    def test_calendar_one_year_boundary(self):
        acquired=date(2025,11,12)
        self.assertEqual(holding_period(acquired,date(2026,11,12)),'short_term')
        self.assertEqual(holding_period(acquired,date(2026,11,13)),'long_term')
        self.assertEqual(holding_period(date(2024,2,29),date(2025,2,28)),'short_term')
        self.assertEqual(holding_period(date(2024,2,29),date(2025,3,1)),'long_term')
        with self.assertRaises(ValueError): holding_period(date(2026,11,13),date(2026,11,12))

    def test_relationships_and_embedded_not_realized(self):
        portfolio=account_fragment(self.policy)
        result=determine(self.context(portfolio))
        lot=result.values['snapshot_holdings'][0]['lots'][0]
        self.assertEqual((lot['account_id'],lot['holding_id'],lot['lot_id'],lot['owner']),
            ('A_test','H_test','L_test','primary'))
        expected=portfolio['accounts'][0]['holdings'][0]['lots'][0]['basis_total']
        self.assertEqual(result.values['embedded_gain_short_term'],expected)
        self.assertEqual(result.values['embedded_gain_status'],'provisional')
        self.assertIsNone(result.values['realized_short_term_gain'])
        self.assertEqual(result.values['reported_taxable_events'],[])

    def test_unknown_basis_not_zero(self):
        portfolio=account_fragment(self.policy)
        lot=portfolio['accounts'][0]['holdings'][0]['lots'][0]
        lot['basis_total']=None;lot['basis_status']='unknown'
        result=determine(self.context(portfolio))
        self.assertIsNone(result.values['embedded_gain_short_term'])
        self.assertIsNone(result.values['snapshot_holdings'][0]['lots'][0]['snapshot_value_minus_reported_basis'])

    def test_basis_not_applicable_is_not_unknown_or_gain(self):
        portfolio=account_fragment(self.policy)
        account=portfolio['accounts'][0]
        account['account_type']='roth_ira';account['tax_bucket']='tax_free'
        lot=account['holdings'][0]['lots'][0]
        lot['basis_total']=None;lot['basis_status']='not_applicable'
        result=determine(self.context(portfolio))
        normalized=result.values['snapshot_holdings'][0]['lots'][0]
        self.assertEqual(normalized['basis_state'],'not_applicable')
        self.assertIsNone(normalized['snapshot_value_minus_reported_basis'])

    def test_gift_and_inheritance_not_assumed_purchase_period(self):
        for acquired in ('gift','inheritance'):
            portfolio=account_fragment(self.policy)
            portfolio['accounts'][0]['holdings'][0]['lots'][0]['how_acquired']=acquired
            result=determine(self.context(portfolio))
            self.assertIsNone(result.values['snapshot_holdings'][0]['lots'][0]['snapshot_holding_period'])
            self.assertEqual(result.values['embedded_gain_status'],'unsupported')

    def roth(self):
        portfolio=account_fragment(self.policy)
        account=portfolio['accounts'][0]
        account['account_type']='roth_ira';account['tax_bucket']='tax_free'
        lot=account['holdings'][0]['lots'][0]
        lot['basis_total']=None;lot['basis_status']='not_applicable'
        amount=account['value']
        account['account_facts']['roth']={'first_contribution_year':2025,
            'conversions':[],'distributions_this_year':{'amount':amount,'taxable_part':amount/2}}
        return portfolio

    def test_roth_explicit_reported_part_is_only_event(self):
        portfolio=self.roth()
        result=determine(self.context(portfolio))
        events=result.values['reported_taxable_events']
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]['amount'],portfolio['accounts'][0]['value']/2)
        self.assertEqual(events[0]['taxability_path'],'caller_supplied_taxable_part_not_recomputed')
        self.assertFalse(events[0]['distribution_ordering_verified'])

    def test_roth_unknown_timing_gross_or_owner_withheld(self):
        for mode in ('year','gross','owner'):
            portfolio=self.roth()
            if mode=='year':portfolio['tax_year']=2025
            elif mode=='gross':portfolio['accounts'][0]['account_facts']['roth']['distributions_this_year']['amount']=None
            else:portfolio['accounts'][0]['owner']='joint'
            result=determine(self.context(portfolio))
            self.assertIsNone(result.values['reported_taxable_events'][0]['amount'])

    def test_roth_unknown_flagged_default_not_known_zero(self):
        portfolio=self.roth()
        path='/accounts/0/account_facts/roth/distributions_this_year/taxable_part'
        portfolio['accounts'][0]['account_facts']['roth']['distributions_this_year']['taxable_part']=D('0')
        portfolio['unknown_fields']=[path]
        result=determine(self.context(portfolio))
        self.assertIsNone(result.values['reported_taxable_events'][0]['amount'])

    def test_retirement_prior_balance_and_rmd_are_not_duplicate_events(self):
        portfolio=account_fragment(self.policy)
        account=portfolio['accounts'][0]
        account['account_type']='traditional_ira';account['tax_bucket']='tax_deferred'
        account['holdings'][0]['lots'][0].update(basis_total=None,basis_status='not_applicable')
        account['account_facts']['retirement']={
            'after_tax_basis':D('0'),'prior_year_end_balance':account['value'],
            'distributions_taken_this_year':account['value']/2,'rmd_taken_this_year':D('0')}
        portfolio['unknown_fields']=['/accounts/0/account_facts/retirement/rmd_taken_this_year',
            '/aggregates/prior_year_end_traditional_balance/primary']
        result=determine(self.context(portfolio))
        self.assertEqual(result.values['reported_taxable_events'],[])
        self.assertEqual(len(result.values['unresolved_reported_distributions']),1)
        self.assertIsNone(result.values['snapshot_accounts'][0]['rmd_reference']['taken_reported'])
        self.assertIsNone(result.values['prior_year_end_traditional_balance_reported']['primary'])

    def test_multiple_snapshot_accounts_do_not_create_sales(self):
        portfolio=account_fragment(self.policy)
        second=deepcopy(portfolio['accounts'][0]);second['account_id']='A_second'
        second['owner']='spouse';second['holdings'][0]['holding_id']='H_second'
        second['holdings'][0]['lots'][0]['lot_id']='L_second'
        second['holdings'][0]['lots'][0]['acquisition_date']='2025-11-06'
        portfolio['accounts'].append(second)
        result=determine(self.context(portfolio))
        self.assertEqual(len(result.values['snapshot_accounts']),2)
        self.assertEqual(len(result.values['snapshot_holdings']),2)
        self.assertIsNone(result.values['taxable_events'])
        self.assertGreater(result.values['embedded_gain_short_term'],0)
        self.assertGreater(result.values['embedded_gain_long_term'],0)

    def test_validated_new_ci_reports_roth_part_once(self):
        # User-authorized full synthetic fixture; never claimed as supplied data.
        from tests.new_ci_fixture import make_case,make_account,reconcile
        from annual_tax.inputs import validate
        from annual_tax.realizations import determine as dispatch
        persona,portfolio=make_case()
        account=make_account('roth_ira')
        limit=D(self.policy.find(fact_id='L-B0025-V00003')[0]['value_std'])
        account['account_facts']['roth']['distributions_this_year']={'amount':limit,'taxable_part':limit/2}
        portfolio['accounts']=[account]
        reconcile(persona,portfolio)
        validation=validate(persona,portfolio,self.policy)
        self.assertTrue(validation.values['structural_valid'],validation.issues)
        result=dispatch(Context(persona,portfolio,self.policy,validation=validation))
        self.assertEqual(len(result.values['reported_taxable_events']),1)
        self.assertEqual(result.values['reported_taxable_events'][0]['amount'],limit/2)
        self.assertIsNone(result.values['realized_long_term_gain'])

    def test_latest_only_dispatch_rejects_flat_or_malformed_contract(self):
        from annual_tax.realizations import determine as dispatch
        for portfolio in ({'holdings': []}, {'schema_version':'1.0.0','accounts':[]},
                          {'schema_version':'0.1.0','accounts':{}}, None):
            result=dispatch(self.context(portfolio))
            self.assertEqual(result.status,'needs_input')
            self.assertIsNone(result.values['taxable_events'])
            self.assertEqual(result.issues[0].source,'CI_PI/ci/schema/ci.schema.json')

    def test_latest_contract_validation_failure_is_safe(self):
        from annual_tax.realizations import determine as dispatch
        ctx=self.context({'schema_version':'0.1.0','accounts':[]})
        ctx.validation=Component('needs_input',{'structural_valid':False})
        result=dispatch(ctx)
        self.assertEqual(result.status,'needs_input')
        self.assertEqual(result.issues[0].code,'invalid_event_dependencies')

if __name__=='__main__': unittest.main()
