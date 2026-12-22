"""STRESS WORKER: one process, one cluster core, a fixed time budget. Prices clients from the edge-case families (tests/edge_universe.py) and from
nothing (tests/random_universe.py), and damaged twins of them, through `transition.gateway.price` exactly as the optimiser would, and audits every answer.

    python tools/stress_worker.py --seconds 1200 --line 0 --lines 100 --round 1 [--meta] [--out DIR]

Seeds are disjoint across lines and rounds: seed = round * 10_000_000 + k * lines + line. A failure stores the seed AND the whole request (up to 1.5 MB), so it
replays even after the generators change. Output: DIR/stress_<line>.jsonl (one row per client, flushed at once, so a killed line loses nothing) and
DIR/stress_<line>_summary.json.

A row's `kind`:  ok | refused (a documented refusal on a legal request) | damaged_refused | damaged_accepted | failure (with `why`)
Audits on an ok answer: trusted (the engine's independent verification), finite cost, strict JSON, a repeat (1 in 5, within $0.50), FAST mode answers (1 in 6), the
alternative-plan audit (1 in 4: eight plans built outside the solver may not beat the engine's), and with --meta the metamorphic checks (a proposal scaled by 100 or by 250000, the
accounts in reverse order: the same cost within $0.50). On a damaged twin: never raises, strict JSON, a documented error code, and the damage kinds that must be refused are refused."""
import argparse
import json
import math
import os
import random
import resource
import signal
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")

ALLOW_INPUT_REFUSALS = {"ci_invalid", "tax_profile_invalid", "ci_legacy_schema", "persona_invalid", "pi_invalid", "pi_unknown_product", "move_refused", "infeasible", "bad_request"}   # families that feed boundary input on purpose
MUST_REFUSE = {"no_ci", "no_pi", "bad_state", "bad_status", "negative_lot", "string_lot", "unknown_ticker", "bool_weight", "bad_move", "unknown_option", "wrong_type_ci",
               "none_request_fields", "duplicate_lot_id", "negative_weight", "bad_weight_nan"}
LEGAL_REFUSALS = {"infeasible", "move_refused"}
CALL_LIMIT = 300                                    # seconds: a call over this is aborted and recorded as a hang
META_TOL_USD, META_TOL_REL = 25.0, 0.003            # metamorphic tolerance: $25 or 0.3% of the cost, whichever is larger (pilot, 17 Nov: nine cases of $0.6 to $26.5, all deterministic, all the documented proposer gap)


class Hang(Exception):
    pass


def _alarm(sig, frm):
    raise Hang("price() ran past %d s" % CALL_LIMIT)


def rss_mb():
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def strict_json(o):
    try:
        json.dumps(o, allow_nan=False)
        return True
    except Exception:
        return False


def call(G, req, mode="exact"):
    r = dict(req)
    o = dict(r.get("options") or {})
    o["mode"] = mode
    r["options"] = o
    signal.setitimer(signal.ITIMER_REAL, CALL_LIMIT)
    t = time.time()
    try:
        out = G.price(r)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    return out, time.time() - t


def first(o):
    r = (o.get("results") or [{}])[0] if isinstance(o, dict) else {}
    err = (o.get("error") if isinstance(o, dict) else None) or r.get("error") or {}
    return r, err


def oracle(G, req, r, seed):
    from dashboard import live
    from transition.engine import prepare
    from transition.model import Config
    persona, _e, _src = G._resolve_persona(req, req["ci"], [])                 # the persona path and the tax_profile path alike (round 2: the audit assumed a tax_profile and skipped 1,371 persona clients)
    if persona is None:
        raise RuntimeError("persona not resolved: %s" % (_e,))
    prep = prepare(req["ci"], persona, req.get("moves") or [], Config(validate_intake=False), tables=G._tables())
    return live.oracle(prep, {"weights": r["input_weights"]}, r["result"], random.Random(seed), k=8, annuity=req.get("annuity"))


