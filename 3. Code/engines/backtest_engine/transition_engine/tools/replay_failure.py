"""REPLAY one stored stress failure (a row of failures.jsonl with its `request`) and print what the engine says, in full.

    python tools/replay_failure.py FAILURES.jsonl INDEX [--out DIR]

Prints (and writes DIR/replay_<index>.txt): the status, the error and its details, the engine's checks and the verification, the cost, and for the metamorphic failures
the same client in the other costume (accounts reversed, proposal scaled) with both plans' ledgers compared. Runs in exact mode, then again with a longer time limit, so a
solver-time failure shows whether it is real. For the cluster: one line per failure."""
import json
import os
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def show(o, label, lines):
    r = (o.get("results") or [{}])[0]
    err = o.get("error") or r.get("error") or {}
    lines.append("== %s: status=%s code=%s trusted=%s" % (label, r.get("status") or o.get("status"), err.get("code"), r.get("trusted")))
    if err:
        lines.append("   message: %s" % (err.get("message") or "")[:600])
        lines.append("   details: %s" % json.dumps(err.get("details"), default=str)[:1500])
    if r.get("summary"):
        lines.append("   summary: %s" % json.dumps(r["summary"], default=str)[:600])
    ver = r.get("verification")
    if ver:
        lines.append("   verification ok=%s failed=%s" % (ver.get("ok"), ver.get("failed")))
    res = r.get("result") or {}
    if res.get("checks"):
        lines.append("   checks: %s" % json.dumps(res["checks"], default=str)[:800])
    w = [x.get("message", "")[:200] for x in (r.get("warnings") or [])]
    if w:
        lines.append("   warnings: %s" % w[:6])
    return r


def brief(req, lines):
    tp = req.get("tax_profile") or {}
    lines.append("-- client: %s" % json.dumps({k: tp.get(k) for k in ("state", "filing_status", "age", "earned_income", "dependents", "social_security", "other_income")}, default=str)[:500])
    for a in req["ci"]["accounts"]:
        hs = [(h["product_ref"].get("ticker"), h["product_type"], h["market_value"], [(l["market_value"], l["basis_total"], l["acquisition_date"]) for l in h["lots"]][:4]) for h in a["holdings"]]
        lines.append("   acct %s %s value=%s other_firm=%s transferable=%s facts=%s | %s" % (a["account_id"], a["account_type"], a["value"], a["custodian_other_firm"], a["transferable_in_kind"],
                                                                                     json.dumps((a.get("account_facts") or {}).get("retirement"), default=str)[:200], json.dumps(hs, default=str)[:600]))
    lines.append("   moves: %s | annuity: %s | pi: %s" % (json.dumps(req.get("moves")), req.get("annuity"), json.dumps(req.get("pi"))[:500]))


def run_variant(G, req, label, lines, **opts):
    o = G.price(dict(req, options=dict({"mode": "exact"}, **opts)))
    r = (o.get("results") or [{}])[0]
    err = o.get("error") or r.get("error") or {}
    ch = ((r.get("result") or {}).get("checks")) or {}
    s = r.get("summary") or {}
    lines.append("   %-34s status=%-14s cost=%s tax=%s weights_cost=%s moves_cost=%s conservation_gap=%s funded=%s %s" % (
        label, r.get("status") or o.get("status"), s.get("grand_total_cost"), s.get("tax_total"), s.get("weights_cost"), s.get("moves_cost"), ch.get("conservation_gap_usd"), ch.get("tax_funded_by_the_portfolio"), err.get("code") or ""))
    return r


