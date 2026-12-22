"""Eleven user-authorized synthetic scenarios; offline independent expectations.

PASS means expected numeric behavior or correct refusal, never full annual coverage.
"""
from __future__ import annotations
import copy, csv, json, sys
from decimal import Decimal as D
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from annual_tax.engine import AnnualTaxEngine,source_root
from annual_tax.core import serialize
from annual_tax.federal import net_capital

def input_numbers(value):
    if isinstance(value,D):return int(value) if value==value.to_integral_value() else float(value)
    if isinstance(value,dict):return {k:input_numbers(v) for k,v in value.items()}
    if isinstance(value,list):return [input_numbers(v) for v in value]
    return value

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(serialize(value),indent=2)+'\n',encoding='utf-8')

def cases():
    sys.path.insert(0,str(ROOT/'tests'))
    from new_ci_fixture import make_case,make_account,reconcile
    p,ci=make_case()
    ci['accounts'][0]['holdings'][0]['lots'][0]['basis_total']=75000
    def fresh(n,title):
        a,b=copy.deepcopy(p),copy.deepcopy(ci)
        a['persona_id']=f'SYNTH_MATRIX_{n:02}';a['label']='Synthetic: '+title
        a['household']['primary']['earned_income']['annual_gross']=133000
        b['persona_id']=a['persona_id'];b['ci_id']=f'SYNTH_CI_{n:02}'
        return {'id':f'{n:02}','title':title,'persona':a,'ci':b,'mode':'numeric'}
    def child():
        return dict(age=8,relationship='child',annual_support_cost=12000,supported_until_age=22,special_needs=False,claimed_as_tax_dependent=True,months_lived_with_client=12,full_time_student=False,own_gross_income=0,us_citizen_or_resident=True,custody_nights_per_year=365,aotc_years_claimed=0)   # schema 0.9.0: the four-tax-year limit of the American Opportunity Credit
    def stream(typ,amount):
        return dict(type=typ,owner='primary',annual_amount=amount,start_age=18,end_age=None,inflation_indexed=False,taxable_fraction=1,after_tax_basis=0,source_state='TX',foreign_source_country=None,sponsor_type=None,material_participation=None,personal_use_days=None,qualified=typ=='qualified_dividends',state_exempt=False,withholding=0)
    result=[]
    c=fresh(1,'Single wages and unrealized ETF appreciation');result.append(c)
    c=fresh(2,'Married joint: two wages, interest and qualified dividends')
    h=c['persona']['household'];h['filing_status']='married_joint';h['spouse']=copy.deepcopy(h['primary']);h['spouse']['date_of_birth']='1988-02-10';h['spouse']['earned_income']['annual_gross']=80000;h['primary']['earned_income']['annual_gross']=140000
    c['persona']['retirement']['other_income']=[stream('interest',2000),stream('qualified_dividends',40000)];result.append(c)
    c=fresh(3,'Head of household: low income and dependent')
    c['persona']['household'].update(filing_status='head_of_household',dependents=[child()]);c['persona']['household']['primary']['earned_income']['annual_gross']=25000;result.append(c)
    c=fresh(4,'Married separate: spouse itemizes')
    c['persona']['household'].update(filing_status='married_separate',mfs_facts={'lived_apart_all_year':True,'spouse_itemizes':True});c['mode']='mfs';result.append(c)
    c=fresh(5,'Qualifying surviving spouse: dependent and wages')
    c['persona']['household'].update(filing_status='qualifying_surviving_spouse',spouse_death_year=2025,dependents=[child()]);c['persona']['household']['primary']['earned_income']['annual_gross']=180000;result.append(c)
    c=fresh(6,'Unknown income stored as zero must remain unknown')
    c['persona']['household']['primary']['earned_income']['annual_gross']=0;c['persona']['unknown_fields']=['/household/primary/earned_income/annual_gross'];c['mode']='unknown';result.append(c)
    c=fresh(7,'Capital loss carryovers and unrealized loss holding')
    c['persona']['tax_inputs'].update(capital_loss_carryover_short_term=6000,capital_loss_carryover_long_term=4000);c['ci']['accounts'][0]['holdings'][0]['lots'][0]['basis_total']=475000;c['mode']='loss';result.append(c)
    c=fresh(8,'Self-employed gross income is not taxable net profit')
    a=c['persona']['household']['primary'];a.update(employment_status='self_employed',business_entity_type='sole_proprietor',qbi_eligible=True);a['earned_income']['self_employed']=True;c['mode']='business';result.append(c)
    c=fresh(9,'Part-year New York resident with New Jersey source income')
    c['persona']['household'].update(state='NY',full_year_state_resident=False,other_state_income_states=['NJ']);c['mode']='multistate';result.append(c)
    c=fresh(10,'ACA marketplace and itemized expenses')
    c['persona']['household']['primary']['health']['coverage_before_medicare']='aca_marketplace'
    c['persona']['tax_inputs'].update(deduction_method='itemized',itemized_amount=30000,itemized_components={'mortgage_interest':15000,'state_local_taxes_paid':10000,'charitable_gifts':5000,'medical_expenses':0,'investment_interest':0,'other':0},magi_current_year_estimate=133000);c['mode']='aca_itemized';result.append(c)
    c=fresh(11,'Medicare prior MAGI with IRA, Roth and annuity holdings')
    a=c['persona']['household']['primary'];a.update(date_of_birth='1955-03-15',employment_status='retired');a['earned_income']['annual_gross']=0;a['health'].update(enrolled_in_medicare=True,coverage_before_medicare='not_applicable')
    c['persona']['tax_inputs'].update(magi_two_years_ago=109000,magi_current_year_estimate=999999)
    c['ci']['accounts']=[make_account('traditional_ira','IRA01',150000),make_account('roth_ira','ROTH01',150000),make_account('annuity_nonqualified','ANN01',150000)]
    reconcile(c['persona'],c['ci']);c['mode']='medicare';result.append(c)
    return result

