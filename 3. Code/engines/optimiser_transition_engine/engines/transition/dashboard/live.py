"""LIVE run for the dashboard: generate a NEW random client (generator  /, a seed nobody has seen), price its PIs with the real engine while streaming every stage of the pipeline
(the stages of the architecture page), then AUDIT each result on screen so it can be judged while it runs, not only after the fact:

  checks       the evaluator's own checks (conservation to the cent, PI reached, no negative holding, no loss sale with rebuy, tax paid from the portfolio)
  independent  the non-tax cost lines (spread, trade charges) re-computed from the raw cost CSV, not through the engine's CostBook
  oracle       K random feasible sell sets priced by the same evaluator: the engine's plan must be at or below every one (no plan beats the minimum)
  fast         the same PI in FAST mode (LP relaxation, then exact repricing): time and cost against exact
  repeat       the same call again: the cost to the cent (the solver is not bit-for-bit repeatable, so a difference is shown, not hidden)

Events are plain dicts: {"i", "ms", "kind", "stage", "pi", "data"}; the server hands them out by index."""
import csv
import json
import os
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    if p not in sys.path:
        sys.path.insert(0, p)

RAW = {}


def raw_costs():
    if not RAW:
        with open(os.path.join(ENGINE, "reference", "costs", "COST_TABLE_BY_PRODUCT.csv"), encoding="utf-8") as f:
            for r in csv.DictReader(f):
                RAW[r["product_id"]] = r
    return RAW


class Run:
    def __init__(self, rid, params):
        self.id, self.params = rid, params
        self.events, self.lock = [], threading.Lock()
        self.t0 = time.perf_counter()
        self.done = False

    def add(self, kind, stage=None, pi=None, **data):
        with self.lock:
            self.events.append({"i": len(self.events), "ms": round((time.perf_counter() - self.t0) * 1000), "kind": kind, "stage": stage, "pi": pi, "data": data})

    def since(self, i):
        with self.lock:
            return list(self.events[i:]), self.done


def summarize(r, P=None):
    if r["status"] != "ok":
        return {"status": r["status"], "reason": (r.get("infeasible_reason") or "")[:300]}
    cats = {}
    for k, v in (r.get("by_category") or {}).items():
        cats[k] = cats.get(k, 0.0) + v
    for x in (r.get("moves") or {}).get("ledger", []):
        cats[x["category"]] = cats.get(x["category"], 0.0) + x["amount_usd"]
    pl = r["plan"]
    return {"status": "ok", "grand_total_cost": round(r["grand_total_cost"], 2), "weights_stage_cost": round(r["total_one_off_cost"], 2), "moves_cost": round(r["moves_cost"], 2),
            "cost_pct_of_base": round(100 * r["cost_pct_of_base"], 4), "net_value_after_costs": round(r["net_value_after_costs"], 2), "categories": {k: round(v, 2) for k, v in cats.items() if abs(v) > 0.005},
            "checks": {k: v for k, v in r["checks"].items() if isinstance(v, bool)}, "n_flags": len(r.get("flags") or []), "flags": [f[:180] for f in (r.get("flags") or [])[:10]],
            "sells": sorted(({"lot": k, "usd": round(v, 2)} for k, v in (pl.get("sells") or {}).items()), key=lambda x: -x["usd"])[:12],
            "buys": sorted(({"cell": k, "usd": round(v, 2)} for k, v in (pl.get("buys") or {}).items()), key=lambda x: -x["usd"])[:12],
            "tax_paid_from": {k: round(v, 2) for k, v in ((pl.get("funding") or {}).get("accounts") or {}).items() if v > 0.005}, "pretax_distribution": round(pl.get("pretax_distribution") or 0.0, 2),
            "polished": bool(pl.get("polished")), "time_limit_hits": ((pl.get("solver_stats") or {}).get("time_limit_hits", 0)), "candidate": pl.get("candidate"),
            "dollars_by_product": sorted(({"product": k, "usd": round(v, 2)} for k, v in (r.get("dollars_by_product") or {}).items()), key=lambda x: -x["usd"])[:10],
            "moves_applied": [m.get("type") for m in ((r.get("moves") or {}).get("applied") or []) if m.get("type") != "keep"], "seconds": r.get("seconds")}