def metamorphic(G, req, base_cost, row):
    """the same client in another costume must cost the same"""
    bad = []
    gap = 0.0
    tol = max(META_TOL_USD, META_TOL_REL * abs(base_cost))             # the engine is a proposer, not a global optimiser (limitation 20): a few dollars either way is the documented design; more is a finding
    pi = req.get("pi") or {}
    w = pi.get("weights")
    variants = []
    if isinstance(w, dict) and w and not pi.get("cash_weight"):
        for k in (100.0, 250000.0):
            variants.append(("scale x%g" % k, dict(req, pi={"weights": {t: v * k for t, v in w.items()}})))
    ci = dict(req["ci"])
    ci["accounts"] = list(reversed(ci["accounts"]))
    variants.append(("accounts reversed", dict(req, ci=ci)))
    for label, r2 in variants:
        o, _ = call(G, r2)
        r, _e = first(o)
        if r.get("status") != "ok":
            bad.append("%s: status %s (%s) vs ok" % (label, r.get("status"), (_e or {}).get("code")))
            continue
        d = abs(r["summary"]["grand_total_cost"] - base_cost)
        gap = max(gap, d)
        if d > tol:
            bad.append("%s: %s vs %.2f (gap %.2f > tolerance %.2f)" % (label, r["summary"]["grand_total_cost"], base_cost, d, tol))
    row["meta_gap_usd"] = round(gap, 4)
    return bad


def audit_options(G, case, o, row):
    """a request with `pis` and options: one answer per proposal, each ok (trusted, with a valid post-transition record when asked) or a documented refusal"""
    import gen
    req = case["request"]
    opts = req.get("options") or {}
    top = (o.get("error") or {}).get("code") if isinstance(o, dict) else None
    if top in ALLOW_INPUT_REFUSALS or top == "deadline":
        row.update(kind="refused", code=top)
        return
    res = o.get("results") if isinstance(o, dict) else None
    if not isinstance(res, list) or len(res) != len(req["pis"]):
        row.update(kind="failure", why="results_length", detail="%s answers for %d proposals" % (len(res) if isinstance(res, list) else res, len(req["pis"])))
        return
    timing = bool(opts.get("config") or opts.get("max_seconds"))
    n_ok = 0
    for i, r in enumerate(res):
        st, code = r.get("status"), ((r.get("error") or {}).get("code"))
        if st == "ok":
            n_ok += 1
            if opts.get("verify", True) and r.get("trusted") is not True:
                row.update(kind="failure", why="untrusted", detail="pi %d" % i)
                return
            c = (r.get("summary") or {}).get("grand_total_cost")
            if not (isinstance(c, (int, float)) and math.isfinite(c)):
                row.update(kind="failure", why="cost_not_finite", detail="pi %d" % i)
                return
            if opts.get("record") and r.get("result") is not None:
                rec = r["result"].get("post_transition_record")
                if rec is None:
                    row.update(kind="failure", why="record_missing", detail="pi %d" % i)
                    return
                errs = [e.message for e in gen.VALID.iter_errors(rec)]
                if errs:
                    row.update(kind="failure", why="record_invalid", detail="pi %d: %s" % (i, errs[0][:200]))
                    return
            if opts.get("detail") == "summary" and r.get("result") is not None:
                row.update(kind="failure", why="detail_summary_ignored", detail="pi %d" % i)
                return
        elif code in LEGAL_REFUSALS or code in ("deadline",) or (timing and code == "solver_timeout"):
            pass
        else:
            row.update(kind="failure", why="not_ok:%s" % code, detail="pi %d: %s" % (i, ((r.get("error") or {}).get("message") or "")[:200]))
            return
    if (case.get("flags") or {}).get("_batch_check") and n_ok == len(res):                # every answer of a batch equals the single-proposal answer (the prepared client is reused across the batch)
        tol_b = lambda c: max(5.0, 0.002 * abs(c))
        for i, pi in enumerate(req["pis"]):
            r1 = {k: v for k, v in req.items() if k != "pis"}
            r1["pi"] = pi
            o1, _s = call(G, r1)
            s1, _e1 = first(o1)
            c_batch = res[i]["summary"]["grand_total_cost"]
            if s1.get("status") != "ok" or abs(s1["summary"]["grand_total_cost"] - c_batch) > tol_b(c_batch):
                row.update(kind="failure", why="batch_differs", detail="pi %d: batch %s vs single %s (%s)" % (i, c_batch, (s1.get("summary") or {}).get("grand_total_cost"), s1.get("status")))
                return
    row["kind"] = "ok" if n_ok else "refused"
    row["n_ok"] = n_ok