class Reference:
    """Direct CSV arithmetic, deliberately independent of engine tax helpers."""
    statuses={'single':'single','married_joint':'mfj','married_separate':'mfs','head_of_household':'hoh','qualifying_surviving_spouse':'qss'}
    def __init__(self):
        with (source_root()/'TAX_DATA_STANDARD/tables/federal_facts.csv').open(encoding='utf-8-sig') as f:self.rows=list(csv.DictReader(f))
    def number(self,param,status,year=None):
        rows=[r for r in self.rows if r['param']==param and r['filing_status']==status and r['value_std'] and not r['unit_flag'] and (year is None or r['tax_year']==year)]
        if year is None:
            y=max(int(r['tax_year']) for r in rows if r['tax_year'].isdigit() and int(r['tax_year'])<=2026);rows=[r for r in rows if r['tax_year']==str(y)]
        values={D(r['value_std']) for r in rows};assert len(values)==1,(param,values)
        return values.pop(),[r['fact_id'] for r in rows]
    def ordinary(self,income,status):
        rows=[r for r in self.rows if r['param'].startswith('ordinary_brackets.') and r['filing_status']==status and r['tax_year']=='2026']
        pairs={}
        for r in rows:pairs.setdefault(int(r['condition'].replace('row ','')),{})[r['param']]=D(r['value_std'])
        tax=D(0);low=D(0)
        for i,g in sorted(pairs.items()):
            up=g.get('ordinary_brackets.up_to_taxable_income',income)
            tax+=max(D(0),min(income,up)-low)*g['ordinary_brackets.rate'];low=up
        return tax,[r['fact_id'] for r in rows]
    def expected(self,c):
        p=c['persona'];fs=self.statuses[p['household']['filing_status']]
        out={'validation':'needs_input' if c['mode']=='unknown' else 'complete','annual_income_tax_total':None,'scope':'Supported numeric diagnostic or explicitly expected coverage refusal.'}
        if c['mode'] in ('unknown','loss','business','mfs','medicare'):return out
        gross=sum(D(str(x['earned_income']['annual_gross'])) for k in ('primary','spouse') if (x:=p['household'].get(k)))
        pref=D(0)
        for s in p['retirement']['other_income']:
            gross+=D(s['annual_amount'])
            if s['type']=='qualified_dividends':pref+=D(s['annual_amount'])
        if p['tax_inputs']['deduction_method']=='itemized':
            std=D(p['tax_inputs']['itemized_amount']);ids=[]
            out['deduction_source']='Persona/PARAMETERS.md: use existing itemized total'
        else:
            std,ids=self.number('standard_deduction',fs,'2026')
        taxable=max(D(0),gross-std);pref=min(pref,taxable);ordinary=taxable-pref
        normal,nids=self.ordinary(ordinary,fs);ids+=nids
        if pref:
            lo,fids=self.number('ltcg_zero_rate_max_taxable_income',fs,'2026');ids+=fids
            hi,fids=self.number('ltcg_fifteen_rate_max_taxable_income',fs,'2026');ids+=fids
            bounds=[(D(0),lo),(lo,hi),(hi,ordinary+pref)]
            for (lower,upper),param in zip(bounds,['qdcg_worksheet_line9_rate','qdcg_worksheet_line18_rate','qdcg_worksheet_line21_rate']):
                rate,fids=self.number(param,'not_applicable');ids+=fids
                normal+=max(D(0),min(ordinary+pref,upper)-max(ordinary,lower))*rate
            allordinary,_=self.ordinary(taxable,fs);normal=min(normal,allordinary)
        out.update(gross=gross,deduction=std,taxable=taxable,regular_tax=normal,policy_fact_ids=ids)
        return out

