"""Manual test kit: run one case through the real engine and compare each stage with YOUR hand-worked locks.

Usage
  python -B tools/manual_check.py CASE_DIR [--only stage,stage] [--skip stage,stage] [--brief] [--json]
  python -B tools/manual_check.py --list-stages
  python -B tools/manual_check.py --reset A_events [--yes]      restore your working copy from the pristine case

CASE_DIR holds case.json (the inputs you edit) and locks.json (the values you expect, worked by hand). A bare name such as
A_events means manual_test/my_cases/A_events. See manual_test/README.md.

A LOCK is a value you typed in locks.json. Each stage ends in one status:
  [OK]        every locked value matches the engine
  [DIFF]      a locked value differs, or a locked row is missing from the output
  [UNLOCKED]  nothing in this stage is locked; the engine's values are shown so you can check them by hand
  [BLOCKED]   an earlier part stopped, so this stage has no values; any locks here CANNOT be checked and count as differences
  [SKIP]      switched off with --skip or --only (or not used in this mode)
Locks are never created from engine output: that would only copy the engine's answer. There is no option for it.

Exit code: 0 all good; 1 at least one DIFF; 2 the case or locks file is wrong; 3 no lock was checked ("nothing verified").
"""
from __future__ import annotations

import argparse
import copy
import shutil
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PRISTINE = ROOT / 'manual_test' / 'cases'
WORKING = ROOT / 'manual_test' / 'my_cases'

STAGES = ('inputs', 'opening_lots', 'sales', 'income', 'account_states', 'remaining_lots', 'tax_facts', 'netting', 'tax', 'outcome')
TITLES = {'inputs': 'INPUT CHECK', 'opening_lots': 'OPENING LOTS', 'sales': 'SALES (one row per lot sold)', 'income': 'INCOME RECORDS',
          'account_states': 'ACCOUNT STATES (IRA basis, annuity)', 'remaining_lots': 'REMAINING LOTS', 'tax_facts': 'FACTS SENT TO THE TAX CALCULATOR',
          'netting': 'CAPITAL NETTING AND CARRYOVER', 'tax': 'TAX STEPS', 'outcome': 'OUTCOME AND ISSUES'}
HINTS = {
    'inputs': 'valid when the persona and CI sums tie and nothing blocks the run',
    'opening_lots': 'one row per lot in the snapshot: units, basis, acquisition date',
    'sales': 'oldest lot first (FIFO). basis = lot basis x units taken / lot units. net proceeds = gross - selling cost, shared by units. gain = net proceeds - basis. long term if held more than a year. loss: look 30 days either side for the same asset bought; disallowed = loss x replacement units / units sold; adjusted = gain + disallowed',
    'income': 'one row per dividend part or account event; IRA taxable = withdrawal x (1 - basis / (year-end value + withdrawals + conversions)); annuity withdrawal taxable = smaller of amount and (value - investment)',
    'account_states': 'IRA basis after = basis - tax-free part; annuity investment in contract after the event',
    'remaining_lots': 'units and basis left after sales; a wash-sale replacement lot carries the disallowed loss in its basis and the old start date',
    'tax_facts': 'household income + income from events (qualified dividends are in both numbers); one capital event per lot sold with its adjusted gain',
    'netting': 'short net = short gains - short losses - old short carryover; long net likewise; preferential gain = smaller of long net and total (not below 0); loss deduction = smaller of 3000 and the net loss',
    'tax': 'AGI = income + net gain (or - allowed loss); taxable = AGI - deduction; preferential part taxed 0% / 15% on top of the ordinary part; regular tax = lower of that and all-ordinary tax',
    'outcome': 'status, whether the ledger accepted the events, and the codes of any issue that blocks a result',
}
FIELDS = {
    'inputs': {'structurally_valid', 'blocking_issue_codes'},
    'opening_lots': {'units', 'basis', 'acquisition_date', 'how_acquired', 'owner_id', 'account_id', 'asset_id'},
    'sales': {'units', 'allocated_basis', 'net_proceeds', 'gain', 'term', 'term_status', 'holding_start', 'acquisition_date', 'disallowed_loss',
              'adjusted_gain', 'wash_status', 'sale_selling_costs'},
    'income': {'amount', 'income_inclusion_amount', 'term', 'inclusion_status', 'nontaxable_amount', 'additional_tax_base', 'pro_rata_ratio', 'reason'},
    'account_states': None,
    'remaining_lots': {'units', 'basis', 'acquisition_date', 'holding_start', 'how_acquired', 'holding_flag'},
    'tax_facts': None,
    'netting': {'short_net', 'long_net', 'net_capital', 'preferential_gain', 'ordinary_gain', 'loss_deduction', 'carryover_short', 'carryover_long'},
    'tax': {'adjusted_gross_income', 'deduction', 'taxable_income', 'ordinary_taxable_income', 'preferential_taxable_income', 'regular_tax', 'niit',
            'nonrefundable_credits_used', 'bounded_federal_tax'},
    'outcome': {'status', 'ledger_status', 'ledger_finality', 'blocking_issue_codes', 'ledger_issue_codes', 'calculator_issue_codes'},
}