def independent_reprice(P, plan_sells, plan_buys, by_category):
    """spread and trade charges from the RAW cost CSV for the plan in the result dict (lot id -> $, 'account/product' -> $)"""
    raw = raw_costs()
    lots = {l.lid: l for l in P.lots}
    accts = {a.aid: i for i, a in enumerate(P.accounts)}

    def half(t):
        v = raw[t]["spread_full_percent_base"]
        return float(v) / 100.0 / 2.0 if v else 0.0

    spread = charge = 0.0
    sold = {}
    for lid, s in plan_sells.items():
        l = lots.get(lid)
        if l is None or l.sym == "CASH":
            continue
        spread += s * half(l.sym)
        sold[(l.acct, l.sym)] = sold.get((l.acct, l.sym), 0.0) + s
    charge += sum(float(raw[sym]["sam_trade_charge_usd_base"]) for (a, sym), v in sold.items() if v > 0)
    for cell, v in plan_buys.items():
        aid, sym = cell.split("/", 1)
        if sym == "CASH" or v <= 0:
            continue
        spread += v * half(sym)
        charge += float(raw[sym]["sam_trade_charge_usd_base"])
    return {"spread_independent": round(spread, 4), "spread_engine": round(by_category.get("spread", 0.0), 4), "charge_independent": round(charge, 4), "charge_engine": round(by_category.get("trade_charge", 0.0), 4),
            "ok": abs(spread - by_category.get("spread", 0.0)) <= 0.02 and abs(charge - by_category.get("trade_charge", 0.0)) <= 0.02}


def _rule_sells(P, rng, slack):
    """a feasible-by-construction family: every non-PI lot sold, an overweight product's excess (plus `slack` of the portfolio, to pay costs and tax) sold in a RANDOM lot order"""
    V = sum(l.v for l in P.lots) - P.outflow_total                  # the weights apply to what is left after an annuity premium has left the portfolio
    sells = {i: l.v for i, l in enumerate(P.lots) if l.sym not in P.pi}
    have = {}
    for l in P.lots:
        have[l.sym] = have.get(l.sym, 0.0) + l.v
    for j in P.pi:
        excess = have.get(j, 0.0) - P.pi[j] * V + slack * V * rng.random()
        if excess <= 0:
            continue
        idx = [i for i, l in enumerate(P.lots) if l.sym == j]
        rng.shuffle(idx)
        for i in idx:
            if excess <= 1e-9:
                break
            take = min(P.lots[i].v, excess)
            sells[i] = sells.get(i, 0.0) + take
            excess -= take
    return sells


def _perturbed(P, result, rng):
    """the engine's own sells with a few lots sold more or less (+-50%): the hardest alternatives, right next to the engine's plan"""
    by_lid = {l.lid: i for i, l in enumerate(P.lots)}
    sells = {by_lid[k]: v for k, v in result["plan"]["sells"].items() if k in by_lid}
    for i, l in enumerate(P.lots):
        if l.sym not in P.pi:
            sells[i] = l.v
    keys = [i for i in range(len(P.lots)) if P.lots[i].sym in P.pi]
    rng.shuffle(keys)
    for i in keys[: rng.randint(1, 3)]:
        sells[i] = min(P.lots[i].v, max(0.0, sells.get(i, 0.0) * rng.uniform(0.5, 1.5) + (P.lots[i].v * rng.choice([0.0, 0.05, 0.2]))))
    return sells


def oracle(prep, w, result, rng, k=12, annuity=None):
    """alternative sell sets priced by the SAME evaluator (buys re-solved exactly with the sells fixed): random sets, rule-based sets in a random lot order, perturbations of the engine's own plan and the
    always-feasible 'sell everything and rebuy'. Compared on the solver's objective: the engine's plan must be at or below every feasible one"""
    from transition.evaluate import evaluate
    from transition.model import Infeasible, with_pi
    from transition.solve import policy_score, solve
    import dataclasses
    from transition.engine import _resolve_exit, _state_for
    from transition.model import with_fractions
    surr, ann_flags, fracs = _resolve_exit(prep, annuity, None)                  # the alternatives are priced in the SAME annuity branch as the answer
    P = with_fractions(with_pi(_state_for(prep, prep.cfg.scenario, True) if surr else prep.state, w), fracs)
    ann_flags = (list(ann_flags) + [False] * len(P.annuities))[: len(P.annuities)]
    P = dataclasses.replace(P, cfg=dataclasses.replace(P.cfg, progress=None))                # the audit solves must not replay the stage events
    price = prep.cfg.roth_last_price
    roth = {a.aid for a in P.accounts if a.bucket == "tax_free"}
    funding = (result["plan"].get("funding") or {}).get("accounts", {})
    mine = result["total_one_off_cost"] + price * sum(v for a, v in funding.items() if a in roth)
    tried, beaten, worst, alts, fam = 0, 0, 0.0, [], {"random": 0, "rule": 0, "perturbed": 0, "sell_all": 0}
    winner = {}

    def price_alt(sells, family, force_all=False):
        nonlocal tried, beaten, worst, winner
        try:
            alt = solve(P, ann_flags, force_sell_all=True) if force_all else solve(P, ann_flags, fixed_sells=sells)
        except Infeasible:
            return
        ev = evaluate(P, alt)
        if not all(ev["checks"].get(x, True) for x in ("conservation_ok", "pi_reached", "no_loss_sale_with_rebuy", "tax_funded_by_the_portfolio")):
            return
        tried += 1
        fam[family] += 1
        sc = policy_score(P, alt, ev["total_one_off_cost"])
        alts.append(round(sc, 2))
        if mine - sc > 1.0 + 1e-4 * abs(mine):
            beaten += 1
            if mine - sc > worst:
                winner = {"family": family, "alt_objective": round(sc, 2), "candidate_scores": [list(x) for x in (alt.meta.get("candidate_scores") or [])][:4], "n_sells": len(alt.sells), "sold": round(sum(alt.sells.values()), 2), "sells": {P.lots[i].lid: round(v, 2) for i, v in alt.sells.items()}, "buys": {"%s/%s" % (P.accounts[a].aid, sy): round(v, 2) for (a, sy), v in alt.buys.items()}}
            worst = max(worst, mine - sc)
    price_alt(None, "sell_all", force_all=True)
    attempts = 0
    while tried < k + 1 and attempts < 4 * k:
        attempts += 1
        kind = attempts % 3
        if kind == 1:
            price_alt(_perturbed(P, result, rng), "perturbed")
        elif kind == 2:
            price_alt(_rule_sells(P, rng, rng.choice([0.0, 0.002, 0.01, 0.03])), "rule")
        else:
            sells = {}
            for i, l in enumerate(P.lots):
                if l.sym not in P.pi:
                    sells[i] = l.v
                elif rng.random() < 0.35:
                    sells[i] = l.v * rng.choice([0.2, 0.5, 1.0])
            price_alt(sells, "random")
    return {"tried": tried, "beaten": beaten, "worst_gap": round(worst, 2), "engine_objective": round(mine, 2), "random_plan_objectives": sorted(alts)[:8], "families": fam, "winner": winner, "ok": beaten == 0 and tried > 0,
            "inconclusive": tried == 0}


