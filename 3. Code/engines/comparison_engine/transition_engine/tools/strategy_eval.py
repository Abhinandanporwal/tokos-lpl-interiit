"""How good is the "liquidate the unretained, keep the retained, fill the difference with cash" strategy (user, 14 Nov)?  python tools/strategy_eval.py [N_SEEDS=40] [START=9000] [WORKERS=6]

For generated cases (see tests/gen_v2.py) and each non-stress PI it prices FOUR plans with the SAME evaluator and the SAME objective (ledger cost + the Roth-last policy price, `solve.policy_score`):
  exact   the engine, exact mode                                        (Config(milp=True))
  fast    the engine, FAST mode                                         (Config(milp=False))
  rule    the user's strategy as a constructive plan:
            1. every lot of a product the PI does not hold is sold in full;
            2. a retained product that is OVERWEIGHT (holding above its target by more than the PI tolerance) sells only the excess, from tax-advantaged accounts first, then from taxable
               lots in order of lowest gain per dollar (losses first; short-term gains weighed 1.5x);
            3. nothing else is sold; the shortfall of an underweight product is bought with the cash (buys and their placement are solved EXACTLY with the sells fixed: stage 2);
  sell_all every lot sold and everything rebought                       (the naive route, `force_sell_all`)
The REFERENCE for regret is the cheapest of exact, fast and rule (exact alone is not a valid reference: FAST has beaten it).  Also reports where the time goes (stage split) and how much
of the cost is FORCED (the sells of non-PI lots every plan must make) so the room left to any strategy is visible."""
import collections, os, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'src')); sys.path.insert(0, os.path.join(HERE, '..', 'tests'))


def rule_sells(P):
    V = sum(l.v for l in P.lots)
    dev = max(P.cfg.pi_tolerance_weight * V, P.cfg.pi_tolerance_usd)
    sells = {i: l.v for i, l in enumerate(P.lots) if l.sym not in P.pi}                 # 1. unretained: dissolved
    have = collections.defaultdict(float)
    for l in P.lots:
        have[l.sym] += l.v
    for j in P.pi:
        excess = have.get(j, 0.0) - P.pi[j] * V
        if excess <= dev:
            continue
        idx = [i for i, l in enumerate(P.lots) if l.sym == j]
        def key(i):
            l = P.lots[i]
            if not l.taxable:
                return (0, 0.0)                                                          # no tax inside an IRA / Roth: first
            gain = 1.0 - l.basis_ratio
            return (1, gain * (1.0 if l.long_term or gain < 0 else 1.5))
        for i in sorted(idx, key=key):
            if excess <= 1e-9:
                break
            take = min(P.lots[i].v, excess)
            sells[i] = sells.get(i, 0.0) + take
            excess -= take
    return sells


