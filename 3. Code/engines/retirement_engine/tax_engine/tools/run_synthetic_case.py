"""Explicit synthetic smoke case, authorized by the user's request for random inputs."""
import json,re,random,sys,csv
from pathlib import Path
from decimal import Decimal as D
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from annual_tax.engine import AnnualTaxEngine
from annual_tax.core import serialize
from jsonschema import Draft202012Validator,FormatChecker
source=ROOT if (ROOT/'Persona').exists() else Path(r'<user folder>\Desktop\annual_tax_engine')
schema=json.loads(re.search(r'```json\s*(.*?)```',(source/'Persona/PERSONA_SCHEMA.md').read_text(encoding='utf-8'),re.S)[1])
# The CI record is built the same way: from the supplied schema itself, not from
# the test fixtures, so this case stays an independent check that a record
# satisfying the published contract reaches the engine.
ci_schema=json.loads((source/'CI_PI/ci/schema/ci.schema.json').read_text(encoding='utf-8'))
def fill(n,root=None):
 root=root if root is not None else schema
 if '$ref' in n:
  x=root
  for k in n['$ref'][2:].split('/'):x=x[k]
  return fill(x,root)
 if 'const' in n:return n['const']
 if 'enum' in n:return None if None in n['enum'] else n['enum'][0]
 for key in ['oneOf','anyOf']:
  if key in n:
   opt=next((o for o in n[key] if o.get('type')=='null'),n[key][0]);return fill(opt,root)
 t=n.get('type')
 if isinstance(t,list):
  if 'null' in t:return None
  t=t[0]
 if t=='object':return {k:fill(v,root) for k,v in n.get('properties',{}).items()}
 if t=='array':return []
 if t=='boolean':return False
 if t in ['number','integer']:return n.get('minimum',n.get('exclusiveMinimum',0)+0.1 if 'exclusiveMinimum' in n else 0)
 if t=='string':return '2026-11-07' if n.get('format')=='date' else 'synthetic'
 return None