def probe(G, req, lines):
    """pull the failing client apart: which move, which age, which setting makes the failure appear or go"""
    import copy
    brief(req, lines)
    lines.append("-- probes")
    r = run_variant(G, req, "as sent", lines)
    led = ((r.get("result") or {}).get("ledger")) or []
    lines.append("   ledger of 'as sent': %d lines" % len(led))
    for ln in led[:80]:
        lines.append("      " + json.dumps(ln, default=str)[:230])
    plan = (r.get("result") or {}).get("plan")
    if plan:
        lines.append("   plan: %s" % json.dumps({k: v for k, v in plan.items() if k not in ("solver_stats", "fixed_point_trace", "candidate_scores")}, default=str)[:1500])
        lines.append("   fixed_point_trace (tax assumed, tax due at the plan it gave): %s" % json.dumps(plan.get("fixed_point_trace"), default=str)[:1200])
        lines.append("   candidate_scores: %s" % json.dumps(plan.get("candidate_scores"), default=str)[:1200])
    if req.get("moves"):
        run_variant(G, dict(req, moves=[]), "no moves", lines)
        for i in range(len(req["moves"])):
            m = copy.deepcopy(req["moves"])
            m[i]["fraction"] = 0.5 if m[i].get("fraction") != 0.5 else 0.25
            run_variant(G, dict(req, moves=m), "move %d fraction %s" % (i, m[i]["fraction"]), lines)
    for age in (45, 60, 65, 72):
        tp = dict(req["tax_profile"], age=age)
        run_variant(G, dict(req, tax_profile=tp), "age %d" % age, lines)
    for cfg in ({"use_outside_cash_for_tax": False}, {"use_outside_cash_for_tax": True}, {"auto_ban": False}):
        run_variant(G, req, "config %s" % cfg, lines, config=cfg)
    run_variant(G, req, "FAST", lines, mode="fast")
    run_variant(G, req, "max_accuracy", lines, mode="max_accuracy")


def row_from_seed(seed, rnd, why):
    """regenerate a client from its seed exactly as stress_worker draws it (a client drawn from nothing when STRESS_SEL is 7 or 8, else an edge-case family)"""
    import edge_universe as EU
    import random_universe as RU
    sel = int(os.environ.get("STRESS_SEL", "0"))
    case = RU.make(seed) if sel in (7, 8) else EU.make(seed, rnd)
    return {"seed": seed, "family": case["family"], "why": why, "detail": "regenerated from the seed", "request": case["request"]}


