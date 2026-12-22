"""Run the engine on GENERATED cases (the optimiser team's generator, see gen_v2.py): every PI of every seed, exact and FAST, with moves derived BY RULE from the CI.

    python tests/run_generated.py [N=200] [WORKERS=12] [START_SEED=5000]   -> results/generated_runs.csv, results/GENERATED_SUMMARY.md

Nothing is hand-written: the persona answers (age around the 59.5 / 73 edges, filing status, state, wealth, account types, annuity on/off) come from a seeded draw, the moves come from
`derive_moves` (best eligible exchange target by `rank_annuity_targets`, rollover of a separated plan, Roth conversion of a fraction of a pre-tax IRA), the PI weights from the generated PI.
A failure is reproducible from (seed, answers). The invariants checked per run are the engine's own checks plus those in `invariants`.
"""
import collections, csv, json, os, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..', 'src')); sys.path.insert(0, HERE)

AGES = [None, None, None, 55, 58, 59, 60, 62, 65, 70, 72, 73, 74, 75, 80]
STATES = [None, None, 'CA', 'NY', 'TX', 'FL', 'IL', 'WA', 'NJ', 'PA']
FILING = [None, None, None, 'single', 'married_joint', 'head_of_household']
WEALTH = [None, None, None, 15000, 60000, 250000, 1200000, 6000000]
ACCTS = ['taxable_brokerage', 'bank_deposit', 'plan_401k_traditional', 'plan_401k_roth', 'traditional_ira', 'rollover_ira', 'roth_ira', 'sep_ira', 'annuity_nonqualified', 'annuity_qualified']
CHECKS = ('conservation_ok', 'pi_reached', 'no_loss_sale_with_rebuy', 'tax_funded_by_the_portfolio', 'outside_cash_within_tax_paid')


def answers_for(seed):
    rg = random.Random(seed * 7919 + 11)
    a = {}
    for key, pool in (('age', AGES), ('state', STATES), ('filing_status', FILING), ('investable_wealth', WEALTH)):
        v = rg.choice(pool)
        if v is not None:
            a[key] = v
    if rg.random() < 0.35:
        a['ci_account_types'] = rg.sample(ACCTS, rg.randint(2, 7))
    if rg.random() < 0.3:
        a['ci_include_annuity'] = rg.choice(['yes', 'no'])
    if rg.random() < 0.2:
        a['ci_include_stocks'] = rg.choice(['yes', 'no'])
    return a


def derive_moves(prep0, ci, persona, rg):
    """legal moves by RULE from the CI: no product, account id or amount is typed here"""
    from transition.engine import rank_annuity_targets, surrenderable_annuities
    from transition.moves import PRETAX_IRA
    moves = []
    for hid in surrenderable_annuities(prep0):
        if rg.random() < 0.5:
            ranked = [t for t in rank_annuity_targets(prep0, hid) if t['eligible']]
            if ranked:
                moves.append({'type': 'annuity_exchange', 'holding_id': hid, 'product': ranked[0]['product'], 'guarantee_years': ranked[0]['years']})          # whole contract only (no partial exchange)
    for a in ci['accounts']:
        if a['account_type'] in ('plan_401k_traditional', 'plan_403b') and (a['account_facts'].get('retirement') or {}).get('separation_date') and rg.random() < 0.5:
            moves.append({'type': 'rollover', 'account_id': a['account_id']})
        elif a['account_type'] in PRETAX_IRA and a['scope'] == 'in_scope' and rg.random() < 0.4:
            moves.append({'type': 'roth_conversion', 'account_id': a['account_id'], 'fraction': rg.choice([0.1, 0.25, 0.5, 1.0])})
    return moves


def policy(prep, r):
    """ledger cost + the Roth-last policy price (what the solver minimises): FAST and exact are compared on THIS, not on the ledger alone (a plan that raids the Roth looks cheaper on purpose)"""
    ROTH_LAST_RESORT = prep.cfg.roth_last_price
    roth = {a.aid for a in prep.state.accounts if a.bucket == 'tax_free'}
    return r['grand_total_cost'] + ROTH_LAST_RESORT * sum(v for k, v in (r['plan']['funding'] or {}).get('accounts', {}).items() if k in roth)