class ConfigError(Exception):
    pass


def show(value):
    if value is None:
        return 'None'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (list, tuple)):
        return '[' + ', '.join(show(v) for v in value) + ']'
    return str(value)


def same(expected, got, tolerance):
    """Locked value against engine value: numbers by value (so 15887.8 equals 15887.800), lists as sets of text, NULL means empty."""
    if expected == 'NULL':
        return got is None or got == []
    if isinstance(expected, list):
        return isinstance(got, list) and sorted(show(v) for v in expected) == sorted(show(v) for v in got)
    if got is None or isinstance(got, list):
        return False
    a, b = show(expected), show(got)
    try:
        return abs(Decimal(a) - Decimal(b)) <= tolerance
    except InvalidOperation:
        return a == b


def clean(obj):
    """Drop documentation keys that start with an underscore (top level of a case or locks file and of the household)."""
    return {k: v for k, v in obj.items() if not str(k).startswith('_')}


def load(path: Path):
    from annual_tax.__main__ import load_json          # the same exact-decimal, duplicate-refusing loader as the command line
    try:
        return load_json(path)
    except FileNotFoundError:
        raise ConfigError(f'file not found: {path}')
    except ValueError as exc:
        raise ConfigError(f'{path.name}: {exc}')


def check_locks(locks):
    if not isinstance(locks.get('stages'), dict):
        raise ConfigError('locks.json needs a "stages" object')
    unknown = set(clean(locks)) - {'stages', 'tolerance'}
    if unknown:
        raise ConfigError(f'locks.json: unknown top-level key(s) {sorted(unknown)}')
    for stage, rows in locks['stages'].items():
        if stage not in STAGES:
            raise ConfigError(f'locks.json: unknown stage {stage!r}. Stages are: {", ".join(STAGES)}')
        if not isinstance(rows, dict):
            raise ConfigError(f'locks.json: stage {stage!r} must be an object of rows')
        for row, fields in rows.items():
            if not isinstance(fields, dict):
                raise ConfigError(f'locks.json: {stage}/{row} must be an object of fields')
            allowed = FIELDS[stage]
            bad = [f for f in fields if allowed is not None and f not in allowed]
            if bad:
                raise ConfigError(f'locks.json: unknown field(s) {bad} in {stage}/{row}. Allowed: {", ".join(sorted(allowed))}')