def evaluate(c,engine,reference,save=True):
    from new_ci_fixture import reconcile
    p,ci=c['persona'],c['ci'];exp=reference.expected(c)
    folder=ROOT/'examples/scenario_matrix'/c['id']
    if save:
        for name,value in [('persona.json',p),('ci.json',ci),('expected.json',exp)]:write(folder/name,input_numbers(value) if name in ('persona.json','ci.json') else value)
    # Match the documented Decimal-based Python API and exact-money CLI parser.
    exact=lambda value:json.loads(json.dumps(input_numbers(value)),parse_float=D)
    r=engine.calculate(exact(p),exact(ci),'matrix_'+c['id'])
    fed=r['components']['federal']['values'];income=r['components']['income']['values']
    codes={i['code'] for i in r['unsupported_rules']+r['missing_inputs']}
    checks={'validation_matches_expected':r['components']['validation']['status']==exp['validation'] and r['components']['validation']['values']['structural_valid'],
            'unresolved_annual_total_not_zero':r['annual_income_tax_total'] is None}
    checks['annual_fields_not_confused_with_diagnostics']=all(fed.get(k) is None for k in ('federal_total','agi','taxable_income','regular_income_tax')) and income.get('agi') is None and income.get('gross_income') is None
    def match(key,value):return value is not None and D(value)==D(key)
    if 'regular_tax' in exp:
        deduction_key='caller_itemized_deduction_on_represented_income' if p['tax_inputs']['deduction_method']=='itemized' else 'standard_deduction_on_represented_income'
        checks.update(gross=match(exp['gross'],income.get('represented_income_gross')),deduction=match(exp['deduction'],fed.get(deduction_key)),taxable=match(exp['taxable'],fed.get('taxable_represented_income')),regular_tax=match(exp['regular_tax'],fed.get('regular_rate_schedule_tax_on_represented_income')))
    mode=c['mode']
    if c['id']=='02':
        checks['fallback_year_label_preserved']=any(a.get('code')=='earlier_policy' and str(a.get('source_year'))=='2025' for a in r['components']['federal']['assumptions'])
    if mode=='mfs':checks['spouse_itemizes_blocks_standard']='mfs_spouse_itemizes' in codes and fed.get('regular_rate_schedule_tax_on_represented_income') is None
    if mode=='unknown':
        checks['marked_zero_not_taxed_as_zero']=income.get('represented_income_gross') is None and r['finality_status']=='needs_input'
        checks['ledger_amount_unknown']=income['ledger'][0]['amount'] is None
    if mode=='loss':
        checks['carryovers_preserved']=match(6000,r['carryovers']['supplied']['capital_loss_carryover_short_term']) and match(4000,r['carryovers']['supplied']['capital_loss_carryover_long_term'])
        checks['no_fabricated_realizations']=r['components']['realizations']['values']['realized_short_term_gain'] is None
        cap,ids=reference.number('capital_loss_deduction_limit','single')
        helper=net_capital(D(-6000),D(-4000),cap)
        checks['internal_loss_limit']=helper['capital_loss_deduction']==min(D(10000),cap) and helper['next_year_short_term_carryover'] is None
        exp['internal_netting_expected']={'net_loss':-10000,'deduction_limit':cap,'deduction':min(D(10000),cap),'fact_ids':ids}
    if mode=='business':checks['gross_not_net']='self_employment_gross_not_profit' in codes and income.get('represented_income_gross') is None and fed.get('payroll_self_employment_tax') is None
    if mode in ('business','loss'):
        checks['rule_gap_not_missing_client_fact']=r['finality_status']=='unsupported' and not r['missing_inputs']
    if p['household']['state']=='TX':
        checks['texas_tax_zero']=match(0,r['components']['state']['values'].get('annual_income_tax')) and match(0,r['components']['local']['values'].get('annual_income_tax'))
    if mode=='multistate':checks['allocation_gaps']='part_year_allocation_unrepresented' in codes and 'source_allocation_unrepresented' in codes and r['components']['state']['values']['annual_income_tax'] is None
    if mode=='aca_itemized':
        checks['aca_inputs_not_invented']='aca_reconciliation_contract_gap' in codes and r['components']['health']['values']['aca']['annual_credit'] is None
        checks['caller_deductible_total_used_once']=match(30000,fed.get('caller_itemized_deduction_on_represented_income')) and any(a.get('code')=='caller_itemized_deduction_total' for a in r['assumptions'])
        pp=copy.deepcopy(p);pp['tax_inputs']['itemized_amount']=None
        pr=engine.calculate(pp,ci,'probe_raw_itemized_components')
        checks['raw_components_not_automatically_deductible']=pr['components']['federal']['values'].get('regular_rate_schedule_tax_on_represented_income') is None and any(i['code']=='itemized_eligibility_missing' for i in pr['unsupported_rules'])
        if save:write(folder/'probes/raw_itemized_components.json',{'persona':pp,'ci':ci,'result':pr})
    if mode=='medicare':
        med=r['components']['health']['values']['medicare'];full=med['monthly_conditional_tables']['full']['values']
        checks['prior_magi_not_current']=match(109000,med['magi_input']['amount'])
        expected_rows=[x for x in reference.rows if x['tax_year']=='2026' and x['filing_status']=='single' and x['condition']=='Part B full coverage; MAGI band row 1' and x['param']=='irmaa_partb_income_related_adjustment']
        assert len(expected_rows)==1
        expected_b=D(expected_rows[0]['value_std'])
        exp['monthly_partb_adjustment']={'amount':expected_b,'fact_id':expected_rows[0]['fact_id'],'condition':'single, prior MAGI 109000, full Part B conditional lookup'}
        checks['monthly_tier_matches']=match(expected_b,full['irmaa_partb_income_related_adjustment'])
        checks['annual_health_not_monthly_times_12']=med['annual_irmaa'] is None
        checks['multi_account_events_refused']=r['components']['realizations']['values']['taxable_events'] is None and len(r['components']['realizations']['values']['snapshot_holdings'])==3
        drows=[x for x in reference.rows if x['tax_year']=='2026' and x['filing_status']=='single' and x['condition']=='Part D income-related monthly adjustment; MAGI band row 1' and x['param']=='irmaa_partd_income_related_adjustment']
        assert len(drows)==1
        checks['partd_monthly_tier_matches']=match(D(drows[0]['value_std']),full['irmaa_partd_income_related_adjustment'])
        pp=copy.deepcopy(p);pp['tax_inputs']['magi_two_years_ago']=None;pp['unknown_fields']=['/tax_inputs/magi_two_years_ago']
        pr=engine.calculate(pp,ci,'probe_missing_prior_magi')
        checks['missing_prior_magi_not_replaced']=pr['components']['health']['values']['medicare']['monthly_conditional_tables'] is None and any(i['code']=='irmaa_prior_magi_missing' for i in pr['missing_inputs'])
        if save:write(folder/'probes/missing_prior_magi.json',{'persona':pp,'ci':ci,'result':pr})
    if c['id']=='01':
        checks['unrealized_gain_not_taxed']=match(133000,income.get('represented_income_gross'))
        probes=[]
        for kind in ('negative_basis','duplicate_holding','date_mismatch','transaction_extension','dividend_overlap'):
            pp,cc=copy.deepcopy(p),copy.deepcopy(ci)
            if kind=='negative_basis':cc['accounts'][0]['holdings'][0]['lots'][0]['basis_total']=-1
            if kind=='duplicate_holding':cc['accounts'][0]['holdings']=[copy.deepcopy(cc['accounts'][0]['holdings'][0]) for _ in range(2)];cc['accounts'][0]['value']*=2;reconcile(pp,cc)
            if kind=='date_mismatch':cc['valuation_date']='2026-11-06'
            if kind=='transaction_extension':cc['transactions']=[]
            if kind=='dividend_overlap':
                ss=copy.deepcopy(cases()[1]['persona']['retirement']['other_income'][1]);ss['type']='ordinary_dividends';pp['retirement']['other_income']=[ss,copy.deepcopy(cases()[1]['persona']['retirement']['other_income'][1])]
            pr=engine.calculate(pp,cc,'probe_'+kind)
            passed=(not pr['components']['validation']['values']['structural_valid']) if kind!='dividend_overlap' else pr['components']['income']['values']['represented_income_gross'] is None
            probes.append({'probe':kind,'passed':passed,'status':pr['finality_status']})
            if save:write(folder/'probes'/f'{kind}.json',{'persona':pp,'ci':cc,'result':pr})
        checks['negative_contract_and_overlap_probes']=all(x['passed'] for x in probes)
    summary={'case':c['id'],'title':c['title'],'passed':all(checks.values()),'checks':checks,'expected':exp,'actual_regular_tax':fed.get('regular_rate_schedule_tax_on_represented_income'),'validation':r['components']['validation']['status'],'finality':r['finality_status'],'scope':'Expected calculations/refusals only; annual tax coverage remains incomplete.'}
    if save:
        write(folder/'expected.json',exp);write(folder/'result.json',r);write(folder/'verification.json',summary)
    return summary

