"""Run the engine on YOUR OWN files and read the answer (manual testing):

    python tools/run_case.py --ci ci.json --persona persona.json --pi pi.json [--moves moves.json] [--annuity keep|surrender_all|'{"H001": 0.5}'] [--fast] [--bands] [--out result.json]

--ci / --persona: a CI (schema 0.1.0) and persona (0.6.0) record, e.g. the generator's `current_investment_*.json` and `persona_*.json`
--pi: EITHER {"weights": {"VTI": 0.6, "AGG": 0.4}} OR a PI record in the CI schema (the generator's `proposed_investment_*.json`). A PI RECORD is reduced to weights over the
                   accounts that are IN the engine's base (an employer plan stays out unless a rollover move is given; annuity holdings are moves, not weights): what is used is printed.
--moves: a JSON list, e.g. [{"type": "rollover", "account_id": "A03"}, {"type": "roth_conversion", "account_id": "A04", "fraction": 0.25},
                   {"type": "annuity_exchange", "holding_id": "H012", "product": "GUARDIAN_FTA", "guarantee_years": 5}]    (`rank_annuity_targets` lists the legal targets: --targets H012)
Prints the status, the cost split, where the tax is paid from, every flag, the checks, the plan (sells per lot, buys per account), and (--bands) the favours/base/against range."""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'src'))
from transition.engine import cost, prepare, rank_annuity_targets, surrenderable_annuities
from transition.model import Config


def weights_from_record(prep, rec):
    from transition.pireader import weights_from_record as read      # the one reader of a PI record
    w, info = read(prep, prep.ci, rec)
    print('PI record read:', {k: v for k, v in info.items() if k in ('pi_base_value', 'ci_base_value', 'base_value_ratio', 'pi_annuity_value', 'priced_faithfully')})
    return w or {'weights': {}}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ci', required=True); ap.add_argument('--persona', required=True); ap.add_argument('--pi', required=False)
    ap.add_argument('--moves'); ap.add_argument('--annuity', default='keep'); ap.add_argument('--fast', action='store_true'); ap.add_argument('--bands', action='store_true')
    ap.add_argument('--out'); ap.add_argument('--targets', help='list the legal exchange targets of this annuity holding id and stop')
    a = ap.parse_args()
    ci, persona = json.load(open(a.ci, encoding='utf-8')), json.load(open(a.persona, encoding='utf-8'))
    moves = json.load(open(a.moves, encoding='utf-8')) if a.moves else []
    prep = prepare(ci, persona, moves, Config(milp=not a.fast))
    if prep.error:
        print('NOT PRICED:', prep.error['infeasible_reason']); [print('  -', e) for e in prep.error.get('intake_errors', prep.error.get('move_errors', []))[:15]]; sys.exit(2)
    print('surrenderable annuity contracts:', surrenderable_annuities(prep) or 'none', '| accounts in the weight base:', [x.aid for x in prep.state.accounts])
    if a.targets:
        for t in rank_annuity_targets(prep, a.targets)[:12]:
            print('  %-16s %2d-yr  %.2f%%  eligible=%s %s' % (t['product'], t['years'], 100 * t['base_rate'], t['eligible'], '; '.join(t['reasons'])[:80]))
        sys.exit(0)
    if not a.pi:
        sys.exit('--pi is required')
    pi = json.load(open(a.pi, encoding='utf-8'))
    if 'accounts' in pi:
        pi = weights_from_record(prep, pi)
    print('PI weights used:', {k: round(v / sum(pi['weights'].values()), 4) for k, v in sorted(pi['weights'].items(), key=lambda kv: -kv[1])[:12]}, '...' if len(pi['weights']) > 12 else '')
    ann = a.annuity if a.annuity in ('keep', 'surrender_all') else json.loads(a.annuity)
    r = cost(prep, pi, annuity=ann, bands=a.bands, record=True)
    print('STATUS', r['status'], r.get('infeasible_reason', ''))
    if r['status'] in ('infeasible', 'solver_timeout'):
        sys.exit(1)
    print('cost: weights stage %.2f | moves %.2f | GRAND %.2f  (%.3f%% of the base) | net value after costs %.2f | seconds %.2f' % (r['total_one_off_cost'], r['moves_cost'], r['grand_total_cost'], 100 * r['cost_pct_of_base'], r['net_value_after_costs'], r['seconds']))
    print('by category:', {k: round(v, 2) for k, v in r['by_category'].items()})
    print('tax paid from:', {k: round(v, 2) for k, v in (r['plan']['funding'] or {}).get('accounts', {}).items()}, '| IRA distribution %.2f (taxable %.2f)' % (r['plan']['pretax_distribution'], r['plan']['pretax_taxable']))
    print('checks:', {k: v for k, v in r['checks'].items() if isinstance(v, bool) or 'gap' in k or 'excess' in k})
    print('sells (lot -> $):', r['plan']['sells']); print('buys (account/product -> $):', r['plan']['buys'])
    print('flags (%d):' % len(r['flags'])); [print('  -', f[:220]) for f in r['flags']]
    if a.bands:
        print('bands (base plan in each scenario):', {k: round(v, 2) for k, v in r['bands'].items()}, '| grand-cost range', r.get('band_grand_range'), '| plan flips:', r['plan_flips_across_band'])
        print('unknowns behind the width:', r.get('band_drivers'))
    if a.out:
        json.dump(r, open(a.out, 'w', encoding='utf-8'), indent=1, default=str); print('full result written to', a.out)