def collect(case, case_dir: Path):
    """Run the real pipeline and return (stage -> rows or None, blocked reasons, raw result)."""
    from annual_tax.engine import AnnualTaxEngine
    from annual_tax.event_adapter import build_annual_facts, run_annual_federal
    from annual_tax.persona_ci_bridge import build_from_persona_ci, run_persona_ci
    from annual_tax.transactions import process_events

    mode, year = case.get('mode'), case.get('event_year')
    if mode not in ('events', 'persona_ci') or type(year) is not int:
        raise ConfigError('case.json needs "mode" ("events" or "persona_ci") and an integer "event_year"')
    engine = AnnualTaxEngine()
    ctx = engine.run_context_v1(year, **({'wash_sale_coverage': case['wash_sale_coverage']} if case.get('wash_sale_coverage') else {}))
    events = case.get('events') or []
    rows: dict[str, dict | None] = {s: None for s in STAGES}
    why: dict[str, str] = {}
    built = None
    if mode == 'events':
        if not isinstance(case.get('opening_lots'), list) or not isinstance(case.get('household'), dict):
            raise ConfigError('an events case needs "opening_lots" (a list) and "household" (an object)')
        opening, household = {'lots': case['opening_lots']}, clean(case['household'])
        result = run_annual_federal(opening, events, ctx, household, engine)
        rows['inputs'] = None
        why['inputs'] = 'not used in events mode'
    else:
        persona, portfolio = load(case_dir / case['persona_file']), load(case_dir / case['ci_file'])
        att = case.get('attestations')
        built = build_from_persona_ci(persona, portfolio, events, ctx, att, engine.policy)
        result = run_persona_ci(persona, portfolio, events, ctx, att, engine)
        opening, household = built['opening_state'], built['household']
        blocking = sorted({i['code'] for i in built['issues'] if i['blocking']})
        rows['inputs'] = {'all': {'structurally_valid': 'persona_ci_invalid' not in blocking, 'blocking_issue_codes': blocking}}
    blocking_all = sorted({i['code'] for i in result['issues'] if i.get('blocking')})
    stop = ('the run was stopped by: ' + ', '.join(blocking_all)) if blocking_all else 'the run did not reach this part'

    if opening is not None:
        rows['opening_lots'] = {l['lot_id']: {k: l.get(k) for k in ('units', 'basis', 'acquisition_date', 'how_acquired', 'owner_id', 'account_id', 'asset_id')}
                                for l in opening['lots']}
    else:
        why['opening_lots'] = stop

    batch = None
    if result.get('ledger') is not None and opening is not None:
        batch = process_events(copy.deepcopy(opening), copy.deepcopy(events), ctx, engine.policy).to_dict()
    if batch is not None and batch['status'] == 'processed':
        sales = {}
        for s in batch['realized_sales']:
            for a in s['lot_allocations']:
                sales[f"{s['event_id']}:{a['lot_id']}"] = {
                    'units': a['units'], 'allocated_basis': a['allocated_basis'], 'net_proceeds': a['net_proceeds'], 'gain': a['gain'],
                    'term': a.get('term'), 'term_status': a.get('term_status'), 'holding_start': a.get('holding_start'),
                    'acquisition_date': a.get('acquisition_date'), 'disallowed_loss': a['disallowed_loss'], 'adjusted_gain': a['adjusted_gain'],
                    'wash_status': s['wash_sale_status'], 'sale_selling_costs': s['selling_costs']}
        rows['sales'] = sales
        # a record the engine could not state (for example a return-of-capital part) has no character: show it as "<event>:no_character"
        rows['income'] = {f"{r['event_id']}:{r.get('character') or 'no_character'}": {k: r.get(k) for k in FIELDS['income'] if r.get(k) is not None}
                          for r in batch['characterized_income']}
        rows['account_states'] = {str(a.get('account_id') or a.get('owner_id')): {k: v for k, v in a.items() if v is not None and k not in ('account_id', 'owner_id')}
                                  for a in batch['account_states']}
        rows['remaining_lots'] = {l['lot_id']: {k: l.get(k) for k in FIELDS['remaining_lots'] if l.get(k) is not None} for l in (batch['remaining_lots'] or [])}
        if household is not None:
            facts, _, _ = build_annual_facts(batch, household, ctx, result['policy_id'])
            if facts is not None:
                tf = {'income': {k: facts['income'][k] for k in ('noncapital_income', 'qualified_dividends', 'adjustments')},
                      'prior_carryovers': {'short': facts['prior_carryovers']['short'], 'long': facts['prior_carryovers']['long']}}
                for c in facts['capital_events']:
                    tf['capital_event:' + c['event_id']] = {'character': c['character'], 'adjusted_gain': c['adjusted_gain'], 'date': c['date']}
                rows['tax_facts'] = tf
    else:
        reason = (f"the event ledger returned status {batch['status']!r}: " + ', '.join(sorted({i['code'] for i in batch['issues']}))) if batch else stop
        for s in ('sales', 'income', 'account_states', 'remaining_lots'):
            why[s] = reason
    if rows['tax_facts'] is None:
        why['tax_facts'] = why.get('sales') or stop

    annual = result.get('annual_federal')
    if annual is not None:
        cap, calc = annual.get('capital') or {}, annual.get('calculation') or {}
        carry = cap.get('carryovers') or {}
        rows['netting'] = {'all': {'short_net': cap.get('short_net'), 'long_net': cap.get('long_net'), 'net_capital': cap.get('net_capital'),
                                   'preferential_gain': cap.get('preferential_gain'), 'ordinary_gain': cap.get('ordinary_gain'),
                                   'loss_deduction': cap.get('loss_deduction'), 'carryover_short': carry.get('short_term'), 'carryover_long': carry.get('long_term')}}
        rows['tax'] = {'all': {'adjusted_gross_income': calc.get('adjusted_gross_income'), 'deduction': calc.get('deduction'),
                               'taxable_income': calc.get('taxable_income'), 'ordinary_taxable_income': calc.get('ordinary_taxable_income'),
                               'preferential_taxable_income': calc.get('preferential_taxable_income'), 'regular_tax': calc.get('regular_tax'),
                               'niit': calc.get('niit'), 'nonrefundable_credits_used': calc.get('nonrefundable_credits_used'),
                               'bounded_federal_tax': annual.get('bounded_federal_tax')}}
        if not calc:
            why['tax'] = 'the calculator stopped before the tax steps: ' + ', '.join(annual.get('issues') or [])
            rows['tax'] = None
    else:
        why['netting'] = why['tax'] = stop
    ledger = result.get('ledger')
    rows['outcome'] = {'all': {'status': result['status'], 'ledger_status': ledger['status'] if ledger else 'not_run',
                               'ledger_finality': ledger['finality'] if ledger else None, 'blocking_issue_codes': blocking_all,
                               'ledger_issue_codes': sorted({i['code'] for i in (ledger or {}).get('issues', [])}),
                               'calculator_issue_codes': sorted(annual.get('issues') or []) if annual else []}}
    return rows, why, result


