"""Reproducible benchmark of the events -> annual federal slice. Owner: Person 3.

Usage:  python -B tools/benchmark_tax_engine.py [--workload small|medium|large|all] [--repeats N] [--memory] [--out PATH]

Measures separately: cold engine start (first AnnualTaxEngine in the process), then on a reused engine: run-context and
input checks, event processing (lot ledger), annual federal calculation (including building the facts), and serialization.
Reports median and 95th percentile over the repeats, records the machine and Python, and a correctness checksum of the
output. Every repeat must give the same checksum, or the run fails: a faster wrong answer is not a result.

Workloads are generated deterministically (no random numbers): a few assets with one big opening lot each, then a repeating
pattern of sale, purchase and dividend, so wash-sale windows are exercised. No performance target is set here; read
docs/team3/BENCHMARK.md. Nothing is written unless --out is given, and an existing file is never replaced.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import time
import tracemalloc
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

WORKLOADS = {'small': (3, 30), 'medium': (20, 600), 'large': (60, 3000)}     # (assets, events)


def build_workload(assets: int, count: int) -> tuple[dict, list, dict]:
    lots = [{'lot_id': f'L{a}', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': f'AS{a}', 'units': '100000',
             'basis': '1000000', 'acquisition_date': '2020-01-02', 'how_acquired': 'purchase'} for a in range(assets)]
    events = []
    for i in range(count):
        day = date(2026, 1, 2) + timedelta(days=(i * 360) // max(count, 1))
        asset, kind = f'AS{i % assets}', i % 3
        base = {'event_id': f'E{i}', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': asset, 'effective_date': day.isoformat()}
        if kind == 0:       # sale: alternates small gains and small losses
            events.append({**base, 'event_type': 'sale', 'units': '10', 'gross_proceeds': str(95 + (i % 2) * 10)})
        elif kind == 1:     # purchase: a possible wash-sale replacement
            events.append({**base, 'event_type': 'purchase', 'lot_id': f'N{i}', 'units': '10', 'gross_amount': '100'})
        else:
            events.append({**base, 'event_type': 'distribution', 'tax_bucket': 'taxable',
                           'components': [{'character': 'qualified_dividend', 'amount': '3'}, {'character': 'ordinary_dividend', 'amount': '1'}]})
    household = {
        'event_income_disjoint': True, 'return_scope_id': 'return-bench', 'filing_status': 'single',
        'coverage': {'start_date': '2026-01-01', 'end_date': '2026-12-31', 'owners': ['owner-a'], 'accounts': ['acct-a'],
                     'income_sources': ['earnings', 'capital'], 'complete': True, 'source_id': 'bench-coverage'},
        'wash_status': {'coverage_start': '2025-11-01', 'coverage_end': '2027-02-01', 'source_id': 'bench-wash'},
        'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'bench-prior'},
        'income': {'noncapital_income': '100000', 'adjustments': '0', 'qualified_dividends': '0', 'scope_supported': True,
                   'source_id': 'bench-income'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'bench-deduction'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 'bench-worksheet'},
        'niit': {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'bench-niit'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'bench-credits'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True, 'source_id': 'bench-other'},
    }
    return {'lots': lots}, events, household


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


def stats(values: list[float]) -> dict[str, float]:
    return {'median_ms': round(statistics.median(values), 3), 'p95_ms': round(percentile(values, 0.95), 3),
            'min_ms': round(min(values), 3), 'max_ms': round(max(values), 3)}


def timed(fn):
    start = time.perf_counter_ns()
    out = fn()
    return out, (time.perf_counter_ns() - start) / 1e6


def run_workload(engine, name: str, repeats: int, memory: bool) -> dict:
    from annual_tax.event_adapter import build_annual_facts, check_run_context, context_for_engine
    from annual_tax.transactions import process_events
    assets, count = WORKLOADS[name]
    opening, events, household = build_workload(assets, count)
    ctx = context_for_engine(engine, 2026)
    policy_id = engine.policy.selected_federal_bundle.identity
    stages = {'checks': [], 'event_processing': [], 'federal_calculation': [], 'serialization': [], 'total': []}
    checksums = set()
    peak = None
    for repeat in range(repeats):
        if memory and repeat == 0:
            tracemalloc.start()
        problems, t_check = timed(lambda: check_run_context(ctx, engine))
        assert not problems, problems
        batch_obj, t_events = timed(lambda: process_events(opening, events, ctx, engine.policy))

        def calculate():
            facts, issues, _ = build_annual_facts(batch_obj.to_dict(), household, ctx, policy_id)
            assert facts is not None, [i for i in issues if i['blocking']]
            return engine.calculate_annual_federal_v1(facts)
        annual, t_tax = timed(calculate)
        text, t_ser = timed(lambda: json.dumps({'ledger': batch_obj.to_dict(), 'annual': annual}, sort_keys=True))
        if memory and repeat == 0:
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
        core = {'status': annual['status'], 'tax': annual['bounded_federal_tax'], 'sales': len(batch_obj.realized_sales),
                'income_records': len(batch_obj.characterized_income), 'lots': len(batch_obj.remaining_lots or []),
                'short_net': annual['capital']['short_net'] if annual.get('capital') else None,
                'long_net': annual['capital']['long_net'] if annual.get('capital') else None}
        checksums.add(hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16])
        for key, value in zip(stages, (t_check, t_events, t_tax, t_ser, t_check + t_events + t_tax + t_ser)):
            stages[key].append(value)
    if len(checksums) != 1:
        raise SystemExit(f'{name}: repeats gave different results ({sorted(checksums)}); timing is meaningless')
    return {'workload': name, 'assets': assets, 'events': count, 'repeats': repeats, 'checksum': checksums.pop(),
            'result': {k: core[k] for k in ('status', 'tax', 'sales', 'income_records', 'lots')},
            'stages': {k: stats(v) for k, v in stages.items()}, 'output_bytes': len(text),
            'peak_memory_kib_first_run': None if peak is None else round(peak / 1024)}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--workload', default='small', choices=[*WORKLOADS, 'all'])
    parser.add_argument('--repeats', type=int, default=5)
    parser.add_argument('--memory', action='store_true', help='measure peak Python memory of the first repeat (slower)')
    parser.add_argument('--out', help='write the JSON report here; an existing file is not replaced')
    args = parser.parse_args(argv)
    if args.repeats < 3:
        raise SystemExit('use at least 3 repeats so a median and a tail mean something')
    from annual_tax.engine import AnnualTaxEngine
    engine, cold_ms = timed(AnnualTaxEngine)                    # cold: first construction in this process, includes policy loading
    _, warm_ms = timed(AnnualTaxEngine)                          # a second construction (files are now cached by the OS)
    names = list(WORKLOADS) if args.workload == 'all' else [args.workload]
    report = {'schema': 'tax_engine_benchmark_v1', 'machine': {'python': platform.python_version(), 'implementation': platform.python_implementation(),
                                                               'platform': platform.platform(), 'cpu_count': os.cpu_count()},
              'policy_id': engine.policy.selected_federal_bundle.identity,
              'engine_start_ms': {'cold_first': round(cold_ms, 1), 'second': round(warm_ms, 1)},
              'results': [run_workload(engine, n, args.repeats, args.memory) for n in names],
              'note': 'No performance budget is set by this tool. Timings are for this machine and workload only.'}
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        target = Path(args.out)
        if target.exists():
            raise SystemExit('Refusing to replace existing ' + str(target))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