def one(job):
    seed, fast_too = job
    import gen_v2
    from transition.engine import prepare, cost
    from transition.model import Config
    global _T
    try: _T
    except NameError: _T = prepare()
    rows = []
    ans = answers_for(seed)
    try:
        case = gen_v2.make(seed, n_pi=3, stress=True, answers=ans)
    except Exception as e:
        return [{'seed': seed, 'status': 'gen_error', 'note': ('%s: %s' % (type(e).__name__, e))[:120], 'answers': json.dumps(ans)}]
    ci, persona = case['ci'], case['persona']
    rg = random.Random(seed * 31 + 7)
    prep0 = prepare(ci, persona, [], Config(), tables=_T)
    if prep0.error:
        return [{'seed': seed, 'status': 'intake_or_prepare_error', 'note': prep0.error['infeasible_reason'][:140], 'answers': json.dumps(ans)}]
    moves = derive_moves(prep0, ci, persona, rg)
    refused = ''
    prep = prepare(ci, persona, moves, Config(full_band_pass=os.environ.get('FULL_BAND', '1') != '0'), tables=_T)
    while prep.error and moves:                               # a refused move set: drop the last move and say so (a refusal is an intended answer, not a failure)
        refused += (prep.error.get('infeasible_reason') or '')[:90] + ' | '
        moves = moves[:-1]
        prep = prepare(ci, persona, moves, Config(), tables=_T)
    if prep.error:
        return [{'seed': seed, 'status': 'prepare_error', 'note': prep.error['infeasible_reason'][:140], 'answers': json.dumps(ans)}]
    prepf = prepare(ci, persona, moves, Config(milp=False), tables=_T) if fast_too else None
    for k, p in enumerate(case['pis']):
        w = gen_v2.base_weights(prep, p['pi'])
        row = {'seed': seed, 'pi': k, 'stress': p['stress'] or '', 'n_moves': len(moves), 'move_kinds': '|'.join(sorted(m['type'] for m in moves)), 'refused': refused,
               'n_accounts': len(ci['accounts']), 'age': round(persona['household']['primary'].get('age') or 0), 'answers': json.dumps(ans)}
        if w is None:
            row['status'] = 'pi_empty_in_base'; rows.append(row); continue
        row['n_products'] = len(w['weights'])
        t = time.perf_counter(); r = cost(prep, w, bands=False, record=True); row['secs'] = round(time.perf_counter() - t, 3)
        row['status'] = r['status']
        if r['status'] in ('infeasible', 'solver_timeout'):
            row['note'] = r['infeasible_reason'][:140]
        else:
            row['cost'] = round(r['total_one_off_cost'], 2); row['moves_cost'] = round(r['moves_cost'], 2); row['grand'] = round(r['grand_total_cost'], 2)
            row['policy_score'] = round(policy(prep, r), 2)
            ss = r['plan'].get('solver_stats') or {}
            row['tl_hits'] = ss.get('time_limit_hits'); row['presolve_retries'] = ss.get('presolve_retries'); row['s1_secs'] = ss.get('stage1_seconds'); row['s2_secs'] = ss.get('stage2_seconds'); row['n_bin'] = r['plan'].get('n_binaries')
            row['candidate'] = r['plan'].get('candidate'); row['polished'] = r['plan'].get('polished'); row['roth_off'] = r['plan'].get('funding_source_closed'); row['withheld_excess'] = r['checks'].get('tax_withheld_excess_usd')
            row['checks_ok'] = all(r['checks'].get(c, True) for c in CHECKS)
            row['failed_checks'] = '|'.join(c for c in CHECKS if not r['checks'].get(c, True))
            row['record_errors'] = len(gen_v2_validate(r['post_transition_record'], persona)) if r.get('post_transition_record') else -1
            row['base_value'] = round(r['net_value_after_costs'] + r['total_one_off_cost'] + (r['moves_cost'] if False else 0), 2)
        if prepf is not None:
            t = time.perf_counter(); rf = cost(prepf, w, bands=False); row['fast_secs'] = round(time.perf_counter() - t, 3)
            row['fast_status'] = rf['status']
            if rf['status'] == 'ok' and r['status'] == 'ok':
                row['fast_regret'] = round(policy(prepf, rf) - policy(prep, r), 2)           # on the SOLVER's objective (cost + Roth-last price)
                row['fast_regret_ledger'] = round(rf['grand_total_cost'] - r['grand_total_cost'], 2)
        if k == 0:                                                                                   # annuity branch on the first PI: the whole surrender (no partial surrender, D100)
            from transition.engine import surrenderable_annuities
            sur = surrenderable_annuities(prep)
            row['n_surrenderable'] = len(sur)
            if sur:
                for tag, arg in (('surr_all', 'surrender_all'),):
                    ra = cost(prep, w, bands=False, record=True, annuity=arg)
                    row[tag + '_status'] = ra['status']
                    if ra['status'] == 'ok':
                        row[tag + '_extra'] = round(ra['grand_total_cost'] - r['grand_total_cost'], 2) if r['status'] == 'ok' else None
                        row[tag + '_checks_ok'] = all(ra['checks'].get(c, True) for c in CHECKS)
                        row[tag + '_record_errors'] = len(gen_v2_validate(ra['post_transition_record'], persona))
                    else:
                        row[tag + '_note'] = (ra.get('infeasible_reason') or '')[:100]
        rows.append(row)
    return rows


