"""Run one year end to end: events -> ledger -> annual federal diagnostic. Usage: python -B tools/run_event_adapter.py FILE.json [--raw]

FILE.json holds opening_state, events, run_context and household (see docs/team3/ADAPTER.md). All data are read as exact decimals."""
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from annual_tax.engine import AnnualTaxEngine          # noqa: E402
from annual_tax.event_adapter import context_for_engine, run_annual_federal  # noqa: E402

DEFAULT = Path(__file__).resolve().parents[1] / 'tests' / 'fixtures' / 'team3' / 'example_year.json'


def main(argv):
    path = Path(next((a for a in argv if not a.startswith('--')), DEFAULT))
    doc = json.loads(path.read_text(encoding='utf-8'), parse_float=Decimal)
    engine = AnnualTaxEngine()
    given = dict(doc['run_context'])                      # the file may hold a short context; it is completed with the engine's policy identity
    year = given.pop('event_year')
    context = context_for_engine(engine, year, **{k: v for k, v in given.items() if k not in ('policy_id', 'interface_version')})
    result = run_annual_federal(doc['opening_state'], doc['events'], context, doc['household'], engine)
    if '--raw' in argv:
        print(json.dumps(result, indent=2, default=str))
        return
    annual = result['annual_federal'] or {}
    print(f"status: {result['status']}   ledger: {result['ledger']['status']}/{result['ledger']['finality']}")
    print(f"bounded federal tax: {annual.get('bounded_federal_tax')}   (federal_total is never claimed: {annual.get('federal_total')})")
    cap = annual.get('capital') or {}
    print(f"short_net {cap.get('short_net')}  long_net {cap.get('long_net')}  carryovers {cap.get('carryovers')}")
    print('event-derived:', result['event_derived'])
    for i in result['issues'] + (annual.get('issues') and [{'code': c, 'blocking': False, 'message': ''} for c in annual['issues']] or []):
        print(f"  issue {i['code']}{' (BLOCKING)' if i.get('blocking') else ''}: {i.get('message', '')}")


if __name__ == '__main__':
    main(sys.argv[1:])
