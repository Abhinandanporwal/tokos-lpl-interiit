from __future__ import annotations
import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path
from .core import serialize
from .engine import AnnualTaxEngine

def reject_constant(value: str) -> None:
    raise ValueError('Non-finite JSON numbers are not supported.')

def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key,value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON object member; correct the input file.')
        result[key] = value
    return result

def load_json(path: Path) -> dict:
    with path.open(encoding='utf-8-sig') as stream:
        value = json.load(stream, parse_float=Decimal, parse_int=int,
                          parse_constant=reject_constant, object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError('Each input must be a JSON object in its supplied contract.')
    return value

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Offline annual tax component, fixed 2026 supplied policy.')
    parser.add_argument('--persona', type=Path, help='Persona 0.12.0 JSON object')
    parser.add_argument('--portfolio', type=Path, help='Current nested CI 0.1.0 JSON snapshot')
    parser.add_argument('--scenario-id', help='Output identifier, no tax effect')
    parser.add_argument('--output', type=Path, help='JSON output file; otherwise stdout')
    parser.add_argument('--audit-policy', action='store_true', help='Offline policy inventory and snapshot only')
    parser.add_argument('--summary', action='store_true', help='Compact scenario output; omit full repeated evidence')
    parser.add_argument('--cost-facts', type=Path, help='Optional portfolio_cost_facts_v1 dated cost scenario')
    parser.add_argument('--annual-facts', type=Path, help='Optional annual_federal_facts for the combined cost/tax scenario')
    parser.add_argument('--cost-case', choices=('favours', 'base', 'against'), default='base',
                        help='Cost case used to reconcile fees into annual federal facts')
    args = parser.parse_args(argv)
    try:
        engine = AnnualTaxEngine()
        if args.audit_policy:
            from .reporting import audit_policy
            result = audit_policy(engine.policy)
        else:
            if args.persona is None or args.portfolio is None:
                parser.error('--persona and --portfolio are required unless --audit-policy is used')
            if args.annual_facts:
                if args.cost_facts is None:
                    parser.error('--annual-facts requires --cost-facts for the combined scenario')
                result = engine.calculate_portfolio_scenario_v1(load_json(args.persona), load_json(args.portfolio),
                        load_json(args.annual_facts), load_json(args.cost_facts), cost_case=args.cost_case)
            else:
                result = engine.calculate(load_json(args.persona), load_json(args.portfolio), args.scenario_id,
                                          cost_facts=load_json(args.cost_facts) if args.cost_facts else None)
            if args.summary:
                from .reporting import summarize
                if args.annual_facts:
                    result['portfolio'] = summarize(result['portfolio'])
                else:
                    result = summarize(result)
        payload = json.dumps(serialize(result), indent=2, ensure_ascii=False, allow_nan=False)+'\n'
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(payload, encoding='utf-8')
        else:
            sys.stdout.write(payload)
        return 0
    except (OSError, ValueError) as exc:
        # Do not print inputs, exception values, names or account information.
        error = {'finality_status': 'needs_input', 'error': type(exc).__name__,
                 'message': 'Unable to load input or policy. Check file availability, JSON syntax, duplicate keys and finite numeric values.'}
        sys.stderr.write(json.dumps(error)+'\n')
        return 2

if __name__ == '__main__':
    raise SystemExit(main())