def crash_probe(req, out, tag):
    """a native crash (signal 11) kills the process, so every variant runs in its OWN process; the exit code says which variant crashes. Variants: as sent; each option removed; each config key removed; each proposal alone"""
    import copy
    import subprocess
    import tempfile
    lines = ["crash probe for %s" % tag]
    variants = [("as sent", req)]
    opts = req.get("options") or {}
    for k in opts:
        r = copy.deepcopy(req)
        r["options"] = {kk: vv for kk, vv in opts.items() if kk != k}
        variants.append(("without option %s" % k, r))
        if k == "config":
            for ck in opts[k]:
                r2 = copy.deepcopy(req)
                r2["options"]["config"] = {kk: vv for kk, vv in opts[k].items() if kk != ck}
                variants.append(("without config.%s" % ck, r2))
    r = copy.deepcopy(req)
    r["options"] = {}
    variants.append(("no options at all", r))
    for i, pi in enumerate(req.get("pis") or []):
        r = copy.deepcopy(req)
        r["pis"] = [pi]
        variants.append(("only proposal %d" % i, r))
    code = ("import json,sys,os\nsys.path[:0]=[os.path.join(os.getcwd(),'site'),os.path.join(os.getcwd(),'src'),os.getcwd()]\n"
            "from transition import gateway as G\nimport transition.solve as S\n"
            "mode=os.environ.get('SOLVER_PATCH','')\norig=S.milp\n"
            "def patched(*a,**k):\n"
            "    o=dict(k.get('options') or {})\n"
            "    if mode=='presolve_off': o['presolve']=False\n"
            "    if mode=='gap_1e-3': o['mip_rel_gap']=1e-3\n"
            "    if mode=='no_time_limit': o.pop('time_limit',None)\n"
            "    if mode=='disp_off_node_limit': o['node_limit']=100000\n"
            "    return orig(*a,**dict(k,options=o))\n"
            "S.milp=patched\n"
            "o=G.price(json.load(open(sys.argv[1])))\nr=(o.get('results') or [{}])[0]\nprint('PRICED', r.get('status'), (o.get('error') or r.get('error') or {}).get('code'))\n")
    for patch in ("presolve_off", "gap_1e-3", "no_time_limit"):                                  # does a solver setting avoid the crash? (the patch changes only the options handed to HiGHS)
        variants.append(("SOLVER PATCH " + patch, req))
    lines.append("options sent: %s" % json.dumps(opts, default=str)[:600])
    os.makedirs(out, exist_ok=True)
    json.dump(req, open(os.path.join(out, "request_%s.json" % tag), "w"))                      # the whole request, to read the client and the proposals offline
    for label, rq in variants:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(rq, f)
        try:
            env = dict(os.environ, SOLVER_PATCH=label.replace("SOLVER PATCH ", "") if label.startswith("SOLVER PATCH ") else "")
            p = subprocess.run([sys.executable, "-X", "faulthandler", "-c", code, f.name], capture_output=True, text=True, timeout=240, cwd=os.getcwd(), env=env)
            lines.append("   %-34s exit %s %s" % (label, p.returncode, (p.stdout.strip() or p.stderr.strip()[-150:])[:150]))
            if p.returncode not in (0, None) and label in ("as sent", "no options at all") and "STACK" not in "".join(lines[-3:]):
                head = p.stderr.strip().split("Extension modules:")[0]                                  # the Python stack comes BEFORE the list of loaded extension modules
                lines.append("      STACK AT THE CRASH (faulthandler): " + head[:1800].replace("\n", " | "))
        except subprocess.TimeoutExpired:
            lines.append("   %-34s TIMEOUT 240 s" % label)
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "crash_%s.txt" % tag), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def main():
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "."
    if "--crashprobe" in sys.argv:
        seed = int(sys.argv[sys.argv.index("--seed") + 1])
        rnd = int(sys.argv[sys.argv.index("--round") + 1]) if "--round" in sys.argv else 1
        crash_probe(row_from_seed(seed, rnd, "crash")["request"], out, str(seed))
        return
    if "--seed" in sys.argv:
        seed = int(sys.argv[sys.argv.index("--seed") + 1])
        rnd = int(sys.argv[sys.argv.index("--round") + 1]) if "--round" in sys.argv else 1
        why = sys.argv[sys.argv.index("--why") + 1] if "--why" in sys.argv else "seed"
        row = row_from_seed(seed, rnd, why)
        idx = seed
    else:
        rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
        idx = int(sys.argv[2])
        row = rows[idx]
    from transition import gateway as G
    lines = ["seed %s family %s why %s detail %s" % (row.get("seed"), row.get("family"), row.get("why"), row.get("detail"))]
    req = row["request"]
    print("replaying seed %s (%s): the engine call starts now" % (row.get("seed"), row.get("family")), flush=True)
    t = time.time()
    o = G.price(dict(req, options={"mode": "exact"}))
    lines.append("exact took %.1f s" % (time.time() - t))
    r = show(o, "exact", lines)
    s_ = r.get("summary") or {}
    lines.append("   time_limited=%s | n_flags=%s | solver_stats=%s" % (s_.get("time_limited"), s_.get("n_flags"), json.dumps(((r.get("result") or {}).get("plan") or {}).get("solver_stats") or ((r.get("result") or {}).get("solver_stats")), default=str)[:500]))
    for w in (r.get("warnings") or [])[:8]:
        lines.append("   warning: %s %s" % (w.get("code"), (w.get("message") or "")[:200]))
    pl_ = ((r.get("result") or {}).get("plan")) or {}
    if pl_:                                                              # D154: the plan's own tax book: what it set aside, what the exact tax was, how the fixed point went
        lines.append("   PLAN funding=%s | tax_residual=%s | candidate=%s | polished=%s | polish_error=%s | pretax_dist=%s" % (json.dumps(pl_.get("funding"), default=str)[:500], pl_.get("tax_residual"), pl_.get("candidate"), pl_.get("polished"), pl_.get("polish_error"), pl_.get("pretax_distribution")))
        lines.append("   PLAN fixed_point_trace: %s" % json.dumps(((r.get("result") or {}).get("plan") or {}).get("fixed_point_trace"), default=str)[:900])
        lines.append("   PLAN n sells %s, n buys %s, tax lines: %s" % (len(pl_.get("sells") or {}), len(pl_.get("buys") or {}), json.dumps({k: v for k, v in ((r.get("summary") or {}).get("cost_by_category") or {}).items() if k.startswith("tax")}, default=str)))
    if row.get("why", "").startswith("not_ok:solver_timeout") or (o.get("results") or [{}])[0].get("status") != "ok":
        t = time.time()
        o2 = G.price(dict(req, options={"mode": "exact", "config": {"time_budget": 60.0, "time_limit": 60.0}}))
        lines.append("exact with 60 s limits took %.1f s" % (time.time() - t))
        show(o2, "exact, long limits", lines)
    if r.get("status") == "ok" and r.get("trusted") is False and r.get("result") is not None:        # the failing checks of the independent verification, with their rows (which account, which difference)
        try:
            from transition.engine import prepare
            from transition.model import Config
            from transition import verify as VF
            persona_, e_, s_ = G._resolve_persona(req, req["ci"], [])
            prep_ = prepare(req["ci"], persona_, req.get("moves") or [], Config(validate_intake=False), tables=G._tables())
            v_ = VF.verify(prep_, {"weights": r["input_weights"]}, r["result"], annuity=req.get("annuity"))
            for c_ in v_["checks"]:
                if not c_["ok"]:
                    lines.append("-- FAILED CHECK %s %s: %s" % (c_["id"], c_["title"], json.dumps({k: c_[k] for k in c_ if k not in ("title", "id")}, default=str)[:2600]))
        except Exception as ex_:
            lines.append("-- could not re-run the verification: %s: %s" % (type(ex_).__name__, str(ex_)[:200]))
    if row.get("why") == "untrusted" or r.get("trusted") is False:
        lines.append("-- the verification disagreed: full verification block follows")
        lines.append(json.dumps(r.get("verification"), default=str)[:3500])
    if row.get("why") == "metamorphic" and r.get("status") == "ok":
        ci = dict(req["ci"])
        ci["accounts"] = list(reversed(ci["accounts"]))
        o3 = G.price(dict(req, ci=ci, options={"mode": "exact"}))
        r3 = show(o3, "accounts reversed", lines)
        o4 = G.price(dict(req, ci=ci, options={"mode": "exact", "config": {"time_budget": 60.0, "time_limit": 60.0}}))
        r4 = show(o4, "accounts reversed, long limits", lines)
        pw = (req.get("pi") or {}).get("weights")
        if isinstance(pw, dict) and pw and not (req["pi"].get("cash_weight")):
            for k in (100.0, 250000.0):
                ok_ = G.price(dict(req, pi={"weights": {t: v * k for t, v in pw.items()}}, options={"mode": "exact"}))
                rk = show(ok_, "proposal scaled x%g" % k, lines)
        o5 = G.price(dict(req, options={"mode": "max_accuracy"}))
        show(o5, "original, max_accuracy", lines)
        o6 = G.price(dict(req, ci=ci, options={"mode": "max_accuracy"}))
        show(o6, "reversed, max_accuracy", lines)
        for tag, rr in (("original", r), ("reversed", r3)):
            led = (rr.get("result") or {}).get("ledger") or []
            lines.append("-- ledger %s: %d lines" % (tag, len(led)))
            for ln in led[:60]:
                lines.append("   " + json.dumps(ln, default=str)[:240])
    if "--probe" in sys.argv:
        probe(G, req, lines)
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "replay_%d.txt" % idx), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines)[:3000])


if __name__ == "__main__":
    main()