def execute(run, params):
    """the whole live run; never raises (an error becomes an event)"""
    try:
        _execute(run, params)
    except Exception as e:
        run.add("error", "run", message="%s: %s" % (type(e).__name__, str(e)[:300]))
    finally:
        run.done = True
        run.add("done", "run")


def _execute(run, params):
    from dashboard import cases, liverun, runner
    from transition.engine import prepare
    from transition.model import Config
    if params.get("case_id"):
        return liverun.execute_case(run, params)
    seed = int(params.get("seed") or random.SystemRandom().randrange(1_000_000, 9_000_000))
    rng = random.Random(seed * 104729 + 17)                                # EVERYTHING below derives from the seed, so any run can be replayed exactly
    version = params.get("version") or rng.choice(["2.1", "2.1", "2.1", "2.0"])
    os.environ["LPL_GEN_VERSION"] = version
    import gen_v2
    import run_generated as rg
    T = runner.tables()
    n_pi = max(1, min(int(params.get("n_pi") or 4), 8))
    mode = params.get("mode", "exact")
    run.add("stage", "generate", message="generating a new random client", seed=seed, version=version)
    t = time.perf_counter()
    pick = rng.random() < 0.6
    answers = {} if params.get("answers") == "none" else rg.answers_for(seed) if (params.get("answers") == "edge" or pick) else {}
    case = gen_v2.make(seed, n_pi=n_pi, stress=True, answers=answers, cache=False)
    ci, persona = case["ci"], case["persona"]
    run.add("client", "client", source="random", seed=seed, version=version, generate_seconds=round(time.perf_counter() - t, 2), **liverun.describe_client(ci, persona))
    jobs = []
    for k, p in enumerate(case["pis"]):
        mv, unmapped = cases.moves_from_actions(ci, p["actions"], T.catalog)
        jobs.append({"label": "%s%s" % ((p["actions"] or {}).get("style") or "generated proposal", " (stress test)" if p.get("stress") else ""), "pi": p["pi"], "weights": None, "moves": mv, "unmapped": unmapped, "kind": "generator"})
    base_prep = prepare(ci, persona, [], Config(), tables=T)
    if base_prep.error:
        run.add("result", "intake", pi=None, status="not_priced", reason=str(base_prep.error.get("infeasible_reason"))[:400])
        return
    have = {}
    for l in base_prep.state.lots:
        have[l.sym] = have.get(l.sym, 0.0) + l.v
    if have:                                                               # one extra proposal built from this client's own holdings: how much is kept is drawn continuously at random
        w, params_ = runner.matrix_weights(dict(have), rng, rng.random(), rng.choice(["as_is", "overweight", "underweight", "mixed"]), rng.choice([0, 1, 2, 4, 6]), rng.choice([0.0, 0.05, 0.1, 0.3]), runner.universe())
        jobs.append({"label": "a random proposal built from the client's own holdings", "pi": None, "weights": {"weights": w}, "moves": runner.derive_matrix_moves(base_prep, ci, persona, rng) if rng.random() < 0.5 else [], "unmapped": [], "kind": "random"})
    opts = {"mode": mode, "audit": bool(params.get("audit", True)), "bands": bool(params.get("bands", False)), "max_accuracy": bool(params.get("max_accuracy")), "deep_compare": bool(params.get("deep_compare"))}
    summary = {"n": 0, "ok": 0, "seconds": 0.0, "audit_ok": 0, "audit_n": 0}
    for idx, job in enumerate(jobs):
        res = liverun.price_one(run, idx, ci, persona, job, T, opts, seed)
        summary["n"] += 1
        summary["ok"] += int(res["status"] == "ok")
        summary["seconds"] += res.get("seconds") or 0.0
        if res["status"] == "ok":
            summary["audit_n"] += 1
            summary["audit_ok"] += int(res["ok"])
    if params.get("grid") and have:                                         # the architecture's "many weight vectors": one prepare, then a grid priced all-exact and the fast way (FAST for the grid, exact for the shortlist)
        from transition.engine import cost_many
        run.add("stage", "grid.start", n=int(params.get("grid_n") or 12))
        gprep = prepare(ci, persona, [], Config(), tables=T)
        grid = []
        for _ in range(int(params.get("grid_n") or 12)):
            wg, _p = runner.matrix_weights(dict(have), rng, rng.random(), rng.choice(["as_is", "overweight", "underweight", "mixed"]), rng.choice([0, 1, 2, 4, 6, 10]), rng.choice([0.0, 0.05, 0.1]), runner.universe())
            grid.append({"weights": wg})
        tg = time.perf_counter()
        ex = [cost(gprep, pi, bands=False) for pi in grid]
        t_ex = time.perf_counter() - tg
        tg = time.perf_counter()
        cm, stg = cost_many(gprep, grid, shortlist=3)
        t_cm = time.perf_counter() - tg
        ok_e = [r["grand_total_cost"] for r in ex if r["status"] == "ok"]
        ok_c = [r["grand_total_cost"] for r in cm if r["status"] == "ok"]
        run.add("grid", "grid", n=len(grid), exact_seconds=round(t_ex, 2), cost_many_seconds=round(t_cm, 2), fast_phase_seconds=stg["seconds_fast"], exact_phase_seconds=stg["seconds_exact"], n_exact=stg["n_exact"],
                best_exact=round(min(ok_e), 2) if ok_e else None, best_cost_many=round(min(ok_c), 2) if ok_c else None, same_best=bool(ok_e and ok_c and abs(min(ok_e) - min(ok_c)) <= 1.0),
                per_pi_exact_ms=round(1000 * t_ex / len(grid)), per_pi_cost_many_ms=round(1000 * t_cm / len(grid)), n_priced=len(ok_e))
    run.add("summary", "run", **summary, wall_seconds=round(time.perf_counter() - run.t0, 2))