rng=random.Random(20261112)
salary=rng.randrange(120000,180001,1000)
wealth=rng.randrange(200000,500001,10000)
p=fill(schema)
p.update(persona_id='SYNTH_RANDOM_001',label='Synthetic Texas employee; not a supplied client',origin='boundary',seed=20261112,valuation_date='2026-11-07',tax_year=2026)
p['generation'].update(tier='hand_specified',log_density=None,density_percentile=None,passes_realism_checklist=None,coverage_cell=None)
h=p['household'];h.update(filing_status='single',state='TX',retirement_state=None,spouse=None,full_year_state_resident=True,local_jurisdiction=None,school_district=None,other_state_income_states=[],planned_move=None,spouse_death_year=None,mfs_facts=None)
a=h['primary'];a.update(date_of_birth='1986-03-15',retirement_age=67,tax_residency_status='us_citizen',employment_status='employee',has_valid_ssn=True)
a['earned_income'].update(annual_gross=salary,real_growth_rate=0,self_employed=False)
a['social_security'].update(claim_age=67,annual_benefit_at_claim_age=0,benefit_at_full_retirement_age=0)
a['health'].update(coverage_before_medicare='employer',enrolled_in_medicare=False)
a['rmd_taken_this_year']=0
a['plan_features']={k:False for k in a['plan_features']}
r=p['retirement'];r.update(withdrawal_start_age=67,withdrawal_rate=0.04,survivor_spending_fraction=None,essential_spending_share=0.7,pension_lump_sum_offered=None)
r['income_need'].update(annual_amount=60000,basis='pre_tax')
p['wealth']['investable_wealth']=wealth
p['risk'].update(change_vs_current='same',max_tolerable_loss=0.25)   # schema 0.6.0 replaced the five-level tolerance label with a direction
p['tax_inputs'].update(deduction_method='standard',itemized_amount=None,itemized_components=None)
p['unknown_fields']=[]
# All values are explicit synthetic test choices, not inferred client facts.
p['provenance']=[dict(field='/'+k,source_type='synthetic',confidence='low',source='User-authorized synthetic test; seed 20261112',note='Every client fact in this block is an invented test choice; not a supplied record.') for k in p if k not in ['provenance','unknown_fields','derived']]
ci=fill(ci_schema,ci_schema)
ci.update(ci_id='SYNTH_CI_001',persona_id=p['persona_id'],persona_schema_version=p['schema_version'],variant_id='synthetic_random',origin='boundary',valuation_date=p['valuation_date'],tax_year=p['tax_year'],dollar_basis='2026_usd',total_value=wealth,unknown_fields=[],derived={k:None for k in ci['derived']})
ci['generation'].update(tier='hand_specified',seed=20261112,generator_version='run_synthetic_case',plausibility_score=None,plausibility_percentile=None,coverage_cell=None)
ci['wealth_reconciliation'].update(persona_investable_wealth=wealth,excluded_value=0,difference=0,tolerance=0,**{'pass':True})
ci['value_by_scope'].update(in_scope=wealth,held_away=0,restricted=0)
ci['aggregates']['prior_year_end_traditional_balance']={'primary':0,'spouse':None}
acct=fill(ci_schema['properties']['accounts']['items'],ci_schema)
acct.update(account_id='SYNTH_A01',account_type='taxable_brokerage',tax_bucket='taxable',owner='primary',registration='individual',scope='in_scope',custodian_other_firm=False,transferable_in_kind=True,value=wealth)
acct['advisory_fee'].update(rate=0,paid_from_account_id='SYNTH_A01')
acct['plan_fee'].update(annual_amount=None,rate=None)                       # a plan fee belongs only to an employer-plan account
acct['account_facts']={k:None for k in acct['account_facts']}
hold=fill(ci_schema['$defs']['holding'] if 'holding' in ci_schema.get('$defs',{}) else ci_schema['properties']['accounts']['items']['properties']['holdings']['items'],ci_schema)
hold.update(holding_id='SYNTH_H01',holding_name='Synthetic equity ETF holding',product_type='etf',exposure_class='us_large_cap',data_domain='etfs_and_mutual_funds',market_value=wealth,units=100)
hold['product_ref'].update(ticker=None,cusip=None,catalog_id=None)
hold['performance_source'].update(kind='labelled_proxy',series_ref=None,first_date=None,proxy_label='SYNTHETIC_TEST_PROXY',proxy_reason='Test-only placeholder; no market data or return calculation claimed.',distribution_data_tier=None,data_tier_label='C')
hold['costs'].update(expense_ratio_gross=0.001,expense_ratio_net=0.001,fee_12b1=0,front_load=0,cost_to_sell_per_trade=0,cost_to_sell_pct=0,expense_source='team_assumption')
hold['exit_terms'].update(kind='none',applies_to=None,anchor_date=None,end_date=None,schedule=[],free_withdrawal_pct=None,market_value_adjustment=None)
hold['income'].update({k:0 for k in hold['income'] if k not in ['tax_exempt_issuer_state','character_source']});hold['income'].update(tax_exempt_issuer_state=None,character_source='assumption')
hold['liquidity'].update(sellable=True,days_to_sell=0,lockup_end_date=None,redemption_frequency='daily')
lot=fill(ci_schema['properties']['accounts']['items']['properties']['holdings']['items']['properties']['lots']['items'],ci_schema)
lot.update(lot_id='SYNTH_L01',acquisition_date='2022-05-10',units=100,market_value=wealth,basis_total=wealth-25000,basis_status='known',how_acquired='purchase',donor_basis=None,gift_date_value=None,date_of_death_value=None)
hold['lots']=[lot];acct['holdings']=[hold];ci['accounts']=[acct]
ci['provenance']=[dict(field='/accounts',source_type='synthetic',confidence='low',source='User-authorized synthetic test; seed 20261112',note='Every account, holding and lot fact is an invented test choice; not a supplied record.'),
                  dict(field='/wealth_reconciliation',source_type='synthetic',confidence='low',source='User-authorized synthetic test; seed 20261112',note='Test-only arithmetic values; no excluded assets asserted.')]
