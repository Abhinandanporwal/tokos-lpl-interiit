"""Runnable synthetic examples of the supplied nested CI 0.1.0 contract."""
from pathlib import Path
import json,sys,csv
from decimal import Decimal as D
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from new_ci_fixture import make_case,make_account,reconcile
from annual_tax.engine import AnnualTaxEngine,source_root
from annual_tax.core import serialize
from annual_tax.reporting import summarize

def input_numbers(x):
    if isinstance(x,D):return int(x) if x==x.to_integral_value() else float(x)
    if isinstance(x,dict):return {k:input_numbers(v) for k,v in x.items()}
    if isinstance(x,list):return [input_numbers(v) for v in x]
    return x
def save(path,value,inputs=False):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(input_numbers(value) if inputs else serialize(value),indent=2)+'\n',encoding='utf-8')
def reference_regular(gross):
    with (source_root()/'TAX_DATA_STANDARD/tables/federal_facts.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    std=[r for r in rows if r['param']=='standard_deduction' and r['filing_status']=='single' and r['tax_year']=='2026'];assert len(std)==1
    taxable=max(D(0),D(gross)-D(std[0]['value_std']));bands={}
    for row in rows:
        if row['filing_status']=='single' and row['tax_year']=='2026' and row['param'].startswith('ordinary_brackets.'):
            bands.setdefault(int(row['condition'].replace('row ','')),{})[row['param']]=D(row['value_std'])
    tax,lower=D(0),D(0)
    for _,band in sorted(bands.items()):
        upper=band.get('ordinary_brackets.up_to_taxable_income',taxable)
        tax+=max(D(0),min(taxable,upper)-lower)*band['ordinary_brackets.rate'];lower=upper
    return tax
def run():
    engine=AnnualTaxEngine();reports=[]
    for n in range(1,5):
        p,ci=make_case();ci['ci_id']=f'CI010_DEMO_{n:02}'
        if n==1:
            h=ci['accounts'][0]['holdings'][0];lot=h['lots'][0]
            other=dict(lot,lot_id='L_SHORT',acquisition_date='2026-10-01',units=40,market_value=40000,basis_total=45000)
            lot.update(lot_id='L_LONG',units=60,market_value=60000,basis_total=50000);h['lots']=[lot,other]
            expected={'embedded_short':-5000,'embedded_long':10000,'regular_diagnostic':reference_regular(133000),'realized_gains':None}
        elif n==2:
            ci['accounts']=[make_account('roth_ira','A_ROTH',100000)]
            ci['accounts'][0]['account_facts']['roth']['distributions_this_year']={'amount':10000,'taxable_part':2500}
            expected={'reported_ordinary_event':2500,'represented_gross':135500,'regular_diagnostic':reference_regular(135500),'roth_ordering_verified':False}
        elif n==3:
            ci['accounts'][0]['holdings'][0]['lots'][0].update(basis_total=None,basis_status='unknown')
            ci['unknown_fields']=['/accounts/0/holdings/0/lots/0/basis_total']
            expected={'embedded_short':None,'embedded_long':None,'finality':'needs_input','no_imputed_basis':True}
        else:
            ci['accounts']=[make_account('taxable_brokerage','A_TAX',100000),make_account('traditional_ira','A_IRA',200000),make_account('annuity_nonqualified','A_ANN',50000)]
            ci['accounts'][1]['account_facts']['retirement']['distributions_taken_this_year']=5000
            expected={'retirement_tax_character':'unsupported','annuity_annual_event':'unsupported','prior_ira_balance':200000,'annual_total':None}
        reconcile(p,ci)
        folder=ROOT/'examples/ci010'/f'{n:02}'
        save(folder/'persona.json',p,True);save(folder/'ci.json',ci,True);save(folder/'expected.json',expected)
        r=engine.calculate(p,ci,ci['ci_id']);rv=r['components']['realizations']['values'];fv=r['components']['federal']['values']
        checks={'structural_valid':r['components']['validation']['values']['structural_valid'],'annual_total_not_invented':r['annual_income_tax_total'] is None,'new_contract_selected':r['policy_snapshot'].get('selected_ci_contract')=='CI_PI/ci/schema/ci.schema.json'}
        if n==1:checks.update(short=D(rv['embedded_gain_short_term'])==-5000,long=D(rv['embedded_gain_long_term'])==10000,no_realizations=rv['realized_short_term_gain'] is None,regular=D(fv['regular_rate_schedule_tax_on_represented_income'])==expected['regular_diagnostic'])
        if n==2:checks.update(reported_taxable_once=D(r['components']['income']['values']['represented_income_gross'])==135500,regular=D(fv['regular_rate_schedule_tax_on_represented_income'])==expected['regular_diagnostic'])
        if n==3:checks.update(no_imputed_basis=rv['embedded_gain_short_term'] is None and rv['embedded_gain_long_term'] is None,status=r['finality_status']=='needs_input')
        if n==4:
            codes={i['code'] for i in r['unsupported_rules']}
            checks.update(retirement_refused='retirement_taxable_character_unresolved' in codes,annuity_refused='annuity_event_amount_missing' in codes,prior_balance=D(rv['prior_year_end_traditional_balance_reported']['primary'])==200000)
        save(folder/'result.json',r);save(folder/'summary.json',summarize(r));save(folder/'verification.json',{'checks':checks,'passed':all(checks.values())})
        reports.append({'case':n,'passed':all(checks.values()),'checks':checks,'finality':r['finality_status']})
    save(ROOT/'outputs/ci010_examples_verification.json',{'cases':reports,'all_passed':all(r['passed'] for r in reports)})
    print(json.dumps(reports,indent=2));assert all(r['passed'] for r in reports)
if __name__=='__main__':run()