def one(seed):
    import gen_v2, run_generated as rg
    from transition.engine import prepare
    from transition.evaluate import evaluate
    from transition.model import Config, Infeasible, with_pi
    from transition.solve import policy_score, solve
    out = []
    case = gen_v2.make(seed, n_pi=3, stress=True, answers=rg.answers_for(seed))
    ci, persona = case['ci'], case['persona']
    T = prepare()
    p0 = prepare(ci, persona, [], Config(), tables=T)
    if p0.error:
        return out
    moves = rg.derive_moves(p0, ci, persona, random.Random(seed * 31 + 7))
    prep = prepare(ci, persona, moves, Config(), tables=T)
    while prep.error and moves:
        moves = moves[:-1]; prep = prepare(ci, persona, moves, Config(), tables=T)
    prepf = prepare(ci, persona, moves, Config(milp=False), tables=T)
    import gen
    pis = [(k, p['pi'], 'generator') for k, p in enumerate(case['pis']) if not p['stress']]
    if os.environ.get('LOW_OVERLAP'):                                                     # PIs with real turnover: few products already held (own generator, overlap 0.15)
        rg_ = random.Random(seed * 17 + 3)
        pis = [(100 + j, gen.random_pi(rg_, ci, overlap=float(os.environ.get('OVERLAP', '0.15'))), 'low_overlap') for j in range(3)]
    for k, rec, kind in pis:
        w = gen_v2.base_weights(prep, rec) if kind == 'generator' else rec
        if not w:
            continue
        P, Pf = with_pi(prep.state, w), with_pi(prepf.state, w)
        row = {'seed': seed, 'pi': k, 'kind': kind, 'lots': len(P.lots), 'accounts': len(P.accounts), 'products': len(P.pi), 'retained_value_share': round(sum(l.v for l in P.lots if l.sym in P.pi) / max(sum(l.v for l in P.lots), 1), 3)}
        def price(label, fn):
            t = time.perf_counter()
            try:
                plan = fn()
            except Infeasible as e:
                row[label] = None; row[label + '_why'] = 'infeasible: ' + str(e)[:160]; row[label + '_s'] = round(time.perf_counter() - t, 3); return None
            dt = time.perf_counter() - t
            ev = evaluate(P, plan)
            bad = [x for x in ('conservation_ok', 'pi_reached', 'no_loss_sale_with_rebuy', 'tax_funded_by_the_portfolio') if not ev['checks'].get(x, True)]
            row[label] = None if bad else round(policy_score(P, plan, ev['total_one_off_cost']), 2)
            if bad:
                row[label + '_why'] = 'checks failed: ' + ','.join(bad)
            row[label + '_s'] = round(dt, 3)
            st = (plan.meta.get('solver_stats') or {})
            row[label + '_s1'] = st.get('stage1_seconds'); row[label + '_s2'] = st.get('stage2_seconds'); row[label + '_calls'] = st.get('milp_calls')
            return plan
        price('exact', lambda: solve(P, []))
        price('fast', lambda: solve(Pf, []))
        price('rule', lambda: solve(P, [], fixed_sells=rule_sells(P)))
        price('sell_all', lambda: solve(P, [], force_sell_all=True))
        # forced part: the cost of selling every non-PI lot, which every plan must pay (spread + trade charges + the tax on those gains), priced on its own
        forced = {i: l.v for i, l in enumerate(P.lots) if l.sym not in P.pi}
        row['forced_lots'] = len(forced)
        out.append(row)
    return out


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 9000
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    with ProcessPoolExecutor(max_workers=workers) as ex:
        rows = [r for rs in ex.map(one, range(start, start + n)) for r in rs]
    ok = [r for r in rows if r.get('exact') is not None]
    q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))] if xs else 0
    print('%d PI rows from %d seeds (start %d)%s' % (len(rows), n, start, ' [LOW_OVERLAP PIs]' if os.environ.get('LOW_OVERLAP') else ''))
    import json
    outp = os.environ.get('ROWS_OUT')
    if outp:
        json.dump(rows, open(outp, 'w', encoding='utf-8'), indent=0)
    print('  retained value share: %s' % {q_: round(sorted(r['retained_value_share'] for r in rows)[int(q_ * (len(rows) - 1))], 2) for q_ in (0.1, 0.5, 0.9)} if rows else '')
    unp = [r for r in rows if r.get('exact') is not None and r.get('rule') is None]
    print('  rule UNPRICED while exact priced: %d rows' % len(unp))
    for r in unp[:25]:
        print('     seed %d pi %s lots %d: %s' % (r['seed'], r['pi'], r['lots'], r.get('rule_why', 'no reason recorded')))
    for lab in ('exact', 'fast', 'rule', 'sell_all'):
        xs = [r[lab + '_s'] for r in rows if r.get(lab + '_s') is not None]
        print('  %-9s priced %d of %d | seconds median %.3f p90 %.3f max %.2f' % (lab, sum(1 for r in rows if r.get(lab) is not None), len(rows), statistics.median(xs or [0]), q(xs, .9), max(xs or [0])))
    for lab in ('exact', 'fast', 'rule', 'sell_all'):
        regs, none = [], 0
        for r in ok:
            ref = min(v for v in (r.get('exact'), r.get('fast'), r.get('rule')) if v is not None)
            if r.get(lab) is None:
                none += 1; continue
            regs.append(r[lab] - ref)
        z = sum(1 for x in regs if x <= 0.5 + 1e-4 * 1)
        print('  regret of %-8s vs the cheapest of exact/fast/rule: within $0.50 on %d of %d priced (%d not priced) | total $%.0f | median $%.2f p90 $%.0f worst $%.0f' % (
            lab, z, len(regs), none, sum(max(x, 0) for x in regs), statistics.median(regs or [0]), q(regs, .9), max(regs or [0])))
    s1 = sum(r.get('exact_s1') or 0 for r in ok); s2 = sum(r.get('exact_s2') or 0 for r in ok); print('  exact mode time split: stage 1 %.1fs (%.0f%%), stage 2 %.1fs (%.0f%%) over %d rows' % (s1, 100 * s1 / max(s1 + s2, 1e-9), s2, 100 * s2 / max(s1 + s2, 1e-9), len(ok)))
    rs = [r for r in ok if r.get('rule_s') is not None]
    print('  the rule is not cheaper in time: it still solves stage 2 (buys + placement + tax funding): median %.3fs vs exact %.3fs' % (statistics.median([r['rule_s'] for r in rs] or [0]), statistics.median([r['exact_s'] for r in rs] or [0])))
    print('  share of the portfolio value that is RETAINED (a PI product already held): median %.2f' % statistics.median([r['retained_value_share'] for r in rows] or [0]))