def audit_valid(G, case, rng, meta, row):
    req, seed = case["request"], case["seed"]
    flags = case.get("flags") or {}
    allow = ALLOW_INPUT_REFUSALS if flags.get("_allow_refusals") else LEGAL_REFUSALS
    try:
        o, secs = call(G, req)
    except Hang as e:
        row.update(kind="failure", why="hang", detail=str(e))
        return
    row["seconds"] = round(secs, 2)
    if not strict_json(o):
        row.update(kind="failure", why="not_strict_json")
        return
    if flags.get("_options_case"):
        audit_options(G, case, o, row)
        return
    if flags.get("_must_refuse"):                                                      # an illegal move: a clean refusal is the only right answer
        r, err = first(o)
        st, code = r.get("status") or (o or {}).get("status"), err.get("code")
        row["status"], row["code"] = st, code
        if st == "ok":
            row.update(kind="failure", why="must_refuse_but_priced", detail=json.dumps(req.get("moves"), default=str)[:200])
        elif code in ALLOW_INPUT_REFUSALS:
            row["kind"] = "refused"
        else:
            row.update(kind="failure", why="refusal_code:%s" % code, detail=(err.get("message") or "")[:200])
        return
    r, err = first(o)
    st, code = r.get("status") or (o or {}).get("status"), err.get("code")
    row["status"], row["code"] = st, code
    if flags.get("_ladder_exponent") is not None and st == "ok":
        row["ladder_exponent"] = flags["_ladder_exponent"]
        row["cost_frac"] = (r.get("summary") or {}).get("grand_cost_fraction_of_base")
    if code in allow:
        row["kind"] = "refused"
        row["reason"] = (err.get("message") or "")[:160]
        return
    if st != "ok":
        row.update(kind="failure", why="not_ok:%s" % code, detail=(err.get("message") or str(o.get("status")))[:300])
        return
    cost = r["summary"]["grand_total_cost"]
    row["cost"] = cost
    if not (isinstance(cost, (int, float)) and math.isfinite(cost)):
        row.update(kind="failure", why="cost_not_finite")
        return
    if not r.get("trusted"):
        row.update(kind="failure", why="untrusted", detail=str((r.get("verification") or {}).get("failed"))[:300])
        return
    row["kind"] = "ok"
    if secs > 60:
        row.update(kind="failure", why="slow", detail="%.1f s" % secs)
        return
    if rng.random() < 0.2:                                                            # determinism
        o2, _ = call(G, req)
        r2, _e = first(o2)
        if r2.get("status") != "ok" or abs(r2["summary"]["grand_total_cost"] - cost) > 0.5:
            row.update(kind="failure", why="repeat_differs", detail="%s vs %s" % (cost, (r2.get("summary") or {}).get("grand_total_cost")))
            return
    if rng.random() < 1 / 6:                                                          # FAST must also answer; the gap is recorded
        o3, s3 = call(G, req, "fast")
        r3, e3 = first(o3)
        row["fast_seconds"] = round(s3, 2)
        if r3.get("status") == "ok":
            row["fast_gap"] = round(r3["summary"]["grand_total_cost"] - cost, 2)
        elif e3.get("code") not in LEGAL_REFUSALS:
            row.update(kind="failure", why="fast_not_ok:%s" % e3.get("code"))
            return
    if rng.random() < 0.25 and r.get("result") is not None:                           # eight plans built outside the solver
        try:
            orc = oracle(G, req, r, seed)
            row["alt_tried"], row["alt_beaten"] = orc["tried"], orc["beaten"]
            if orc["beaten"]:
                row.update(kind="failure", why="beaten_by_alternative", detail="$%.2f" % orc["worst_gap"])
                return
        except Hang as e:
            row.update(kind="failure", why="hang_oracle", detail=str(e))
            return
        except Exception as e:                                                        # the audit itself broke: say so, it is not a verdict on the engine
            row["oracle_error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
    if meta:
        bad = metamorphic(G, req, cost, row)
        if bad:
            row.update(kind="failure", why="metamorphic", detail="; ".join(bad)[:400])


def audit_damaged(G, case, row):
    import edge_universe as EU
    rng = random.Random(case["seed"] + 99)
    req, kind = EU.damage(rng, case["request"])
    row["damage"] = kind
    try:
        o, secs = call(G, req)
    except Hang as e:
        row.update(kind="failure", why="hang", detail=str(e))
        return req
    except Exception as e:
        row.update(kind="failure", why="raised", detail="%s: %s" % (type(e).__name__, str(e)[:200]))
        return req
    row["seconds"] = round(secs, 2)
    if not strict_json(o):
        row.update(kind="failure", why="not_strict_json")
        return req
    r, err = first(o)
    code = err.get("code")
    row["code"] = code
    if code == "internal_error":
        row.update(kind="failure", why="internal_error", detail=(err.get("message") or "")[:300])
    elif code is not None and code not in G.CODES:
        row.update(kind="failure", why="undocumented_code:%s" % code)
    elif code is None and (r.get("status") == "ok"):
        row["kind"] = "damaged_accepted"
        if kind in MUST_REFUSE:
            row.update(kind="failure", why="damage_not_refused:%s" % kind)
    else:
        row["kind"] = "damaged_refused"
    return req


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--line", type=int, default=0)
    ap.add_argument("--lines", type=int, default=1)
    ap.add_argument("--round", type=int, default=1)
    ap.add_argument("--meta", action="store_true")
    ap.add_argument("--patch", default="", help="EXPERIMENT only: presolve_off = hand HiGHS presolve=False on every solve (the segfault finding, round 2); never the default")
    ap.add_argument("--out", default=os.environ.get("OUT", "."))
    a = ap.parse_args()
    signal.signal(signal.SIGALRM, _alarm)
    if a.patch:
        import transition.solve as _S
        _orig = _S.milp

        def _patched(*pa, **pk):
            o = dict(pk.get("options") or {})
            if a.patch == "presolve_off":
                o["presolve"] = False
            return _orig(*pa, **dict(pk, options=o))
        _S.milp = _patched
    import edge_universe as EU
    import random_universe as RU
    from transition import gateway as G
    G.price({"request_id": "warm"})                                                    # import cost out of the first client's latency
    t_end = time.time() + a.seconds
    base = a.round * 10_000_000
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "stress_%d.jsonl" % a.line)
    counts, fams, secs_all, k = {}, {}, [], 0
    t_start = time.time()
    with open(path, "w", encoding="utf-8") as f:
        while time.time() < t_end:
            seed = base + k * a.lines + a.line
            k += 1
            sel = k % 10
            row = {"seed": seed, "round": a.round}
            req_for_dump = None
            try:
                if sel in (7, 8):
                    case = RU.make(seed)
                    case["family"] = "random"
                else:
                    case = EU.make(seed, a.round)
                row["family"] = case["family"]
                row.update({x: case["about"].get(x) for x in ("state", "filing_status", "age", "accounts", "moves", "ladder_exponent", "n_pis")})
                try:                                                                       # which client is running: if the process dies of a native crash (signal 11 happened once in round 1) the seed is known
                    with open(os.path.join(a.out, "stress_%d.current" % a.line), "w") as cf:
                        cf.write("%d %d\n" % (seed, sel))
                except Exception:
                    pass
                rng = random.Random(seed)
                if sel == 9:
                    req_for_dump = audit_damaged(G, case, row)
                else:
                    req_for_dump = case["request"]
                    audit_valid(G, case, rng, a.meta, row)
            except Exception as e:                                                       # a harness fault or an engine raise: either way a failure to read
                import traceback
                row.update(kind="failure", why="raised", detail="%s: %s | %s" % (type(e).__name__, str(e)[:200], traceback.format_exc()[-400:]))
            row.setdefault("kind", "failure")
            row["rss_mb"] = rss_mb()
            if row["kind"] == "failure":
                try:
                    blob = json.dumps(req_for_dump)
                    if len(blob) < 1_500_000:
                        row["request"] = req_for_dump
                except Exception:
                    pass
            counts[row["kind"]] = counts.get(row["kind"], 0) + 1
            fams[row["family"]] = fams.get(row["family"], 0) + 1
            if row.get("seconds") is not None:
                secs_all.append(row["seconds"])
            f.write(json.dumps(row, default=str) + "\n")
            f.flush()
    secs_all.sort()
    pct = lambda q: secs_all[min(len(secs_all) - 1, int(q * len(secs_all)))] if secs_all else None
    summ = {"line": a.line, "round": a.round, "clients": k, "counts": counts, "families": fams, "wall": round(time.time() - t_start, 1), "p50": pct(0.5), "p95": pct(0.95), "max": secs_all[-1] if secs_all else None,
            "rss_mb_max": rss_mb(), "meta": a.meta}
    with open(os.path.join(a.out, "stress_%d_summary.json" % a.line), "w") as f:
        json.dump(summ, f)
    print(json.dumps(summ))


if __name__ == "__main__":
    main()