def run_all():
    engine=AnnualTaxEngine();ref=Reference();reports=[evaluate(c,engine,ref) for c in cases()]
    summary={'cases_run':len(reports),'passed':sum(x['passed'] for x in reports),'failed':sum(not x['passed'] for x in reports),'cases':reports,'not_covered_as_completed_annual_calculations':['actual tax-lot sales and holding periods','wash-sale basis and replacement allocations','IRA pro-rata and taxable retirement events','Roth ordering and conversions','annuity surrender/exchange taxation','full AMT, NIIT, QBI, payroll and credits','positive-tax state/local returns','ACA reconciliation and annual Medicare premiums'],'interpretation':'A successful coverage refusal is a test pass, not implementation of that tax feature.'}
    write(ROOT/'outputs/scenario_matrix_summary.json',summary)
    lines=['# Eleven-scenario verification','',f"Passed {summary['passed']} of 11 scenarios; failed {summary['failed']}.",'','PASS means the supported arithmetic matched its independent expectation, or the engine correctly refused an unsupported/missing calculation. It does not mean a complete annual return.','','| Case | Scenario | Check | Regular tax diagnostic | Finality |','|---|---|---|---|---|']
    for x in reports:lines.append(f"| {x['case']} | {x['title']} | {'PASS' if x['passed'] else 'FAIL'} | {x['actual_regular_tax'] or 'Unavailable'} | {x['finality']} |")
    lines+=['','Each examples/scenario_matrix/NN folder contains persona.json, ci.json, expected.json, result.json and verification.json. Case 01 also contains negative-contract/duplicate-income probes. Expectations use raw supplied CSV records, not the engine bracket/stacking functions. Internal loss-helper expectations are separately labelled.','','Remaining unimplemented annual coverage:']+['- '+x for x in summary['not_covered_as_completed_annual_calculations']]
    (ROOT/'outputs/scenario_matrix_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(serialize({'cases_run':11,'passed':summary['passed'],'failed':summary['failed'],'cases':[{'case':x['case'],'passed':x['passed'],'checks_failed':[k for k,v in x['checks'].items() if not v],'tax':x['actual_regular_tax']} for x in reports]}),indent=2))
    return summary

if __name__=='__main__':raise SystemExit(0 if run_all()['failed']==0 else 1)
