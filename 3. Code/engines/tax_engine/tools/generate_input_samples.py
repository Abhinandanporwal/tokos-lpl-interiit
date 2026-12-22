"""Source-only completion templates; never fabricate full client/holding records."""
from __future__ import annotations
import copy
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from annual_tax.engine import AnnualTaxEngine, source_root

SOURCE = source_root()
PERSONA_CONTRACT = 'Persona/PERSONA_SCHEMA.md'
# The nested CI 0.1.0 contract the engine actually accepts. The flat
# `CI_PI/current_investment_schema.md` is the earlier one and is refused.
CI_CONTRACT = 'CI_PI/ci/schema/CI_SCHEMA.md'
PERSONA_DOC = 'Persona/PERSONAS.md'

def save(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

def resolved(node: dict, root: dict) -> dict:
    if '$ref' in node:
        target = root
        for key in node['$ref'].removeprefix('#/').split('/'):
            target = target[key]
        return {**target, **{k:v for k,v in node.items() if k!='$ref'}}
    return node

def object_variant(node: dict, root: dict) -> dict:
    node = resolved(node, root)
    for option in node.get('oneOf', node.get('anyOf', [])):
        candidate = resolved(option, root)
        if candidate.get('type')=='object':
            return {**candidate, 'description': node.get('description',candidate.get('description',''))}
    return node

def skeleton(node: dict, root: dict):
    node = object_variant(node, root)
    if 'const' in node:
        return node['const']
    if node.get('type')=='object':
        return {key:skeleton(value,root) for key,value in node.get('properties',{}).items()}
    # A null placeholder is deliberately invalid for nonnullable fields.
    # Empty arrays, zeros and enum defaults would assert unsupported facts.
    return None

def catalog(node: dict, root: dict, path: str='', required: bool=True) -> list[dict]:
    node = object_variant(node, root)
    rows = [{'path': path or '/', 'required_in_parent':required,
             'type':node.get('type'), 'enum':node.get('enum'), 'const':node.get('const'),
             'format':node.get('format'), 'description':node.get('description','')}]
    if node.get('type')=='object':
        for key,child in node.get('properties',{}).items():
            rows.extend(catalog(child,root,path+'/'+key,key in node.get('required',[])))
    if node.get('type')=='array' and isinstance(node.get('items'),dict):
        rows.extend(catalog(node['items'],root,path+'/*',True))
    return rows

def null_paths(value, path='') -> list[str]:
    if value is None:
        return [path]
    if isinstance(value,dict):
        return [p for key,child in value.items() if key not in ('derived','unknown_fields','provenance')
                for p in null_paths(child,path+'/'+key)]
    if isinstance(value,list):
        return [p for i,child in enumerate(value) for p in null_paths(child,path+'/'+str(i))]
    return []

def table(text: str, section: str, end: str) -> dict[str,list[str]]:
    segment=text.split(section,1)[1].split(end,1)[0]
    rows={}
    for line in segment.splitlines():
        if re.match(r'^\| P\d{2} \|',line):
            cells=[cell.strip() for cell in line.strip().strip('|').split('|')]
            rows[cells[0]]=cells
    return rows

def main() -> None:
    def extract(relative):
        text=(SOURCE/relative).read_text(encoding='utf-8-sig')
        return json.loads(re.search(r'```json\s*(.*?)```',text,re.S)[1])
    ps=extract(PERSONA_CONTRACT)
    ci=extract(CI_CONTRACT)
    formats=ROOT/'examples/input_formats'
    save(formats/'persona.schema.json',ps)
    save(formats/'ci.schema.json',ci)
    save(formats/'persona.blank.template.json',skeleton(ps,ps))
    save(formats/'ci.blank.template.json',skeleton(ci,ci))
    account=ci['properties']['accounts']['items']
    save(formats/'account.blank.template.json',skeleton(account,ci))
    save(formats/'holding.blank.template.json',skeleton(account['properties']['holdings']['items'],ci))
    save(formats/'field_catalog.json',{'persona':catalog(ps,ps),'ci':catalog(ci,ci),
        'note':'Extracted types and descriptions; cross-field conditions remain in original schemas and Markdown.'})
    text=(SOURCE/PERSONA_DOC).read_text(encoding='utf-8-sig')
    who=table(text,'### Table 1. Who they are','### Table 2. Money')
    cash=table(text,'### Table 2. Money','### Table 3.')
    engine=AnnualTaxEngine()
    summary=[]
    titles={'P01':'Working couple in Illinois','P04':'Retired single person in Oregon',
            'P23':'Working single parent in Texas','P48':'Working single person in Florida'}
    filing={'married joint':'married_joint','single':'single','head of household':'head_of_household'}
    for identifier,title in titles.items():
        one,two=who[identifier],cash[identifier]
        folder=ROOT/'examples/samples'/identifier
        persona=skeleton(ps,ps)
        known=[]
        def put(path: str,value,source: str,locator: str):
            current=persona
            keys=path.strip('/').split('/')
            for key in keys[:-1]:
                current=current[int(key)] if isinstance(current,list) else current[key]
            current[keys[-1]]=value
            known.append({'path':path,'value':value,'source':source,'locator':locator,
                          'note':'Copied from supplied schema/document; underlying complete record was not supplied.'})
        put('/schema_version','0.9.0',PERSONA_CONTRACT,'Schema version constant')
        put('/persona_id',identifier,PERSONA_DOC,'Table 1, '+identifier)
        put('/valuation_date','2026-11-07',PERSONA_DOC,'Section 2 universal persona conventions')
        put('/tax_year',2026,PERSONA_DOC,'Section 2 universal persona conventions')
        put('/household/filing_status',filing[one[4]],PERSONA_DOC,'Table 1, '+identifier)
        put('/household/state',one[5].split()[0],PERSONA_DOC,'Table 1, '+identifier)
        put('/household/full_year_state_resident',True,PERSONA_DOC,'Section 2 universal persona conventions')
        put('/household/mfs_facts',None,PERSONA_CONTRACT,'Section 4: null except married_separate')
        employment=one[3].split(' / ')
        retirement_ages=two[3].split(' / ')
        if one[4]=='married joint':
            persona['household']['spouse']=skeleton(ps['$defs']['person'],ps)
            owners=['primary','spouse']
        else:
            put('/household/spouse',None,PERSONA_CONTRACT,'Section 4: no spouse for single/HOH')
            owners=['primary']
        for i,owner in enumerate(owners):
            put('/household/'+owner+'/employment_status',employment[i],PERSONA_DOC,'Table 1, '+identifier)
            put('/household/'+owner+'/tax_residency_status','us_citizen',PERSONA_DOC,'Section 2 universal persona conventions')
            put('/household/'+owner+'/retirement_age',int(retirement_ages[i]),PERSONA_DOC,'Table 2, '+identifier)
        if one[6]=='none':
            put('/household/dependents',[],PERSONA_DOC,'Table 1, '+identifier)
        else:
            ages=[int(v.strip()) for v in one[6].split(',')]
            dep_schema=ps['properties']['household']['properties']['dependents']['items']
            persona['household']['dependents']=[skeleton(dep_schema,ps) for _ in ages]
            for i,age in enumerate(ages):
                put(f'/household/dependents/{i}/age',age,PERSONA_DOC,'Table 1, '+identifier)
        put('/retirement/withdrawal_rate',0.04,PERSONA_DOC,'Section 2 universal persona conventions')
        put('/retirement/withdrawal_start_age',int(retirement_ages[0]),PERSONA_DOC,'Section 2: same as primary retirement age')
        put('/retirement/checkpoint_ages',[],PERSONA_DOC,'Section 2: no reporting ages set')
        put('/retirement/income_need/basis','pre_tax',PERSONA_DOC,'Table 2 column header')
        if two[6]=='none':
            put('/retirement/other_income',[],PERSONA_DOC,'Table 2, '+identifier)
        put('/tax_inputs/deduction_method',two[9],PERSONA_DOC,'Table 2, '+identifier)
        if two[9]=='standard':
            put('/tax_inputs/itemized_amount',None,PERSONA_CONTRACT,'tax_inputs: null when standard')
            put('/tax_inputs/itemized_components',None,PERSONA_CONTRACT,'No itemized deduction requested in this template')
        known_nulls={row['path'] for row in known if row['value'] is None}
        persona['unknown_fields']=[p for p in null_paths(persona) if p not in known_nulls]
        persona['provenance']=[{'field':row['path'],'source_type':'derived','confidence':'high',
            'source':row['source']+'; '+row['locator'],
            'note':'Template transcription only. Accuracy refers to copying the supplied text, not verification of an underlying client record.'}
            for row in known]
        portfolio=skeleton(ci,ci)
        portfolio['persona_id']=identifier
        save(folder/'persona.json',persona)
        save(folder/'ci.json',portfolio)
        result=engine.calculate(persona,portfolio,identifier+'_completion_template')
        save(folder/'result.json',result)
        save(folder/'completion_checklist.json',{
            'kind':'incomplete_source_derived_template_not_a_supplied_record',
            'description':title,'copied_facts':known,
            'persona_placeholder_paths':persona['unknown_fields'],
            'ci_placeholder_paths':null_paths(portfolio),
            'source_summary_ages':one[2],
            'source_money_row_in_thousands_of_USD':two,
            'money_note':'Rounded summary amounts are retained here as source text only. They were not promoted to exact input dollar amounts.',
            'instructions':'Fill placeholders with actual supplied-contract facts. Do not use zero for unknown. Remove unknown_fields pointers once facts are known. Some placeholders are deliberately invalid under nonnullable contract fields.',
            'validation':{'status':result['finality_status'],
                          'missing_input_count':len(result['missing_inputs'])}})
        (folder/'README.md').write_text(f'# {identifier}: {title}\n\nSource-derived completion template, not the missing original persona record. '
            'The accompanying CI file is an unfilled portfolio format, not a supplied investment portfolio. '
            'Null placeholders must be completed before contract validation can succeed. '
            'Consult completion_checklist.json for provenance and missing fields. Current result.json correctly returns needs_input.\n',encoding='utf-8')
        assert result['finality_status']=='needs_input'
        assert result['annual_income_tax_total'] is None
        summary.append({'sample':identifier,'description':title,'folder':f'examples/samples/{identifier}',
                        'status':result['finality_status'],'missing_inputs':len(result['missing_inputs'])})
    save(ROOT/'examples/samples/index.json',{'samples':summary,'fabricated_complete_records':False})
    guide='''# Inputs and four source-derived samples

`annual_tax` is this project's Python package directory. `python -m annual_tax` runs annual_tax/__main__.py; it is not a third input file. `persona.json` and `ci.json` are arbitrary filenames for two separate supplied-contract JSON objects. Policy data is loaded automatically from TAX_DATA_STANDARD.

| Input | Meaning | Contract |
|---|---|---|
| persona.json | One household: people, filing status/residency, earned and other income, deduction/carryover facts, health, wealth and required profile metadata | Persona 0.9.0, extracted without alteration to examples/input_formats/persona.schema.json |
| ci.json | Current Investment snapshot linked by persona_id: accounts, each with its holdings and their lots | Nested CI 0.1.0, extracted without alteration to examples/input_formats/ci.schema.json |
| scenario-id | Optional CLI output label | No tax effect |

Persona top-level blocks: schema_version, persona_id, label, origin, generation, seed, valuation_date, tax_year, household, retirement, wealth, risk, liquidity, tax_inputs, flags, derived, provenance, profile, estate_and_giving, life_events, transition_preferences, unknown_fields. The current implementation validates the complete supplied contract even though some planning fields do not enter tax calculations. Do not pass only a salary and filing status.

CI is nested: the record carries accounts, each account carries holdings, and each holding carries lots. The root requires schema_version, ci_id, persona_id, persona_schema_version, variant_id, origin, generation, valuation_date, tax_year, dollar_basis, total_value, wealth_reconciliation, value_by_scope, aggregates, accounts, derived, provenance and unknown_fields. An account requires account_id, account_type, tax_bucket, owner, registration, scope, custodian_other_firm, transferable_in_kind, advisory_fee, plan_fee, value, account_facts and holdings; account_facts carries exactly the block its account type calls for (retirement, roth, annuity, bank, hsa, education_or_custodial, inherited_ira or equity_compensation) and null for the rest. A holding requires its product and exposure identification, market_value, units, product_ref, performance_source, costs, exit_terms, income, liquidity, tax_flags and lots.

The 15 November 2026 release added required CI fields **without moving the 0.1.0 version string**: accounts[].plan_fee, holdings[].tax_flags.qof and thirteen annuity income and indexed-terms fields. A record written against the earlier shape still reads as 0.1.0 and then fails on the missing fields; tools/migrate_persona_records.py brings one forward. additionalProperties is false at the root, account and holding levels, so an unexpected key is an error, not an extension. The account and holding format files show all conditional objects; use only applicable ones.

Money inputs are JSON numbers in USD, not thousands, strings or currency-formatted text. Rates are fractions (0.0075 means 0.75%). Dates are YYYY-MM-DD. Persona and CI IDs/dates must link consistently. Holding values must sum to their account value and account values to the CI total, which must reconcile with persona.wealth.investable_wealth through wealth_reconciliation. Unknown is different from zero; use the schema's permitted null/default convention plus unknown_fields. Not-applicable and intentionally unset fields follow their documented conditional meanings.

Four folders in examples/samples contain persona.json, ci.json, result.json, completion_checklist.json and README.md: P01 working Illinois couple; P04 retired Oregon single; P23 Texas single parent; P48 working Florida single. These are completion templates, not schema-valid full client records. The supplied material now carries 54 real persona records at Persona/records/P01.json ... P54.json, but no CI portfolio is paired with any of them, so a sample still has to be completed before it can be run. Exact birth dates, exact financial amounts and holdings are not invented. Rounded $K summary rows are retained only as source text in the checklists. Null placeholders in nonnullable fields intentionally trigger needs_input until completed; unknown_fields here tracks template gaps, not asserted client answers.

To see the complete formats, open examples/input_formats/persona.blank.template.json, ci.blank.template.json, account.blank.template.json, holding.blank.template.json and field_catalog.json. Nulls in these blank files show where values go, not a valid filled record. The extracted .schema.json files specify actual types, enums, required fields and conditions.

Run from the project root:

```powershell
python -m annual_tax --persona examples/samples/P01/persona.json --portfolio examples/samples/P01/ci.json --output outputs/P01_sample.result.json
```

This returns needs_input. After replacing the placeholders with actual facts, run the same command on your completed copies. Full annual tax can still return unsupported where the original schema lacks a transaction, realization or health-enrollment contract. Holdings are not sales, and acquisition dates/basis do not establish that any asset was sold. No proposed-investment, transactions or tax_lots fields may be added silently.

`python tools/generate_input_samples.py` recreates the generated templates and their current validation results. Keep completed client files elsewhere so regeneration cannot overwrite your work.
'''
    (ROOT/'docs/INPUT_FORMATS.md').write_text(guide,encoding='utf-8')
    print(json.dumps(summary,indent=2))

if __name__=='__main__':
    main()
