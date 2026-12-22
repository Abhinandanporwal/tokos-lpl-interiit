"""Reproduce ONE generated run and print what the engine did: python tools/debug_generated.py SEED PI_INDEX [--fast]
Rebuilds exactly the case tests/run_generated.py ran (same answers, same derived moves, same PI weights) and prints the checks, funding, tax residual and record errors."""
import json, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'src')); sys.path.insert(0, os.path.join(HERE, '..', 'tests'))
import gen_v2, run_generated as rg
from transition.engine import prepare, cost
from transition.model import Config


def build(seed, fast=False, moves_override=None):
    ans = rg.answers_for(seed)
    case = gen_v2.make(seed, n_pi=3, stress=True, answers=ans)
    ci, persona = case['ci'], case['persona']
    T = prepare()
    prep0 = prepare(ci, persona, [], Config(), tables=T)
    moves = rg.derive_moves(prep0, ci, persona, random.Random(seed * 31 + 7)) if moves_override is None else moves_override
    prep = prepare(ci, persona, moves, Config(milp=not fast), tables=T)
    return case, ci, persona, moves, prep


if __name__ == '__main__':
    seed, k = int(sys.argv[1]), int(sys.argv[2])
    case, ci, persona, moves, prep = build(seed, '--fast' in sys.argv)
    print('answers', rg.answers_for(seed)); print('moves', moves); print('prepare error', prep.error)
    w = gen_v2.base_weights(prep, case['pis'][k]['pi'])
    r = cost(prep, w, bands=False, record=True)
    print('status', r['status'], r.get('infeasible_reason'))
    print('checks', {a: b for a, b in r['checks'].items()})
    print('plan funding', r['plan']['funding'], 'pretax', r['plan']['pretax_distribution'], 'residual', r['plan']['tax_residual'], 'candidate', r['plan']['candidate'])
    print('by_category', {a: round(b, 2) for a, b in r['by_category'].items()})
    print('moves', json.dumps(r['moves']['applied'])[:400], 'moves tax', round(r['moves']['tax']['total'], 2))
    print('accounts', [(a['account_id'], a['account_type'], a['owner'], a['value'], a['scope'], a.get('transferable_in_kind')) for a in ci['accounts']])
    rec = r.get('post_transition_record')
    if rec:
        sys.path.insert(0, os.path.join(HERE, '..', 'tests')); import gen
        print('record errors', gen.validate(rec, persona)[:4])
