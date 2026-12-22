"""Offline coverage diagnostics. Presence of a fact is never executable coverage."""
from __future__ import annotations
from collections import Counter, defaultdict
from typing import Any
from .policy import Policy

def summarize(result: dict[str, Any]) -> dict[str, Any]:
    """Compact output only. Preserve all unresolved amounts; never fill with zero."""
    components=result.get('components',{})
    def values(stage):
        return components.get(stage,{}).get('values',{})
    def unique(items):
        seen=set();out=[]
        for item in items:
            key=(item.get('code'),item.get('path'),item.get('status'),item.get('message'))
            if key not in seen:
                seen.add(key);out.append(item)
        return out
    def without_trace(value):
        if isinstance(value,dict):
            return {k:without_trace(v) for k,v in value.items() if k!='trace'}
        if isinstance(value,list):return [without_trace(v) for v in value]
        return value
    federal=values('federal')
    return {'engine_version':result.get('engine_version'), 'scenario_id':result.get('scenario_id'),
            'finality_status':result.get('finality_status'),
            'policy':{k:result.get('policy_snapshot',{}).get(k) for k in ('snapshot_id','target_year','selected_ci_contract','policy_fallback_facts')},
            'component_statuses':{k:c.get('status') for k,c in components.items()},
            'annual':{'income_tax_total':result.get('annual_income_tax_total'),
                      'gross_income':values('income').get('gross_income'),
                      'agi':values('income').get('agi'),
                      'taxable_income':federal.get('taxable_income'),
                      'federal_income_tax':federal.get('federal_total'),
                      'state_income_tax':values('state').get('annual_income_tax'),
                      'local_income_tax':values('local').get('annual_income_tax')},
            'diagnostics_only':{k:federal.get(k) for k in (
                'standard_deduction_on_represented_income','caller_itemized_deduction_on_represented_income','taxable_represented_income',
                'regular_rate_schedule_tax_on_represented_income','ordinary_schedule_right_derivative')},
            'portfolio_diagnostics':{k:values('realizations').get(k) for k in (
                'input_path','embedded_gain_short_term','embedded_gain_long_term',
                'embedded_gain_status','reported_taxable_events')},
            'expense_ratio_diagnostic':result.get('expense_ratio_diagnostic'),
            'portfolio_costs':result.get('portfolio_costs'),
            'health':without_trace(result.get('health_amounts')),
            'carryovers':result.get('carryovers'),
            'missing_inputs':unique(result.get('missing_inputs',[])),
            'unsupported':unique(result.get('unsupported_rules',[])),
            'assumptions':result.get('assumptions',[]),
            'scope_note':'Diagnostics are not complete annual liabilities. Use the full result for policy evidence and calculation trace.'}

def audit_policy(policy: Policy) -> dict[str, Any]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in policy.rows:
        key = tuple(row[k] for k in ('jurisdiction','topic_id','param','filing_status','condition','tax_year'))
        groups[key].append(row)
    conflicting = []
    duplicate_groups = 0
    for key, rows in groups.items():
        if len(rows) < 2:
            continue
        duplicate_groups += 1
        values = {(r['unit_std'], r['value_std'] or r['value_raw']) for r in rows}
        if len(values) > 1:
            conflicting.append({'key': list(key), 'fact_ids': [r['fact_id'] for r in rows],
                                'values': sorted([list(v) for v in values])})
    return {
        'policy_snapshot': policy.snapshot(),
        'facts': len(policy.rows),
        'by_source': dict(sorted(Counter(r['source'] for r in policy.rows).items())),
        'by_year': dict(sorted(Counter(r['tax_year'] for r in policy.rows).items())),
        'fallback_rows': sum(r['is_fallback']=='1' for r in policy.rows),
        'unit_anomalies': [r['fact_id'] for r in policy.rows if r['unit_flag']],
        'loop_missing_evidence': [r['fact_id'] for r in policy.rows if r['source']=='loop' and not policy.evidence(r)],
        'exact_key_duplicate_groups': duplicate_groups,
        'exact_key_conflicts': conflicting,
        'conflict_interpretation': 'Candidate ambiguities, not confirmed conflicting tax law. Some source tables repeat a parameter/condition across rows whose coordinates survive only in evidence or original strings. Executable selectors must establish those coordinates or reject the ambiguity.',
        'alias_limit': 'Parameter names differ across sources/years. Exact-key diagnostics do not resolve aliases or prove consistency. Executable modules use documented explicit parameter mappings.',
        'coverage_scope': 'Inventory only; see docs/COVERAGE.md and component documentation for implemented cases.',
    }