def report(rows, why, locks, selected, brief):
    tolerance = Decimal(str(locks.get('tolerance', '0')))
    locked_rows = locks['stages']
    summary, first_diff, checked, matched, unchecked = [], None, 0, 0, 0
    for stage in STAGES:
        lock = locked_rows.get(stage) or {}
        actual = rows[stage]
        if stage not in selected:
            status, note = 'SKIP', 'switched off'
        elif actual is None and stage in why and why[stage] == 'not used in events mode':
            status, note = 'SKIP', why[stage]
        elif actual is None:
            status, note = 'BLOCKED', why.get(stage, 'no values')
            stuck = sum(1 for row in lock.values() for v in row.values() if v is not None)
            if stuck:
                unchecked += stuck
                note += f'   !! {stuck} locked value(s) here could NOT be checked and count as differences'
        else:
            status, note = None, ''
        lines, diffs, n_locked, n_ok = [], 0, 0, 0
        if status is None:
            for row_key in list(actual) + [k for k in lock if k not in actual]:
                got_row, lock_row = actual.get(row_key), lock.get(row_key) or {}
                if got_row is None:
                    for f, expected in lock_row.items():
                        if expected is not None:
                            n_locked += 1
                            diffs += 1
                    lines.append(f'  {row_key}: ROW IS MISSING from the output but you locked it  <-- DIFF')
                    continue
                lines.append(f'  {row_key}')
                for f in list(got_row) + [k for k in lock_row if k not in got_row]:
                    value, expected = got_row.get(f), lock_row.get(f)
                    if expected is None and f not in lock_row:
                        mark = '(unlocked)'
                    elif expected is None:
                        mark = '(unlocked)'
                    else:
                        n_locked += 1
                        if same(expected, value, tolerance):
                            n_ok += 1
                            mark = 'locked, matches'
                        else:
                            diffs += 1
                            mark = f'<-- DIFF: you expected {show(expected)}'
                    lines.append(f'      {f:<28} {show(value):<28} {mark}')
            status = 'DIFF' if diffs else ('OK' if n_locked else 'UNLOCKED')
            note = f'{n_ok} of {n_locked} locked values match' if n_locked else 'nothing locked here; check these by hand'
        checked += n_locked if status in ('OK', 'DIFF') else 0
        matched += n_ok
        if status == 'DIFF' and first_diff is None:
            first_diff = stage
        summary.append((stage, status))
        print(f'\n[{status}]'.ljust(13) + f'{STAGES.index(stage) + 1}. {TITLES[stage]}  -  {note}')
        if status not in ('SKIP', 'BLOCKED') and not brief:
            print('    how to check by hand: ' + HINTS[stage])
            print('\n'.join(lines))
    counts = {k: sum(1 for _, s in summary if s == k) for k in ('OK', 'DIFF', 'UNLOCKED', 'BLOCKED', 'SKIP')}
    print('\n' + '=' * 72)
    print('SUMMARY  ' + ' | '.join(f'{k} {v}' for k, v in counts.items()))
    print(f'Locked values checked: {checked}   matched: {matched}   different: {checked - matched}')
    if unchecked:
        print(f'Locked values in BLOCKED stages that could not be checked: {unchecked} (counted as differences; remove those locks if the refusal is what you expected)')
    print('FIRST DIFFERENCE: ' + (f'stage "{first_diff}" (later stages may differ only because of it)' if first_diff else 'none'))
    if counts['DIFF'] or unchecked:
        return 1
    if checked == 0:
        print('NOTHING VERIFIED: no locked value was checked. Fill in locks.json with your hand-worked numbers.')
        return 3
    return 0