# is_synthetic is False in the CI-specific sense: basis/date are exact scenario
# facts, not imputed to fill a source holding gap. Entire case is explicitly synthetic.
base=ROOT/'examples/synthetic_random_001';base.mkdir(parents=True,exist_ok=True)
def save(name,x):(base/name).write_text(json.dumps(serialize(x),indent=2)+'\n',encoding='utf-8')
save('persona.json',p);save('ci.json',ci)
engine=AnnualTaxEngine()
result=engine.calculate(p,ci,'synthetic_random_001')
save('result.json',result)
# Predict separately from raw supplied parameters, without engine arithmetic helpers.
rows=list(csv.DictReader((source/'TAX_DATA_STANDARD/tables/federal_facts.csv').open(encoding='utf-8-sig')))
stdrows=[x for x in rows if x['tax_year']=='2026' and x['filing_status']=='single' and x['param'] in ['standard_deduction','standard_deduction_single'] and x['unit_std']=='usd']
stdvalues={D(x['value_std']) for x in stdrows};assert len(stdvalues)==1
std=stdvalues.pop();taxable=max(D(0),D(salary)-std)
br=[x for x in rows if x['tax_year']=='2026' and x['filing_status']=='single' and x['param'].startswith('ordinary_brackets.')]
groups={}
for x in br:groups.setdefault(int(x['condition'].replace('row ','')),{})[x['param']]=D(x['value_std'])
expected=D(0);low=D(0)
for i,g in sorted(groups.items()):
 up=g.get('ordinary_brackets.up_to_taxable_income',taxable)
 expected+=max(D(0),min(taxable,up)-low)*g['ordinary_brackets.rate'];low=up
checks={
 'validation_complete':result['components']['validation']['status']=='complete',
 'schema_valid':not list(Draft202012Validator(schema,format_checker=FormatChecker()).iter_errors(p)),
 'no_missing_client_inputs':not result['missing_inputs'],
 'represented_gross_matches':D(result['components']['income']['values']['represented_income_gross'])==D(salary),
 'deduction_matches':D(result['components']['federal']['values']['standard_deduction_on_represented_income'])==std,
 'taxable_matches':D(result['components']['federal']['values']['taxable_represented_income'])==taxable,
 'regular_schedule_matches':D(result['components']['federal']['values']['regular_rate_schedule_tax_on_represented_income'])==expected,
 'state_zero':D(result['components']['state']['values']['annual_income_tax'])==0,
 'local_zero':D(result['components']['local']['values']['annual_income_tax'])==0,
 'no_unrealized_gain_as_income':D(result['components']['income']['values']['represented_income_gross'])==D(salary),
 'annual_total_honestly_unavailable':result['annual_income_tax_total'] is None and result['finality_status']=='unsupported'}
save('expected.json',dict(synthetic=True,seed=20261112,salary=salary,portfolio_value=wealth,standard_deduction=std,taxable_represented_income=taxable,regular_rate_schedule_tax=expected,state_income_tax=0,local_income_tax=0,annual_income_tax_total=None,finality_status='unsupported',policy_fact_ids=[x['fact_id'] for x in stdrows+br]))
save('verification.json',dict(checks=checks,all_passed=all(checks.values()),scope='One valid synthetic scenario; numerical subcomponents checked, not certification of complete annual tax coverage.'))
print(json.dumps(dict(salary=salary,portfolio=wealth,deduction=str(std),taxable=str(taxable),regular_tax=str(expected),validation=result['components']['validation']['status'],finality=result['finality_status'],checks=checks),indent=2))
assert all(checks.values()),'Synthetic case failed; inspect result and verification.'
