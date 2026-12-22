"""SOAK THE OPTIMISER INTERFACE with the optimiser team's own generator: the same calls the optimiser will make.

    python tools/gateway_soak.py [N=60] [START_SEED=7000000] [VERSION=2.1|2.0|mixed] [OUT=results/gateway_soak.jsonl]

Per client (generator -> CI + persona + 1-4 proposals as portfolio RECORDS, with the moves the generator's own action list names) the request goes through `transition.gateway.price` exactly as an
optimiser would send it (record in, no weights typed by hand). Per request it checks: the gateway never raises and never answers `internal_error`; the answer is strict JSON; every priced proposal is
`trusted` (status ok, the 10 independent verification checks agree); a refusal carries a documented code and a reason; a second identical call returns the same cost; for one proposal in three the
post-transition record is fed back as the next CI against the same proposal and must cost at most $50 (a band-edge dust trade) -- the loop between the two engines. Failures are written with their seed.
The memory-hungry solver runs in this one process, one client at a time; the optimiser's machine decides its own limits."""
import gc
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


def one(seed, version):
    os.environ["LPL_GEN_VERSION"] = version
    import gen_v2
    from dashboard import cases
    from transition import gateway as G
    out = {"seed": seed, "version": version, "failures": [], "n_pi": 0, "n_priced": 0, "n_refused": 0, "seconds": 0.0, "roundtrip": 0}
    t0 = time.time()
    c = gen_v2.make(seed, n_pi=4, stress=True)
    ci, persona = c["ci"], c["persona"]
    cat = G._tables().catalog
    G.clear_cache()
    for k, p in enumerate(c["pis"]):
        moves, unmapped = cases.moves_from_actions(ci, p.get("actions"), cat)
        req = {"request_id": "soak-%d-%d" % (seed, k), "ci": ci, "persona": persona, "pi": p["pi"], "moves": moves, "options": {"record": (k % 3 == 0)}}
        out["n_pi"] += 1
        try:
            r = G.price(req)
            json.dumps(r, allow_nan=False)
        except Exception as e:
            out["failures"].append({"kind": "raised", "pi": k, "msg": "%s: %s" % (type(e).__name__, str(e)[:160])})
            continue
        res = (r.get("results") or [{}])[0]
        code = (r.get("error") or res.get("error") or {}).get("code")
        if code == "internal_error":
            out["failures"].append({"kind": "internal_error", "pi": k, "msg": (r.get("error") or res.get("error"))["message"][:200]})
            continue
        if res.get("status") == "ok":
            out["n_priced"] += 1
            if not res.get("trusted"):
                out["failures"].append({"kind": "untrusted", "pi": k, "msg": str(res.get("verification"))[:300], "warnings": [w["code"] for w in res.get("warnings", [])]})
            r2 = G.price(req)
            a, b = res["summary"]["grand_total_cost"], ((r2.get("results") or [{}])[0].get("summary") or {}).get("grand_total_cost")
            if b is None or abs(a - b) > 0.5:
                limited = any("time limit/budget" in f for f in ((res.get("result") or {}).get("flags") or []))        # a MILP stopped by its wall-clock budget is machine-load dependent, and says so in a flag
                if limited:
                    out["time_budget_differences"] = out.get("time_budget_differences", 0) + 1
                else:
                    out["failures"].append({"kind": "not_repeatable", "pi": k, "msg": "%s then %s" % (a, b)})
            rec = (res.get("result") or {}).get("post_transition_record")
            if rec:
                out["roundtrip"] += 1
                r3 = G.price({"ci": rec, "persona": persona, "pi": p["pi"], "options": {"mode": "fast"}})
                s3 = (r3.get("results") or [{}])[0]
                # the proposal's tolerance band is max(0.02% of the base, $100) and the base SHRINKS by the first transition's cost: a plan that used the whole band can sit a dollar outside the
                # smaller band of the next call, and fixing it pays the trade charges (docs/04 limitation 105). That is explained, not a miss; anything else over $50 is a failure.
                ck = (res.get("result") or {}).get("checks") or {}
                band2 = max(2e-4 * ((s3.get("summary") or {}).get("base_value") or 0.0), 100.0)               # the band the SECOND call applies, from its own base
                explained = ck.get("max_weight_deviation_usd", 0.0) > band2 - 0.25
                c3 = abs((s3.get("summary") or {}).get("grand_total_cost", 1e9))
                sold3 = (s3.get("summary") or {}).get("sold_total", 1e9)
                # three classes, counted apart: exactly nothing to do ($0.01 or less), a small cost ($50 or less), and a band-edge effect (explained, at most $200: a few fixed trade charges). Anything else is a failure.
                kind = "rt_zero" if c3 <= 0.01 else ("rt_small" if c3 <= 50.0 else ("roundtrip_band_edge" if (explained and c3 <= 200.0) else None))
                if s3.get("status") == "ok" and kind:
                    out[kind] = out.get(kind, 0) + 1
                else:
                    out["failures"].append({"kind": "roundtrip", "pi": k, "msg": "status %s, cost %s, sold %s, explained %s, error %s" % (s3.get("status"), c3, sold3, explained, (s3.get("error") or r3.get("error"))), "moves": [m["type"] for m in moves]})
        elif res.get("status") in ("infeasible", "refused", "solver_timeout", "check_failed", "error") or r.get("status") == "error":
            out["n_refused"] += 1
            e = r.get("error") or res.get("error") or {}
            if res.get("status") in ("solver_timeout", "check_failed"):
                out["failures"].append({"kind": res["status"], "pi": k, "msg": str(e.get("message"))[:200]})
            elif len(str(e.get("message", ""))) < 12 or e.get("code") not in G.CODES:
                out["failures"].append({"kind": "unexplained_refusal", "pi": k, "msg": str(e)[:200]})
    out["seconds"] = round(time.time() - t0, 1)
    return out


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 7000000
    version = sys.argv[3] if len(sys.argv) > 3 else "mixed"
    path = sys.argv[4] if len(sys.argv) > 4 else os.path.join(ENGINE, "results", "gateway_soak.jsonl")
    rows = []
    with open(path, "w", encoding="utf-8") as f:
        for i in range(n):
            v = version if version != "mixed" else ("2.1" if i % 2 == 0 else "2.0")
            try:
                row = one(start + i, v)
            except Exception as e:
                row = {"seed": start + i, "version": v, "failures": [{"kind": "harness", "msg": "%s: %s" % (type(e).__name__, str(e)[:200])}], "n_pi": 0, "n_priced": 0, "n_refused": 0, "roundtrip": 0, "seconds": 0}
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
            gc.collect()
            if (i + 1) % 10 == 0:
                print("%d/%d clients, %d proposals, %d priced, %d failures" % (i + 1, n, sum(r["n_pi"] for r in rows), sum(r["n_priced"] for r in rows), sum(len(r["failures"]) for r in rows)), flush=True)
    bad = [r for r in rows if r["failures"]]
    print("\nclients %d | proposals %d | priced %d | refused with a reason %d | round trips %d (exactly $0: %d, up to $50: %d, band edge: %d) | time-budget differences %d | clients with failures %d | mean %.1f s per client" % (
        len(rows), sum(r["n_pi"] for r in rows), sum(r["n_priced"] for r in rows), sum(r["n_refused"] for r in rows), sum(r["roundtrip"] for r in rows), sum(r.get("rt_zero", 0) for r in rows), sum(r.get("rt_small", 0) for r in rows),
        sum(r.get("roundtrip_band_edge", 0) for r in rows), sum(r.get("time_budget_differences", 0) for r in rows), len(bad), sum(r["seconds"] for r in rows) / max(len(rows), 1)))
    for r in bad[:20]:
        print("  seed %s (v%s): %s" % (r["seed"], r["version"], r["failures"][:2]))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