def gen_v2_validate(rec, persona):
    sys.path.insert(0, os.path.join(HERE, '..', 'reference', 'ci', 'validators'))
    import gen
    return gen.validate(rec, persona)


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 5000
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        rows = [r for rs in ex.map(one, [(s, True) for s in range(start, start + n)], chunksize=2) for r in rs]
    wall = time.time() - t0
    keys = []; [keys.append(k) for r in rows for k in r if k not in keys]
    out = os.path.join(HERE, '..', 'results', 'generated_runs.csv')
    with open(out, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(rows)
    st = collections.Counter(r['status'] for r in rows)
    ok = [r for r in rows if r['status'] == 'ok']
    secs = [r['secs'] for r in ok]; fsecs = [r['fast_secs'] for r in ok if 'fast_secs' in r]
    reg = [r['fast_regret'] for r in rows if 'fast_regret' in r]
    q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))] if xs else 0
    S = ['# Generated-case run (%s): %d seeds from %d, %d PI rows, wall %.0fs' % (time.strftime('%Y-%m-%d %H:%M'), n, start, len(rows), wall), '',
         '- status counts: %s' % dict(st),
         '- engine checks all true on solved rows: %s | rows with a failed check: %s' % (all(r.get('checks_ok') for r in ok), [(r['seed'], r['pi'], r['failed_checks']) for r in ok if not r.get('checks_ok')][:10]),
         '- post-transition record errors on solved rows: %s' % collections.Counter(r.get('record_errors') for r in ok),
         '- exact seconds per cost() inside the pool: median %.3f p90 %.3f p99 %.2f max %.2f | FAST: median %.3f p90 %.3f max %.2f' % (statistics.median(secs or [0]), q(secs, .9), q(secs, .99), max(secs or [0]), statistics.median(fsecs or [0]), q(fsecs, .9), max(fsecs or [0])),
         '- FAST regret (grand cost over exact): identical on %d of %d, total $%.0f, worst $%.0f' % (sum(1 for x in reg if abs(x) < 0.02), len(reg), sum(x for x in reg if x > 0.02), max(reg or [0])),
         '- moves: %s' % dict(collections.Counter(k for r in rows if r.get('move_kinds') for k in r['move_kinds'].split('|'))),
         '- annuity branches (first PI of each case with a surrenderable contract): surrender_all %s | checks all true: %s | record errors: %s' % (
             dict(collections.Counter(r['surr_all_status'] for r in rows if r.get('surr_all_status'))),
             all(r.get('surr_all_checks_ok') for r in rows if r.get('surr_all_status') == 'ok'), sum(int(r.get('surr_all_record_errors') or 0) for r in rows)),
         '- solver: time-limit hits %d | presolve retries %d | unpolished plans %d | funding source closed to reach a fixed point in %d rows | rows funded with an over-withholding above $0.01: %d' % (sum(int(r.get('tl_hits') or 0) for r in ok), sum(int(r.get('presolve_retries') or 0) for r in ok), sum(1 for r in ok if r.get('polished') is False), sum(1 for r in ok if r.get('roth_off')), sum(1 for r in ok if abs(float(r.get('withheld_excess') or 0)) > 0.01)),
         '- refused move sets (dropped and rerun): %d seeds' % len({r['seed'] for r in rows if r.get('refused')}),
         '', '## non-ok statuses (first 25)', ''] + ['- seed %s pi %s %s: %s' % (r['seed'], r.get('pi'), r['status'], r.get('note', '')[:120]) for r in rows if r['status'] not in ('ok',)][:25]
    open(os.path.join(HERE, '..', 'results', 'GENERATED_SUMMARY.md'), 'w', encoding='utf-8').write('\n'.join(S)); print('\n'.join(S))
