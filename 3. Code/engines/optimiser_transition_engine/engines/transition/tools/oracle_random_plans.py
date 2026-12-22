"""Where does the engine lose to a random plan?  python tools/oracle_random_plans.py [N_SEEDS=10] [START=7000] [PLANS_PER_PI=8]
For generated cases, prices the engine's plan and PLANS_PER_PI random feasible sell sets (buys re-solved exactly with the sells fixed, same evaluator) and prints every case where the engine
is NOT the cheapest, with its candidate scores, so the cause (stage-1 proposer, tax non-convexity, time limit) can be read off. Also the exact-mode vs FAST comparison."""
import os, random, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'src')); sys.path.insert(0, os.path.join(HERE, '..', 'tests'))
import gen_v2, run_generated as rg
from transition.engine import prepare
from transition.evaluate import evaluate
from transition.model import Config, Infeasible, with_pi
from transition.solve import policy_score, solve

n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
start = int(sys.argv[2]) if len(sys.argv) > 2 else 7000
K = int(sys.argv[3]) if len(sys.argv) > 3 else 8
T = prepare()
rows = beaten = 0
for seed in range(start, start + n):
    case = gen_v2.make(seed, n_pi=3, stress=True, answers=rg.answers_for(seed))
    ci, persona = case['ci'], case['persona']
    p0 = prepare(ci, persona, [], Config(), tables=T)
    if p0.error:
        continue
    moves = rg.derive_moves(p0, ci, persona, random.Random(seed * 31 + 7))
    prep = prepare(ci, persona, moves, Config(), tables=T)
    while prep.error and moves:
        moves = moves[:-1]; prep = prepare(ci, persona, moves, Config(), tables=T)
    for k, p in enumerate(case['pis'][:2]):
        w = gen_v2.base_weights(prep, p['pi'])
        if not w:
            continue
        P = with_pi(prep.state, w)
        t = time.time()
        try:
            best = solve(P, [])
        except Infeasible:
            continue
        tb = time.time() - t
        bc = policy_score(P, best, evaluate(P, best)['total_one_off_cost'])
        rgn = random.Random(seed * 13 + k)
        worst = (0, None)
        for _ in range(K):
            sells = {}
            for i, l in enumerate(P.lots):
                if l.sym not in P.pi:
                    sells[i] = l.v
                elif rgn.random() < 0.35:
                    sells[i] = l.v * rgn.choice([0.2, 0.5, 1.0])
            try:
                alt = solve(P, [], fixed_sells=sells)
            except Infeasible:
                continue
            ev = evaluate(P, alt)
            rows += 1
            alt_score = policy_score(P, alt, ev['total_one_off_cost'])
            gap = bc - alt_score
            if gap > worst[0]:
                worst = (gap, alt_score)
        if worst[0] > 1.0 + 1e-4 * abs(bc):
            beaten += 1
            print('seed %d pi %d: engine %.2f, a random plan %.2f (engine worse by %.2f); %.1fs; products %d lots %d accounts %d; candidates %s; moves %s' % (
                seed, k, bc, worst[1], worst[0], tb, len(w['weights']), len(P.lots), len(P.accounts), best.meta['candidate_scores'], [m['type'] for m in moves]))
print('random plans priced: %d; cases where the engine was beaten: %d' % (rows, beaten))
