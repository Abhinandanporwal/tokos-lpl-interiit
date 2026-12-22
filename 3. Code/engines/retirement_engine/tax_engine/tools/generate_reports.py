"""Regenerate offline coverage reports; does not modify supplied material."""
from pathlib import Path
import hashlib
import json
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from annual_tax.engine import AnnualTaxEngine, source_root
from annual_tax.core import serialize
from annual_tax.jurisdictions import NO_INCOME_TAX, state_schedule, STATUS
from annual_tax.reporting import audit_policy

root = Path(__file__).resolve().parents[1]
output = root/'outputs'
output.mkdir(exist_ok=True)
engine = AnnualTaxEngine()
policy = engine.policy
def write(name, obj):
    (output/name).write_text(json.dumps(serialize(obj), indent=2)+'\n', encoding='utf-8')

write('policy_audit.json', audit_policy(policy))
inventory = []
for path in sorted([*root.glob('annual_tax/*.py'), *root.glob('docs/*.md'), *root.glob('tests/*.py')]):
    text = path.read_text(encoding='utf-8')
    for fid in sorted(set(re.findall(r'\bL-B\d{4}-V\d{5}\b',text))):
        rows = policy.find(fact_id=fid)
        inventory.append({'implementation_or_test':path.relative_to(root).as_posix(),
                          'reference':policy.reference(rows[0]) if rows else None,
                          'fact_id':fid})
write('cited_rule_records.json', {'scope':'Static exact loop fact IDs cited in source, docs or tests. Runtime traces also include dynamically selected parameter aliases, tax-team records and complete schedules.', 'records':inventory})
states = sorted({r['jurisdiction'] for r in policy.rows if len(r['jurisdiction'])==2 and r['jurisdiction']!='FED'})
jurisdictions = []
for state in states:
    schedules = {}
    for filing in STATUS.values():
        try:
            bands,rows = state_schedule(policy,state,filing)
            schedules[filing] = {'internal_schedule_only':True, 'band_count':len(bands),
                                 'source_years':sorted({r['tax_year'] for r in rows}),
                                 'fact_ids':[r['fact_id'] for r in rows],
                                 'verification_labels':sorted({r['verification'] for r in rows})}
        except ValueError as error:
            schedules[filing] = {'internal_schedule_only':False,'gap':str(error)}
    jurisdictions.append({'state':state,
        'annual_residence_income_tax':'explicit_no_tax_finding_conditional_on_validated_full_year_residence' if state in NO_INCOME_TAX else 'unsupported_positive_or_special_tax',
        'negative_finding_fact_ids':list(NO_INCOME_TAX.get(state,())),
        'annual_local_income_tax':'explicit_no_tax_finding_conditional_on_full_year_and_no_other_source' if state=='TX' else 'unsupported',
        'source_residency_allocations':'unsupported',
        'ordinary_schedule_building_blocks':schedules})
write('jurisdiction_coverage.json',{'annual_all_state_coverage':False,'jurisdictions':jurisdictions})

manifest_path = output/'source_material_manifest_current.json'
if not manifest_path.exists():
    raise FileNotFoundError('Current source integrity baseline is required; no old baseline is substituted.')
if manifest_path.exists():
    original = json.loads(manifest_path.read_text(encoding='utf-8'))
    # Compiled caches belong to whichever interpreter last imported the file,
    # not to the supplied material; tools/rebaseline_source_manifest.py leaves
    # them out of the baseline, so they must be left out of the comparison too.
    current = {p.relative_to(source_root()).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
               for folder in ('CI_PI','Persona','TAX_DATA_STANDARD')
               for p in sorted((source_root()/folder).rglob('*'))
               if p.is_file() and '__pycache__' not in p.parts}
    write('source_integrity.json',{'unchanged':original==current,'files_checked':len(current),
        'baseline':manifest_path.name,
        'changed_or_missing':[name for name,digest in original.items() if current.get(name)!=digest],
        'new_source_files':sorted(set(current)-set(original)),
        'note':'Current baseline records the canonical latest source layout; no historical manifest is used for this check. All files hashed for integrity only; archived code was not used as implementation.'})
print('Generated policy, rule, jurisdiction and source-integrity reports.')