class StdoutRun(Run):
    """the run inside the CHILD process: every event is printed as one JSON line the moment it happens"""

    def add(self, kind, stage=None, pi=None, **data):
        ev = {"kind": kind, "stage": stage, "pi": pi, "data": data, "ms": round((time.perf_counter() - self.t0) * 1000)}
        print(json.dumps(ev, default=str), flush=True)


RUNS = {}
LOCK = threading.Lock()


def _pump(run, params, timeout=900):
    """parent side: start the child, copy its events into `run`, and turn a death or a hang into an error event"""
    import subprocess
    proc = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "--run", json.dumps(params)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    killer = threading.Timer(timeout, proc.kill)
    killer.start()
    saw_done = False
    try:
        for line in proc.stdout:
            if not line.startswith("{"):
                continue
            ev = json.loads(line)
            with run.lock:
                ev["i"] = len(run.events)
                run.events.append(ev)
            saw_done = saw_done or ev["kind"] == "done"
        proc.wait()
    finally:
        killer.cancel()
    if not saw_done:
        run.add("error", "run", message="the engine process ended unexpectedly (code %s): %s" % (proc.returncode, (proc.stderr.read() or "").strip()[-250:]))
        run.add("done", "run")
    run.done = True


def start(params):
    """-> run id, or None when a run is already in progress (one at a time: memory). The run executes in a CHILD process: a crash or a hang of the native solver cannot take the dashboard down."""
    with LOCK:
        if any(not r.done for r in RUNS.values()):
            return None
        rid = "run%d" % int(time.time() * 1000)
        run = Run(rid, params)
        RUNS[rid] = run
        for old in sorted(RUNS)[:-5]:
            RUNS.pop(old, None)
    threading.Thread(target=_pump, args=(run, params), daemon=True).start()
    return rid


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--run":
        r = StdoutRun("child", {})
        execute(r, json.loads(sys.argv[2]))
