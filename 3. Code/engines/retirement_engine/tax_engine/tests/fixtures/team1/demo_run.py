"""Manual try-out of the Person 1 ledger. SYNTHETIC data only.

    python -B tests/fixtures/team1/demo_run.py                      # runs demo_year.json
    python -B tests/fixtures/team1/demo_run.py my_year.json         # your own file (same shape)
    python -B tests/fixtures/team1/demo_run.py my_year.json --raw   # full JSON result instead of the summary
    python -B tests/fixtures/team1/demo_run.py --no-rules           # run without the rule tables

Input file shape: {"opening_state": {"lots": [...]}, "run_context": {...}, "events": [...]}  (see docs/team1/event_mapping.md).
Numbers are read as exact Decimals (never floats). Uses the real supplied rule tables when TAX_DATA_STANDARD is present,
otherwise runs with no rules (then wash sales are pending and retirement/annuity records are unsupported, on purpose).
"""
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from annual_tax.transactions import process_events  # noqa: E402


def money(x):
    return 'n/a (unsupported)' if x is None else f'{Decimal(x):,.2f}'


def main(argv):
    args = [a for a in argv[1:] if not a.startswith('--')]
    path = Path(args[0]) if args else Path(__file__).with_name('demo_year.json')
    doc = json.loads(path.read_text(encoding='utf-8'), parse_float=Decimal)
    rules = None
    if '--no-rules' not in argv and (ROOT / 'TAX_DATA_STANDARD').exists():
        from annual_tax.policy import Policy
        rules = Policy(ROOT / 'TAX_DATA_STANDARD')
    res = process_events(doc.get('opening_state', {'lots': []}), doc['events'], doc['run_context'], rules)
    if '--raw' in argv:
        print(json.dumps(res.to_dict(), indent=1, default=str))
        return 0
    print(f'file: {path.name}   rules: {"real supplied tables" if rules else "none"}')
    print(f'status: {res.status}   finality: {res.finality}   wash-sale coverage: {res.wash_sale_coverage_basis}')
    print('\nSALES (raw gain -> after wash-sale adjustment, which is what the tax step uses)')
    for s in res.realized_sales:
        print(f"  {s['event_id']}: {s['asset_id']} {s['units']} units  gain {money(s['gain'])}  disallowed {money(s['disallowed_loss'])}"
              f"  adjusted {money(s['adjusted_gain'])}  [{s['wash_sale_status']}]  terms: {sorted({a['term'] for a in s['lot_allocations']})}")
    print('\nINCOME RECORDS')
    for r in res.characterized_income:
        print(f"  {r['event_id']}: {r.get('event_type', r.get('character'))}  amount {money(r['amount'])}  ({r['inclusion_status']})")
    print('\nISSUES')
    for i in res.issues or []:
        print(f'  [{i.status}] {i.code}: {i.message}')
    if not res.issues:
        print('  none')
    print('\nLOTS LEFT' +('' if res.remaining_lots is not None else '  (none: the opening state could not be used)'))
    for l in res.remaining_lots or []:
        print(f'  {l.lot_id}: {l.asset_id} {l.units} units, basis {money(l.basis)}')
    if res.account_states:
        print('\nCARRY TO NEXT YEAR (account states)')
        for s in res.account_states:
            print('  ', {k: str(v) for k, v in s.items() if k != 'note'})
    if res.pending_windows or res.unresolved:
        print('\nPENDING / UNRESOLVED:', len(res.pending_windows), 'pending wash windows,', len(res.unresolved), 'unresolved records')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