def reset(name: str, yes: bool) -> int:
    src, dst = PRISTINE / name, WORKING / name
    if not src.is_dir():
        raise ConfigError(f'no pristine case named {name!r}. Available: {", ".join(sorted(p.name for p in PRISTINE.iterdir() if p.is_dir()))}')
    if dst.exists() and not yes:
        print(f'{dst} already exists and may hold your edits. Run again with --yes to replace it with the pristine copy.')
        return 2
    shutil.copytree(src, dst, dirs_exist_ok=True)
    print(f'Working copy restored: {dst}')
    return 0


def main(argv) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    parser.add_argument('case', nargs='?')
    parser.add_argument('--only', help='comma list of stages to check')
    parser.add_argument('--skip', help='comma list of stages to switch off')
    parser.add_argument('--brief', action='store_true', help='stage statuses only, no row detail')
    parser.add_argument('--json', action='store_true', help='also print the raw engine result')
    parser.add_argument('--list-stages', action='store_true')
    parser.add_argument('--reset', metavar='NAME', help='restore manual_test/my_cases/NAME from the pristine case')
    parser.add_argument('--yes', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.list_stages:
            for i, s in enumerate(STAGES, 1):
                print(f'{i}. {s:<15} {TITLES[s]}\n   {HINTS[s]}')
            return 0
        if args.reset:
            return reset(args.reset, args.yes)
        if not args.case:
            parser.print_help()
            return 2
        case_dir = Path(args.case)
        if not case_dir.is_dir():
            case_dir = WORKING / args.case
        if not case_dir.is_dir():
            raise ConfigError(f'case folder not found: {args.case}')
        selected = set(STAGES)
        for opt, keep in ((args.only, True), (args.skip, False)):
            if opt:
                names = {n.strip() for n in opt.split(',') if n.strip()}
                bad = names - set(STAGES)
                if bad:
                    raise ConfigError(f'unknown stage(s) {sorted(bad)}. Stages are: {", ".join(STAGES)}')
                selected = names if keep else selected - names
        case, locks = clean(load(case_dir / 'case.json')), load(case_dir / 'locks.json')
        check_locks(locks)
        rows, why, result = collect(case, case_dir)
        if case['mode'] == 'events' and any(v is not None for row in (locks['stages'].get('inputs') or {}).values() for v in row.values()):
            raise ConfigError('locks.json locks stage "inputs", which is only used in persona_ci mode')
        print(f'MANUAL CHECK   case: {case_dir.name}   mode: {case["mode"]}   year: {case["event_year"]}   policy: {result["policy_id"][:12]}...')
        print('[OK] all locks match | [DIFF] a lock differs | [UNLOCKED] nothing locked, check by hand | [BLOCKED] earlier part stopped | [SKIP] switched off')
        code = report(rows, why, locks, selected, args.brief)
        if args.json:
            import json
            print('\nRAW RESULT\n' + json.dumps(result, indent=2, default=str))
        return code
    except ConfigError as exc:
        print('PROBLEM WITH THE CASE: ' + str(exc))
        return 2


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
